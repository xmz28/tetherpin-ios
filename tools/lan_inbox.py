"""Persistent message and attachment index for the local inbox."""
import hashlib
import secrets
import sqlite3
from contextlib import closing
from pathlib import Path
from time import time

PAGE_SIZE = 60
PASSWORD_ITERATIONS = 600_000
DEVICE_COOKIE = "tetherpin_device"


class Inbox:
    def __init__(self, database):
        self.database = Path(database)
        self.database.parent.mkdir(parents=True, exist_ok=True)
        with closing(self.connect()) as db, db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS inbox_password (
                    id INTEGER PRIMARY KEY CHECK (id = 1),
                    salt BLOB NOT NULL,
                    digest BLOB NOT NULL
                );
                CREATE TABLE IF NOT EXISTS devices (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    credential TEXT UNIQUE NOT NULL,
                    name TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS messages (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    device_id INTEGER NOT NULL,
                    sender TEXT NOT NULL,
                    created INTEGER NOT NULL,
                    text TEXT,
                    filename TEXT,
                    attachment TEXT,
                    size INTEGER
                );
            """)

    def connect(self):
        db = sqlite3.connect(self.database)
        db.row_factory = sqlite3.Row
        return db

    def password_enabled(self):
        with closing(self.connect()) as db:
            return db.execute("SELECT 1 FROM inbox_password WHERE id = 1").fetchone() is not None

    def set_password(self, password):
        if len(password) > 128:
            raise ValueError("密码最多 128 个字符。")
        with closing(self.connect()) as db, db:
            if not password:
                db.execute("DELETE FROM inbox_password WHERE id = 1")
                return
            salt = secrets.token_bytes(16)
            digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, PASSWORD_ITERATIONS)
            db.execute("INSERT OR REPLACE INTO inbox_password VALUES (1, ?, ?)", (salt, digest))

    def verify_password(self, password):
        with closing(self.connect()) as db:
            record = db.execute("SELECT salt, digest FROM inbox_password WHERE id = 1").fetchone()
        if record is None:
            return False
        digest = hashlib.pbkdf2_hmac("sha256", password.encode(), record["salt"], PASSWORD_ITERATIONS)
        return secrets.compare_digest(digest, record["digest"])

    def pair(self, name):
        token = secrets.token_urlsafe(32)
        with closing(self.connect()) as db, db:
            row = db.execute(
                "INSERT INTO devices (credential, name) VALUES (?, ?)",
                (hashlib.sha256(token.encode()).hexdigest(), name),
            )
            return token, {"id": row.lastrowid, "name": name}

    def device(self, token):
        with closing(self.connect()) as db:
            row = db.execute(
                "SELECT id, name FROM devices WHERE credential = ?",
                (hashlib.sha256(token.encode()).hexdigest(),),
            ).fetchone()
            return dict(row) if row else None

    def revoke_devices(self):
        with closing(self.connect()) as db, db:
            db.execute("DELETE FROM devices")

    def add_message(self, device, *, text=None, attachment=None):
        path, size = attachment if attachment else (None, None)
        with closing(self.connect()) as db, db:
            row = db.execute(
                """INSERT INTO messages (device_id, sender, created, text, filename, attachment, size)
                   SELECT id, name, ?, ?, ?, ?, ? FROM devices WHERE id = ?""",
                (int(time()), text, path.name if path else None, str(path) if path else None,
                 size, device["id"]),
            )
            if row.rowcount != 1:
                return None
            return row.lastrowid

    def add_drop(self, path, size):
        with closing(self.connect()) as db, db:
            row = db.execute(
                """INSERT INTO messages (device_id, sender, created, filename, attachment, size)
                   VALUES (0, ?, ?, ?, ?, ?)""",
                ("访客投递", int(time()), path.name, str(path), size),
            )
            return row.lastrowid

    def messages(self, after, before):
        fields = "id, device_id, sender, created, text, filename, size"
        with closing(self.connect()) as db:
            if after is not None:
                rows = db.execute(
                    f"SELECT {fields} FROM messages WHERE id > ? ORDER BY id LIMIT ?",
                    (after, PAGE_SIZE),
                ).fetchall()
            elif before is not None:
                rows = list(reversed(db.execute(
                    f"SELECT {fields} FROM messages WHERE id < ? ORDER BY id DESC LIMIT ?",
                    (before, PAGE_SIZE),
                ).fetchall()))
            else:
                rows = list(reversed(db.execute(
                    f"SELECT {fields} FROM messages ORDER BY id DESC LIMIT ?", (PAGE_SIZE,),
                ).fetchall()))
        return [dict(row) for row in rows]

    def attachment(self, message_id):
        with closing(self.connect()) as db:
            row = db.execute(
                "SELECT attachment FROM messages WHERE id = ?", (message_id,),
            ).fetchone()
        return Path(row["attachment"]) if row and row["attachment"] else None


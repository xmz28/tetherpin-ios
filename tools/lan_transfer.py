"""Temporary, explicitly scoped LAN transfer sessions."""
import json
import os
import secrets
import shutil
import socket
import sqlite3
import threading
from http.cookies import CookieError, SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from select import select
from stat import FILE_ATTRIBUTE_REPARSE_POINT, S_ISDIR, S_ISREG
from tempfile import NamedTemporaryFile
from time import monotonic
from urllib.parse import parse_qs, quote, unquote, urlsplit

from lan_inbox import DEVICE_COOKIE, Inbox

ROOM_ASSETS = {
    "": ("index.html", "text/html; charset=utf-8"),
    "room.css": ("room.css", "text/css; charset=utf-8"),
    "room.js": ("room.js", "text/javascript; charset=utf-8"),
}
PREVIEW_TYPES = {
    ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png",
    ".gif": "image/gif", ".webp": "image/webp", ".avif": "image/avif",
}
MAX_INBOX_FILE = 2 * 1024**3

PAGE = """<!doctype html><html lang="zh-CN"><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>TetherPin 文件传输</title>
<style>
body{margin:0;background:#eef3ef;color:#183329;font:16px system-ui,sans-serif}
main{max-width:36rem;margin:2vh auto;padding:20px}
section{background:white;border-radius:18px;padding:22px;margin:16px 0}
h1{font-size:28px}h2{font-size:19px;margin-top:0}
button{background:#146550;color:white;border:0;border-radius:10px;padding:12px;font:inherit}
a{color:#146550;overflow-wrap:anywhere}
ul{list-style:none;padding:0}li{border-top:1px solid #e6eee9}
li a,li button{display:block;padding:14px 4px;width:100%;text-align:left;box-sizing:border-box}
li button,#back{background:transparent;color:#146550}#back{padding-left:0}
#pick{display:block;width:100%;min-height:56px;font-weight:700}
#status:empty{display:none}
input,progress{width:100%;margin-bottom:14px}progress{accent-color:#146550}
</style><main><h1>TetherPin 文件传输</h1>
<section><h2>发到电脑</h2><input id="files" type="file" multiple hidden>
<button id="pick" type="button">选择文件并上传</button><p id="status" role="status"></p>
<progress id="progress" max="100" value="0" hidden></progress></section>
<section><h2>电脑共享</h2><button id="back" type="button" hidden>← 返回上一级</button>
<p id="folder"></p><ul id="downloads"></ul></section></main>
<script>
const base = '__SESSION_PREFIX__';
const files = document.querySelector('#files'), pick = document.querySelector('#pick');
const status = document.querySelector('#status'), bar = document.querySelector('#progress');
const downloads = document.querySelector('#downloads'), back = document.querySelector('#back');
const folder = document.querySelector('#folder');
let folders = [], refreshing = false, rendered = null;
function navigate(entry) {
  if (entry) folders.push(entry); else folders.pop();
  rendered = null;
  refresh();
}
async function refresh() {
  if (refreshing) return;
  refreshing = true;
  const current = folders[folders.length - 1];
  const endpoint = current ? 'files/' + current.id + locationQuery(current) : 'files';
  try {
    const response = await fetch(base + endpoint, {cache: 'no-store'});
    if (current !== folders[folders.length - 1]) return;
    if (response.status === 404 && current) { folders = []; rendered = null; return; }
    if (!response.ok) throw Error();
    const entries = await response.json();
    if (current !== folders[folders.length - 1]) return;
    const data = JSON.stringify([folders, entries]);
    if (rendered === data) return;
    rendered = data;
    back.hidden = !current;
    folder.textContent = folders.map(item => item.name).join(' / ');
    downloads.replaceChildren();
    if (!entries.length) downloads.textContent = current ? '此文件夹为空。' : '等待电脑添加共享。';
    for (const entry of entries) {
      const li = document.createElement('li');
      const item = document.createElement(entry.kind === 'folder' ? 'button' : 'a');
      if (entry.kind === 'folder') {
        item.type = 'button';
        item.onclick = () => navigate(entry);
        item.textContent = entry.name + ' ›';
      } else {
        item.href = base + 'download/' + entry.id + locationQuery(entry);
        item.textContent = entry.name + ' ↓';
      }
      li.append(item); downloads.append(li);
    }
  } catch {
    rendered = null;
    downloads.textContent = '连接已断开。请确认电脑仍开启传输，然后重载本页。';
  } finally { refreshing = false; }
}
function locationQuery(entry) { return '?path=' + encodeURIComponent(entry.path); }
function upload(file) {
  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest();
    xhr.open('POST', base + 'upload/' + encodeURIComponent(file.name));
    xhr.setRequestHeader('Content-Type', 'application/octet-stream');
    xhr.upload.onprogress = event => {
      if (event.lengthComputable) bar.value = 100 * event.loaded / event.total;
    };
    xhr.onload = () => xhr.status === 201 ? resolve() : reject(Error());
    xhr.onerror = xhr.onabort = () => reject(Error());
    xhr.send(file);
  });
}
pick.onclick = () => files.click();
files.onchange = async () => {
  const selected = Array.from(files.files);
  if (!selected.length) return;
  pick.disabled = files.disabled = true;
  bar.hidden = false;
  let completed = 0;
  try {
    for (const file of selected) {
      bar.value = 0; status.textContent = '正在上传 ' + file.name;
      await upload(file); completed++;
    }
    status.textContent = '已上传 ' + completed + ' 个文件。'; files.value = '';
  } catch {
    status.textContent = '上传中断。已完成 ' + completed + ' 个，请重试其余文件。';
  } finally { files.value = ''; bar.hidden = true; pick.disabled = files.disabled = false; }
};
back.onclick = () => navigate(null);
refresh();
setInterval(refresh, 2000);
</script></html>"""
TRANSFER_PORT = 4993
CHUNK = 1024 * 1024
WINDOWS_DEVICES = {"CON", "PRN", "AUX", "NUL", "CONIN$", "CONOUT$"} | {
    f"{prefix}{digit}" for prefix in ("COM", "LPT") for digit in "123456789¹²³"
}


def local_address():
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
        probe.connect(("192.0.2.1", 80))
        return probe.getsockname()[0]


def share_kind(path):
    try:
        info = path.lstat()
    except OSError:
        return None
    if getattr(info, "st_file_attributes", 0) & FILE_ATTRIBUTE_REPARSE_POINT:
        return None
    if S_ISDIR(info.st_mode):
        return "folder"
    if S_ISREG(info.st_mode):
        return "file"
    return None


class TransferServer(ThreadingHTTPServer):
    def server_bind(self):
        if os.name == "nt":
            self.allow_reuse_address = False
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()


class TransferSession:
    def __init__(self, folder, address, port=TRANSFER_PORT, *, inbox_path=None):
        self.folder = Path(folder)
        self.folder.mkdir(parents=True, exist_ok=True)
        self.inbox = Inbox(inbox_path) if inbox_path else None
        self.invite = secrets.token_urlsafe(24)
        self.password_lock = threading.Lock()
        self.password_attempts = {}
        self.token = secrets.token_urlsafe(24)
        self.prefix = f"/{self.token}/"
        self.offered = {}
        self.received_count = 0
        self.clients = set()
        self.lock = threading.Lock()
        self.active = True
        self.server = TransferServer((address, port), TransferRequest)
        self.server.session = self
        self.host = f"{address}:{self.server.server_port}"
        self.url = f"http://{self.host}/"
        self.worker = threading.Thread(target=self.server.serve_forever, args=(0.1,), daemon=True)
        self.worker.start()

    @property
    def invite_url(self):
        return f"{self.url}#{self.invite}"

    @property
    def drop_url(self):
        return f"{self.url}#upload"

    def set_password(self, password):
        with self.password_lock:
            self.inbox.set_password(password)
            self.password_attempts.clear()

    def password_pair(self, address, password, name):
        with self.password_lock:
            now = monotonic()
            self.password_attempts = {
                key: value for key, value in self.password_attempts.items() if value[0] > now
            }
            expires, attempts = self.password_attempts.get(address, (now + 60, 0))
            if attempts >= 6:
                return 429, None
            if not self.inbox.password_enabled():
                return 403, None
            if not self.inbox.verify_password(password):
                self.password_attempts[address] = (expires, attempts + 1)
                return 403, None
            self.password_attempts.pop(address, None)
            return 201, self.inbox.pair(name)

    def reset_pairing(self):
        with self.lock:
            self.inbox.revoke_devices()
            self.invite = secrets.token_urlsafe(24)

    def offer(self, paths):
        added = []
        with self.lock:
            for name in paths:
                path = Path(name).absolute()
                if share_kind(path) and path not in self.offered.values():
                    self.offered[secrets.token_urlsafe(12)] = path
                    added.append(path)
        return added

    def set_folder(self, folder):
        folder = Path(folder)
        if not folder.is_dir():
            raise NotADirectoryError(folder)
        with self.lock:
            self.folder = folder

    def remove(self, keys):
        with self.lock:
            for key in keys:
                self.offered.pop(key, None)

    def shared_paths(self):
        with self.lock:
            return dict(self.offered)

    def resolve_share(self, key, relative):
        with self.lock:
            root = self.offered.get(key)
        if root is None or not share_kind(root):
            return None
        path = root
        if relative:
            if share_kind(root) != "folder":
                return None
            for segment in relative.split("/"):
                if (not segment or segment.endswith((".", " "))
                        or any(char in segment for char in ("\\", ":", chr(0)))):
                    return None
                path = path / segment
                if not share_kind(path):
                    return None
        return path

    def close(self):
        with self.lock:
            self.active = False
            clients = tuple(self.clients)
        for client in clients:
            try:
                client.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
        self.server.shutdown()
        self.server.server_close()


class TransferRequest(BaseHTTPRequestHandler):
    rbufsize = 0

    def handle(self):
        session = self.server.session
        with session.lock:
            if not session.active:
                return
            session.clients.add(self.request)
        try:
            super().handle()
        except OSError:
            pass
        finally:
            with session.lock:
                session.clients.discard(self.request)

    def setup(self):
        self.request.settimeout(30)
        super().setup()

    def log_message(self, _format, *args):
        pass

    def route(self):
        session = self.server.session
        if not session.active or self.headers.get("Host") != session.host:
            return None
        path = urlsplit(self.path).path
        if path == "/":
            return ""
        if session.inbox and (path in ("/room.css", "/room.js") or path.startswith("/room/")):
            return path[1:]
        if path.startswith(session.prefix):
            return path[len(session.prefix):]
        return None

    def reply(self, status, content_type, body, *, cookie=None):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy", (
            "default-src 'self'; object-src 'none'; frame-ancestors 'none'; form-action 'self'"
            if self.server.session.inbox else "frame-ancestors 'none'"
        ))
        if cookie:
            self.send_header(
                "Set-Cookie",
                f"{DEVICE_COOKIE}={cookie}; Path=/; HttpOnly; SameSite=Strict; Max-Age=31536000",
            )
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        route = self.route()
        session = self.server.session
        if session.inbox and route in ROOM_ASSETS:
            filename, content_type = ROOM_ASSETS[route]
            try:
                body = (Path(__file__).resolve().parent / "lan_ui" / filename).read_bytes()
            except OSError:
                return self.send_error(500)
            return self.reply(200, content_type, body)
        if route == "":
            page = PAGE.replace("__SESSION_PREFIX__", session.prefix)
            return self.reply(200, "text/html; charset=utf-8", page.encode())
        query = parse_qs(urlsplit(self.path).query)
        if route and route.startswith("room/"):
            try:
                if route == "room/access":
                    return self.json_reply(200, {"password": session.inbox.password_enabled()})
                device = self.inbox_device()
                if device is None:
                    return self.json_reply(401, {"error": "请扫码配对设备"})
                if not route.startswith("room/shared/"):
                    return self.get_inbox(route, query, device)
                route = route.removeprefix("room/shared/")
            except sqlite3.Error:
                return self.json_reply(503, {"error": "收件箱暂时无法读取"})
        relative = query.get("path", [""])[0]
        if route == "files":
            entries = [
                self.entry(key, path, "") for key, path in session.shared_paths().items()
            ]
            return self.reply(200, "application/json", json.dumps(
                [entry for entry in entries if entry]
            ).encode())
        if route is None:
            return self.send_error(404)
        action, _, key = route.partition("/")
        if action not in ("files", "download") or not key:
            return self.send_error(404)
        path = session.resolve_share(key, relative)
        if path is None:
            return self.send_error(404)
        if action == "files" and share_kind(path) == "folder":
            try:
                children = sorted(path.iterdir(), key=lambda child: child.name.casefold())
                entries = [
                    self.entry(key, child, f"{relative}/{child.name}".lstrip("/"))
                    for child in children
                ]
            except OSError:
                return self.send_error(404)
            return self.reply(200, "application/json", json.dumps(
                [entry for entry in entries if entry]
            ).encode())
        if action != "download":
            return self.send_error(404)
        return self.file_reply(path)

    def file_reply(self, path, preview=False):
        if path is None or share_kind(path) != "file":
            return self.send_error(404)
        content_type = PREVIEW_TYPES.get(path.suffix.lower()) if preview else None
        if preview and not content_type:
            return self.send_error(404)
        try:
            stream = path.open("rb")
        except OSError:
            return self.send_error(404)
        with stream:
            self.send_response(200)
            self.send_header("Content-Type", content_type or "application/octet-stream")
            self.send_header("Content-Length", str(os.fstat(stream.fileno()).st_size))
            disposition = "inline" if preview else "attachment"
            self.send_header("Content-Disposition", disposition + "; filename*=UTF-8''" + quote(path.name))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            while self.server.session.active and (chunk := stream.read(CHUNK)):
                self.wfile.write(chunk)

    def json_reply(self, status, payload, *, cookie=None):
        return self.reply(status, "application/json; charset=utf-8",
                          json.dumps(payload, ensure_ascii=False).encode(), cookie=cookie)

    def inbox_device(self):
        cookies = SimpleCookie()
        try:
            cookies.load(self.headers.get("Cookie", ""))
        except CookieError:
            return None
        token = cookies.get(DEVICE_COOKIE)
        if token is None:
            return None
        return self.server.session.inbox.device(token.value)

    @staticmethod
    def inbox_id(value):
        if value and len(value) <= 18 and value.isascii() and value.isdigit():
            return int(value)
        return None

    def get_inbox(self, route, query, device):
        inbox = self.server.session.inbox
        if route == "room/device":
            return self.json_reply(200, device)
        if route == "room/messages":
            after = self.inbox_id(query.get("after", [""])[0])
            before = self.inbox_id(query.get("before", [""])[0])
            return self.json_reply(200, inbox.messages(after, before))
        action, _, value = route.removeprefix("room/").partition("/")
        message_id = self.inbox_id(value)
        if action in ("file", "preview") and message_id:
            return self.file_reply(inbox.attachment(message_id), preview=action == "preview")
        return self.send_error(404)

    def post_inbox(self, route):
        session = self.server.session
        if self.headers.get("Origin") != session.url.rstrip("/"):
            return self.send_error(403)
        if route.startswith("room/drop/"):
            return self.upload(route.removeprefix("room/drop/"), guest=True)
        if route.startswith("room/upload/"):
            device = self.inbox_device()
            if device is None:
                return self.json_reply(401, {"error": "设备已退出，请重新配对"})
            return self.upload(route.removeprefix("room/upload/"), device)
        if route not in ("room/join", "room/messages"):
            return self.send_error(404)
        if self.headers.get_content_type() != "application/json":
            return self.send_error(415)
        try:
            size = int(self.headers["Content-Length"])
            if not 0 < size <= 32768:
                return self.send_error(413)
            data = json.loads(self.rfile.read(size))
        except (ValueError, TypeError):
            return self.send_error(400)
        if not isinstance(data, dict) or any(
            any(0xD800 <= ord(char) <= 0xDFFF for char in value)
            for value in data.values() if isinstance(value, str)
        ):
            return self.send_error(400)
        if route == "room/join":
            return self.join_inbox(data)
        device = self.inbox_device()
        if device is None:
            return self.json_reply(401, {"error": "设备已退出，请重新配对"})
        message = data.get("text")
        if not isinstance(message, str) or not 1 <= len(message.strip()) <= 4000:
            return self.json_reply(400, {"error": "消息长度需为 1 至 4000 字"})
        message_id = session.inbox.add_message(device, text=message.strip())
        if message_id is None:
            return self.json_reply(401, {"error": "设备已退出，请重新配对"})
        return self.json_reply(201, {"id": message_id})

    def join_inbox(self, data):
        session = self.server.session
        name, invite, password = data.get("name"), data.get("invite"), data.get("password")
        if not isinstance(name, str) or not 1 <= len(name.strip()) <= 24:
            return self.json_reply(400, {"error": "请输入 1 至 24 个字符的设备名称"})
        if isinstance(invite, str):
            with session.lock:
                valid = secrets.compare_digest(invite.encode(), session.invite.encode())
                if valid:
                    token, device = session.inbox.pair(name.strip())
            if not valid:
                return self.json_reply(403, {"error": "邀请链接已更新，请重新扫码或输入密码"})
        elif isinstance(password, str) and 1 <= len(password) <= 128:
            status, credentials = session.password_pair(self.client_address[0], password, name.strip())
            if credentials is None:
                reason = "尝试次数较多，请稍后再试或扫码配对" if status == 429 else "密码错误或主机未设置密码"
                return self.json_reply(status, {"error": reason})
            token, device = credentials
        else:
            return self.json_reply(403, {"error": "请输入收件箱密码或扫描邀请二维码"})
        return self.json_reply(201, device, cookie=token)

    @staticmethod
    def entry(key, path, relative):
        kind = share_kind(path)
        if kind:
            return {"id": key, "name": path.name or str(path), "kind": kind, "path": relative}
        return None

    def do_POST(self):
        route = self.route()
        if route and route.startswith("room/"):
            try:
                return self.post_inbox(route)
            except sqlite3.Error:
                return self.json_reply(503, {"error": "收件箱暂时无法写入"})
        if route is None or not route.startswith("upload/"):
            return self.send_error(404)
        origin = self.headers.get("Origin")
        if origin and origin != self.server.session.url.rstrip("/"):
            return self.send_error(403)
        return self.upload(route.removeprefix("upload/"))

    def upload(self, encoded_name, device=None, *, guest=False):
        if self.headers.get_content_type() != "application/octet-stream":
            return self.send_error(415)
        name = unquote(encoded_name)
        if (
            not name or len(name) > 200 or name.endswith((" ", "."))
            or any(char in '<>:"/\\|?*' or ord(char) < 32 for char in name)
            or name.split(".")[0].rstrip().upper() in WINDOWS_DEVICES
        ):
            return self.send_error(400)
        try:
            remaining = int(self.headers["Content-Length"])
        except (TypeError, ValueError):
            return self.send_error(411)
        if remaining < 0:
            return self.send_error(400)
        size = remaining
        record_message = guest or device is not None
        if record_message and size > MAX_INBOX_FILE:
            return self.json_reply(413, {"error": "单个文件最多 2 GiB"})
        session = self.server.session
        with session.lock:
            folder = session.folder
        temporary = None
        try:
            if remaining > shutil.disk_usage(folder).free:
                return self.send_error(413)
            with NamedTemporaryFile(dir=folder, suffix=".part", delete=False) as stream:
                temporary = Path(stream.name)
                deadline = monotonic() + 30
                while remaining and session.active:
                    if not select([self.request], [], [], 0.2)[0]:
                        if monotonic() >= deadline:
                            return self.send_error(408)
                        continue
                    chunk = self.rfile.read(min(CHUNK, remaining))
                    deadline = monotonic() + 30
                    if not chunk:
                        return
                    stream.write(chunk)
                    remaining -= len(chunk)
            with session.lock:
                if not session.active:
                    return
                target = folder / name
                number = 1
                while os.path.lexists(target):
                    target = folder / f"{Path(name).stem} ({number}){Path(name).suffix}"
                    number += 1
                temporary.rename(target)
                if record_message:
                    try:
                        attachment = (target.absolute(), size)
                        if guest:
                            message_id = session.inbox.add_drop(*attachment)
                        else:
                            message_id = session.inbox.add_message(device, attachment=attachment)
                    except sqlite3.Error:
                        target.unlink()
                        raise
                    if message_id is None:
                        target.unlink()
                        return self.json_reply(401, {"error": "设备已退出，请重新配对"})
                session.received_count += 1
            if guest:
                return self.json_reply(201, {"received": True})
            if record_message:
                return self.json_reply(201, {"id": message_id})
            return self.reply(201, "text/plain", b"OK")
        except OSError:
            self.close_connection = True
            try:
                self.send_error(500)
            except OSError:
                pass
        finally:
            if temporary is not None:
                temporary.unlink(missing_ok=True)

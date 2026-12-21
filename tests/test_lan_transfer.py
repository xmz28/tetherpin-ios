from concurrent.futures import ThreadPoolExecutor
from http.client import HTTPConnection
from json import loads
from pathlib import Path
from socket import create_connection
from sys import path
from time import monotonic, sleep
from urllib.error import HTTPError
from urllib.parse import quote
from urllib.request import urlopen

import pytest

path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from lan_transfer import TransferSession


def test_lan_session_upload_download_and_shutdown(tmp_path):
    payload = b"tetherpin" * 500_000
    offered = tmp_path / "演示视频.mp4"
    offered.write_bytes(payload)
    session = TransferSession(tmp_path / "inbox", "127.0.0.1", port=0)

    def upload(name, data):
        connection = HTTPConnection(*session.server.server_address, timeout=5)
        try:
            connection.request(
                "POST", session.prefix + "upload/" + quote(name, safe=""), body=data,
                headers={"Content-Type": "application/octet-stream"},
            )
            return connection.getresponse().status
        finally:
            connection.close()

    try:
        with urlopen(session.url, timeout=5) as response:
            assert b"<!doctype html>" in response.read()
        session.offer([offered])
        with urlopen(session.url.rstrip('/') + session.prefix + "files", timeout=5) as response:
            entry, = loads(response.read())
        assert entry["name"] == offered.name
        assert entry["kind"] == "file"

        shared_folder = tmp_path / "共享目录"
        nested = shared_folder / "2026"
        nested.mkdir(parents=True)
        (nested / "a.txt").write_bytes(b"nested")
        session.offer([shared_folder])
        folder_url = session.url.rstrip("/") + session.prefix
        with urlopen(folder_url + "files", timeout=5) as response:
            _, folder = loads(response.read())
        assert folder["kind"] == "folder"
        with urlopen(folder_url + "files/" + folder["id"], timeout=5) as response:
            child, = loads(response.read())
        assert child["path"] == "2026"
        with urlopen(folder_url + "files/" + folder["id"] + "?path=2026", timeout=5) as response:
            child, = loads(response.read())
        assert child["name"] == "a.txt"
        download = folder_url + "download/" + folder["id"]
        with urlopen(download + "?path=2026%2Fa.txt", timeout=5) as response:
            assert response.read() == b"nested"
        for escaped in ("%2E%2E%2F", "..%20%2F", "%5C", "%3A", "%00"):
            with pytest.raises(HTTPError) as error:
                urlopen(download + "?path=" + escaped + quote(offered.name), timeout=5)
            assert error.value.code == 404
        session.remove([folder["id"]])
        with pytest.raises(HTTPError) as error:
            urlopen(download + "?path=2026%2Fa.txt", timeout=5)
        assert error.value.code == 404
        with urlopen(session.url.rstrip('/') + session.prefix + "download/" + entry["id"], timeout=5) as response:
            assert response.read() == payload

        with ThreadPoolExecutor(max_workers=2) as executor:
            first = executor.submit(upload, "测试.mp4", payload)
            second = executor.submit(upload, "测试.mp4", payload)
            assert (first.result(), second.result()) == (201, 201)

        assert (session.folder / "测试.mp4").read_bytes() == payload
        assert (session.folder / "测试 (1).mp4").read_bytes() == payload
        assert upload("../outside.txt", b"x") == 400
        assert upload("NUL.txt", b"x") == 400
        assert upload("test.txt:stream", b"x") == 400

        connection = HTTPConnection(*session.server.server_address, timeout=5)
        try:
            connection.request("GET", "/wrong/files")
            assert connection.getresponse().status == 404
        finally:
            connection.close()
    finally:
        session.close()

    with pytest.raises(OSError):
        urlopen(session.url, timeout=2)



def test_stopping_session_discards_partial_upload(tmp_path):
    session = TransferSession(tmp_path, "127.0.0.1", port=0)
    try:
        with create_connection(session.server.server_address, timeout=5) as client:
            client.sendall(
                (
                    f"POST {session.prefix}upload/partial.mp4 HTTP/1.1\r\n"
                    f"Host: {session.host}\r\nContent-Type: application/octet-stream\r\n"
                    "Content-Length: 3000000\r\n\r\n"
                ).encode() + b"incomplete"
            )
            deadline = monotonic() + 2
            while not list(tmp_path.glob("*.part")) and monotonic() < deadline:
                sleep(0.02)
            assert list(tmp_path.glob("*.part")), "upload never started"
            session.close()
            deadline = monotonic() + 2
            while list(tmp_path.iterdir()) and monotonic() < deadline:
                sleep(0.02)
            assert not list(tmp_path.iterdir())
    finally:
        if session.active:
            session.close()


def test_switch_receive_folder_preserves_active_upload(tmp_path):
    original = tmp_path / "original"
    updated = tmp_path / "updated"
    updated.mkdir()
    session = TransferSession(original, "127.0.0.1", port=0)
    headers = {"Content-Type": "application/octet-stream", "Content-Length": "4"}
    try:
        old = HTTPConnection(*session.server.server_address, timeout=5)
        new = HTTPConnection(*session.server.server_address, timeout=5)
        try:
            old.request("POST", session.prefix + "upload/old.txt", body=b"pa", headers=headers)
            deadline = monotonic() + 2
            while not list(original.glob("*.part")) and monotonic() < deadline:
                sleep(0.02)
            assert list(original.glob("*.part"))
            session.set_folder(updated)
            new.request("POST", session.prefix + "upload/new.txt", body=b"new!", headers=headers)
            assert new.getresponse().status == 201
            old.send(b"rt")
            assert old.getresponse().status == 201
        finally:
            old.close()
            new.close()
        assert (original / "old.txt").read_bytes() == b"part"
        assert (updated / "new.txt").read_bytes() == b"new!"
    finally:
        session.close()


def test_inbox_history_requires_pairing_and_survives_restart(tmp_path):
    database = tmp_path / "history.sqlite3"
    folder = tmp_path / "received"
    session = TransferSession(folder, "127.0.0.1", port=0, inbox_path=database)

    def call(method, path, body=None, *, cookie=None, content_type=None, origin=None):
        connection = HTTPConnection(*session.server.server_address, timeout=5)
        headers = {"Origin": origin or session.url.rstrip("/")}
        if cookie:
            headers["Cookie"] = cookie
        if content_type:
            headers["Content-Type"] = content_type
        try:
            connection.request(method, path, body=body, headers=headers)
            response = connection.getresponse()
            return response.status, response.headers, response.read()
        finally:
            connection.close()

    def pair(name):
        from json import dumps

        response = call(
            "POST", "/room/join", dumps({"name": name, "invite": session.invite}),
            content_type="application/json",
        )
        assert response[0] == 201
        return response[1]["Set-Cookie"].split(";", 1)[0]

    try:
        assert call("GET", "/room/messages")[0] == 401
        assert call("GET", "/")[0] == 200
        assert call("GET", "/room.css")[0] == 200
        first = pair("iPhone")
        second = pair("Windows")
        assert call("POST", "/room/messages", b'{"text":"hello"}', cookie=first,
                    content_type="application/json", origin="https://example.com")[0] == 403
        assert call("POST", "/room/messages", b'{"text":"hello"}', cookie=first,
                    content_type="application/json")[0] == 201
        assert call("POST", "/room/upload/photo.png", b"image data", cookie=first,
                    content_type="application/octet-stream")[0] == 201
        offered = tmp_path / "from-pc.txt"
        offered.write_bytes(b"from-pc")
        session.offer([offered])
        assert loads(call("GET", "/room/shared/files", cookie=second)[2])[0]["name"] == offered.name
        entries = loads(call("GET", "/room/messages", cookie=second)[2])
        assert [entry["sender"] for entry in entries] == ["iPhone", "iPhone"]
        assert [entry["text"] for entry in entries] == ["hello", None]
        assert "attachment" not in entries[-1]
        file_id = entries[-1]["id"]
        assert call("GET", f"/room/file/{file_id}")[0] == 401
    finally:
        session.close()

    session = TransferSession(folder, "127.0.0.1", port=0, inbox_path=database)
    try:
        assert loads(call("GET", "/room/device", cookie=second)[2])["name"] == "Windows"
        assert call("GET", f"/room/file/{file_id}", cookie=second)[2] == b"image data"
        assert call("GET", f"/room/preview/{file_id}", cookie=second)[1]["Content-Type"] == "image/png"
        assert len(loads(call("GET", "/room/messages", cookie=second)[2])) == 2
        session.reset_pairing()
        assert call("GET", "/room/messages", cookie=second)[0] == 401
        third = pair("Mac")
        assert len(loads(call("GET", "/room/messages", cookie=third)[2])) == 2

        assert loads(call("GET", "/room/access")[2]) == {"password": False}
        session.set_password("local-demo")
        assert loads(call("GET", "/room/access")[2]) == {"password": True}
        assert session.inbox.verify_password("local-demo")
        assert call("POST", "/room/join", b'{"name":"Tablet","password":"wrong"}',
                    content_type="application/json")[0] == 403
        joined = call("POST", "/room/join", b'{"name":"Tablet","password":"local-demo"}',
                      content_type="application/json")
        assert joined[0] == 201
        password_cookie = joined[1]["Set-Cookie"].split(";", 1)[0]

        dropped = call("POST", "/room/drop/guest.txt", b"guest data",
                       content_type="application/octet-stream")
        assert dropped[0] == 201 and "Set-Cookie" not in dropped[1]
        assert loads(dropped[2]) == {"received": True}
        assert call("GET", "/room/messages")[0] == 401
        assert call("GET", "/room/shared/files")[0] == 401
        assert call("POST", "/room/drop/another.txt", b"guest data",
                    content_type="application/octet-stream", origin="https://example.com")[0] == 403
        entry = loads(call("GET", "/room/messages", cookie=password_cookie)[2])[-1]
        assert entry["filename"] == "guest.txt" and entry["device_id"] == 0
        session.set_password("")
        assert loads(call("GET", "/room/access")[2]) == {"password": False}
        assert call("GET", "/room/messages", cookie=password_cookie)[0] == 200
    finally:
        session.close()

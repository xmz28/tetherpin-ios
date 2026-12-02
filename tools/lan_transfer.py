"""Temporary, explicitly scoped LAN transfer sessions."""
import json
import os
import secrets
import shutil
import socket
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from select import select
from stat import FILE_ATTRIBUTE_REPARSE_POINT, S_ISDIR, S_ISREG
from tempfile import NamedTemporaryFile
from time import monotonic
from urllib.parse import parse_qs, quote, unquote, urlsplit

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
    def __init__(self, folder, address, port=TRANSFER_PORT):
        self.folder = Path(folder)
        self.folder.mkdir(parents=True, exist_ok=True)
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
        if path.startswith(session.prefix):
            return path[len(session.prefix):]
        return None

    def reply(self, status, content_type, body):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        route = self.route()
        session = self.server.session
        if route == "":
            page = PAGE.replace("__SESSION_PREFIX__", session.prefix)
            return self.reply(200, "text/html; charset=utf-8", page.encode())
        relative = parse_qs(urlsplit(self.path).query).get("path", [""])[0]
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
        if action != "download" or share_kind(path) != "file":
            return self.send_error(404)
        try:
            stream = path.open("rb")
        except OSError:
            return self.send_error(404)
        with stream:
            self.send_response(200)
            self.send_header("Content-Type", "application/octet-stream")
            self.send_header("Content-Length", str(os.fstat(stream.fileno()).st_size))
            self.send_header("Content-Disposition", "attachment; filename*=UTF-8''" + quote(path.name))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            try:
                while self.server.session.active and (chunk := stream.read(CHUNK)):
                    self.wfile.write(chunk)
            except OSError:
                pass

    @staticmethod
    def entry(key, path, relative):
        kind = share_kind(path)
        if kind:
            return {"id": key, "name": path.name or str(path), "kind": kind, "path": relative}
        return None

    def do_POST(self):
        route = self.route()
        if route is None or not route.startswith("upload/"):
            return self.send_error(404)
        origin = self.headers.get("Origin")
        if origin and origin != self.server.session.url.rstrip("/"):
            return self.send_error(403)
        if self.headers.get_content_type() != "application/octet-stream":
            return self.send_error(415)
        name = unquote(route.removeprefix("upload/"))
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
                session.received_count += 1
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

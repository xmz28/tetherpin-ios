"""GitHub release discovery and verified updates for the portable EXE."""

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
import tomllib
from contextlib import suppress
from dataclasses import dataclass
from pathlib import Path
from tempfile import NamedTemporaryFile, gettempdir, mkdtemp
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

REPO = "https://github.com/xmz28/tetherpin-ios"
API = "https://api.github.com/repos/xmz28/tetherpin-ios/releases"
EXE = "TetherPin.exe"
CHECK_INTERVAL = 24 * 60 * 60
MAX_EXE_SIZE = 128 * 1024 * 1024
BUNDLE = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parents[1]))
CONFIG = tomllib.loads((BUNDLE / "pyproject.toml").read_text(encoding="utf-8"))
VERSION = CONFIG["project"]["version"]
BUILD = CONFIG["tool"]["tetherpin"]["build"]


def version_key(tag):
    if re.fullmatch(r"v?[0-9]{1,5}\.[0-9]{1,5}\.[0-9]{1,5}", tag):
        return tuple(map(int, tag.removeprefix("v").split(".")))
    raise ValueError("无法识别发布版本号")


@dataclass(frozen=True)
class Release:
    tag: str
    title: str
    notes: str
    size: int
    digest: str
    has_checksum: bool

    @property
    def url(self):
        return f"{REPO}/releases/tag/{self.tag}"

    @property
    def can_download(self):
        return 0 < self.size <= MAX_EXE_SIZE and self.has_checksum

    @property
    def is_newer(self):
        return version_key(self.tag) > version_key(VERSION)

    def asset_url(self, name):
        return f"{REPO}/releases/download/{self.tag}/{name}"


def parse_release(raw):
    tag = raw["tag_name"]
    version_key(tag)
    assets = {
        entry["name"]: entry for entry in raw["assets"]
        if entry.get("state") == "uploaded"
        and entry.get("browser_download_url")
        == f"{REPO}/releases/download/{tag}/{entry['name']}"
    }
    exe = assets.get(EXE, {})
    return Release(tag, raw.get("name") or tag, raw.get("body") or "", exe.get("size", 0),
                   exe.get("digest") or "", "SHA256SUMS.txt" in assets)


def trusted_url(url):
    parts = urlsplit(url)
    if parts.scheme != "https" or parts.netloc not in {
        "api.github.com", "github.com", "release-assets.githubusercontent.com",
        "objects.githubusercontent.com",
    }:
        raise ValueError("GitHub 下载地址不符合要求")


class GitHubRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        trusted_url(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def open_url(url):
    trusted_url(url)
    return build_opener(GitHubRedirect()).open(
        Request(url, headers={"User-Agent": f"TetherPin/{VERSION}"}), timeout=15
    )


def read_text(url, limit):
    with open_url(url) as response:
        data = response.read(limit + 1)
    if len(data) > limit:
        raise ValueError("发布信息超出大小限制")
    return data.decode("utf-8-sig")


def latest_release():
    return parse_release(json.loads(read_text(f"{API}/latest", 1024 * 1024)))


def release_history(page):
    raw = json.loads(read_text(f"{API}?per_page=20&page={page}", 8 * 1024 * 1024))
    history = []
    for entry in raw:
        if not entry.get("draft") and not entry.get("prerelease"):
            with suppress(ValueError):
                history.append(parse_release(entry))
    return history, len(raw) == 20


def expected_hash(release):
    manifest = read_text(release.asset_url("SHA256SUMS.txt"), 16 * 1024)
    hashes = re.findall(r"^([0-9a-fA-F]{64})[ \t]+\*?TetherPin\.exe[ \t]*\r?$",
                        manifest, re.MULTILINE)
    if len(hashes) != 1:
        raise ValueError("SHA256SUMS.txt 缺少唯一的 TetherPin.exe 校验值")
    digest = hashes[0].lower()
    if release.digest and release.digest.lower() != f"sha256:{digest}":
        raise ValueError("发布附件与 SHA-256 清单不一致")
    return digest


class DownloadCancelled(Exception):
    pass


def download(release, folder, progress, cancelled):
    if not release.can_download:
        raise ValueError("该发布缺少可校验的 Windows 安装附件")
    digest = expected_hash(release)
    total = 0
    actual = hashlib.sha256()
    with open_url(release.asset_url(EXE)) as response:
        with (folder / EXE).open("xb") as output:
            signature = response.read(2)
            if signature != b"MZ":
                raise ValueError("下载内容不是 Windows 可执行文件")
            total = output.write(signature)
            actual.update(signature)
            while True:
                if cancelled.is_set():
                    raise DownloadCancelled
                chunk = response.read1(128 * 1024)
                if not chunk:
                    break
                total += len(chunk)
                if total > release.size:
                    raise ValueError("下载大小与发布附件不一致")
                actual.update(chunk)
                output.write(chunk)
                progress(total)
    if total != release.size or actual.hexdigest() != digest:
        raise ValueError("下载大小或 SHA-256 校验失败")
    return digest


def start_installer(folder, digest):
    target = Path(sys.executable).resolve(strict=True)
    helper = folder / "updater.exe"
    with target.open("rb") as stream:
        installed_digest = hashlib.file_digest(stream, "sha256").hexdigest()
    shutil.copyfile(target, helper)
    subprocess.Popen(
        [str(helper), "--apply-update", str(target), installed_digest, digest],
        env={**os.environ, "PYINSTALLER_RESET_ENVIRONMENT": "1"},
        cwd=target.parent,
    )


def apply_update(target, package, installed_digest, digest, *, wait=30):
    temporary = None
    try:
        with NamedTemporaryFile(dir=target.parent, prefix=".tetherpin-", delete=False) as output:
            temporary = Path(output.name)
            with package.open("rb") as source:
                shutil.copyfileobj(source, output, length=256 * 1024)
        with temporary.open("rb") as stream:
            if hashlib.file_digest(stream, "sha256").hexdigest() != digest:
                raise ValueError("待安装文件的 SHA-256 校验失败")
        deadline = time.monotonic() + wait
        while True:
            try:
                with target.open("rb") as stream:
                    if hashlib.file_digest(stream, "sha256").hexdigest() != installed_digest:
                        raise ValueError("当前 EXE 已变化，请重新检查更新")
                os.replace(temporary, target)
                return
            except PermissionError:
                if time.monotonic() >= deadline:
                    raise
                time.sleep(0.5)
    finally:
        if temporary:
            temporary.unlink(missing_ok=True)


def staging_folder():
    return Path(mkdtemp(prefix="tetherpin-update-"))


def save_download(source, destination):
    temporary = None
    try:
        with NamedTemporaryFile(dir=destination.parent, prefix=".tetherpin-", delete=False) as out:
            temporary = Path(out.name)
            with source.open("rb") as stream:
                shutil.copyfileobj(stream, out)
        os.replace(temporary, destination)
    finally:
        if temporary:
            temporary.unlink(missing_ok=True)


def cleanup_installer(folder):
    folder = folder.resolve()
    if folder.parent != Path(gettempdir()).resolve() or not folder.name.startswith(
        "tetherpin-update-"
    ):
        return
    for _ in range(20):
        try:
            for name in ("updater.exe", EXE):
                (folder / name).unlink(missing_ok=True)
            folder.rmdir()
            return
        except OSError:
            time.sleep(0.5)

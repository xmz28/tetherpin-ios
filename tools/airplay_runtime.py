"""Find or download a Windows AirPlay receiver."""
import hashlib
import os
import winreg
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import urlsplit
from urllib.request import urlopen
from zipfile import ZipFile

import win32gui
import win32process

ARCHIVE_NAME = "PopyachsaAirPlay.zip"
ARCHIVE_URL = "https://dl.airplay.popyachsa.com/" + ARCHIVE_NAME
ARCHIVE_LIMIT = 150 * 1024 * 1024
ARCHIVE_SIZE = 99_241_035
ARCHIVE_SHA256 = "765c750f996414bdf2494bf32db557083983a61bbd5a0e074365ffc7e673f929"
RUNTIME_DIR = "PopyachsaAirPlay"
EXECUTABLE = "popyachsa-airplay.exe"
MIRROR_WINDOW_CLASS = "PopyachsaAirPlayHostWindow"


def mirror_window_state(pid):
    windows = []

    def inspect(hwnd, _):
        try:
            _, window_pid = win32process.GetWindowThreadProcessId(hwnd)
            if window_pid == pid and win32gui.GetClassName(hwnd) == MIRROR_WINDOW_CLASS:
                windows.append(bool(win32gui.IsWindowVisible(hwnd)))
        except win32gui.error:
            pass

    win32gui.EnumWindows(inspect, None)
    return any(windows) if windows else None


def runtime_path():
    return (
        Path(os.environ["LOCALAPPDATA"]) / "TetherPin" / "AirPlay"
        / ARCHIVE_SHA256[:12] / RUNTIME_DIR / EXECUTABLE
    )


def download_runtime(progress):
    installed = find_runtime()
    if installed:
        return installed
    parent = runtime_path().parent.parent.parent
    parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=parent) as temporary, urlopen(ARCHIVE_URL, timeout=30) as response:
        address = urlsplit(response.geturl())
        if address.scheme != "https" or address.netloc != "dl.airplay.popyachsa.com":
            raise ValueError("AirPlay 下载地址已变更，请使用官网下载页。")
        archive = Path(temporary) / ARCHIVE_NAME
        received = 0
        length = response.headers.get("Content-Length", "")
        total = int(length) if length.isascii() and length.isdecimal() else ARCHIVE_SIZE
        if not 0 < total <= ARCHIVE_LIMIT:
            total = ARCHIVE_SIZE
        with archive.open("wb") as target:
            while chunk := response.read(1024 * 1024):
                received += len(chunk)
                if received > ARCHIVE_LIMIT:
                    raise ValueError("AirPlay 下载包超过预期大小。")
                target.write(chunk)
                progress(received, total)
        return prepare_runtime(archive)


def prepare_runtime(archive):
    target = runtime_path()
    if installed_runtime():
        return target
    version_dir = target.parent.parent
    version_dir.parent.mkdir(parents=True, exist_ok=True)
    with archive.open("rb") as stream:
        if hashlib.file_digest(stream, "sha256").hexdigest() != ARCHIVE_SHA256:
            raise ValueError("下载包与此版本不匹配，请使用官网下载页。")
        stream.seek(0)
        with ZipFile(stream) as package, TemporaryDirectory(dir=version_dir.parent) as temporary:
            staging = Path(temporary)
            package.extractall(staging)
            runtime = staging / RUNTIME_DIR
            if not (runtime / EXECUTABLE).is_file() or not (runtime / "uxplay-core.dll").is_file():
                raise ValueError("AirPlay 组件不完整。")
            try:
                staging.rename(version_dir)
            except (FileExistsError, PermissionError):
                if not installed_runtime():
                    raise
    return target


def installed_runtime():
    target = runtime_path()
    if target.is_file() and (target.parent / "uxplay-core.dll").is_file():
        return target
    return None


def find_runtime():
    cached = installed_runtime()
    if cached:
        return cached
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\PopyachsaAirPlay") as key:
            value, _ = winreg.QueryValueEx(key, "InstallDir")
        registered = Path(os.path.expandvars(value)) if isinstance(value, str) else None
    except OSError:
        registered = None
    default = Path(os.environ["LOCALAPPDATA"]) / "Programs" / RUNTIME_DIR
    for folder in (registered, default):
        if folder and folder.is_absolute() and (folder / "uxplay-core.dll").is_file():
            executable = folder / EXECUTABLE
            if executable.is_file():
                return executable
    return None

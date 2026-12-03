import hashlib
import io
import threading
from pathlib import Path
from sys import path

import pytest

path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import app_updates as updates


def sha(data):
    return hashlib.sha256(data).hexdigest()


def test_release_matching_and_version_order(monkeypatch):
    monkeypatch.setattr(updates, "VERSION", "1.9.0")
    tag = "v1.10.0"
    raw = {
        "tag_name": tag,
        "assets": [
            {"name": name, "size": 1024, "state": "uploaded", "browser_download_url": url}
            for name, url in (
                ("TetherPin.exe", f"{updates.REPO}/releases/download/{tag}/TetherPin.exe"),
                ("SHA256SUMS.txt", "https://github.com/other/project/releases/SHA256SUMS.txt"),
            )
        ],
    }
    release = updates.parse_release(raw)
    assert release.is_newer
    assert not release.can_download
    with pytest.raises(ValueError):
        updates.trusted_url("https://github.com@other.test/asset")


def test_download_checks_manifest_and_bytes(monkeypatch, tmp_path):
    content = b"MZ" + b"example EXE"
    digest = sha(content)
    monkeypatch.setattr(updates, "read_text", lambda *_: f"{digest} *TetherPin.exe\r\n")
    monkeypatch.setattr(updates, "open_url", lambda _: io.BytesIO(content))
    release = updates.Release("v1.1.0", "Title", "", len(content), f"sha256:{digest}", True)
    stopped = threading.Event()
    assert updates.download(release, tmp_path, lambda _: None, stopped) == digest
    assert (tmp_path / updates.EXE).read_bytes() == content
    monkeypatch.setattr(updates, "read_text", lambda *_: f"{'0' * 64}  TetherPin.exe\n")
    with pytest.raises(ValueError, match="不一致"):
        updates.expected_hash(release)


def test_installer_rejects_modified_files_before_replacing(tmp_path):
    target = tmp_path / "current.exe"
    package = tmp_path / updates.EXE
    target.write_bytes(b"previous")
    package.write_bytes(b"new")
    with pytest.raises(ValueError, match="校验失败"):
        updates.apply_update(target, package, sha(b"previous"), sha(b"corrupt"))
    with pytest.raises(ValueError, match="已变化"):
        updates.apply_update(target, package, sha(b"other"), sha(b"new"))
    assert target.read_bytes() == b"previous"
    updates.apply_update(target, package, sha(b"previous"), sha(b"new"))
    assert target.read_bytes() == b"new"

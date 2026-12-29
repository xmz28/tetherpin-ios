import asyncio
import os
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest


@pytest.fixture
def bridge(monkeypatch):
    root = Path(__file__).resolve().parents[1]
    monkeypatch.syspath_prepend(str(root / "tools"))
    monkeypatch.syspath_prepend(str(root / "macos/TetherPinMac"))
    import usb_bridge

    return usb_bridge


def test_bad_update_preserves_current_target(bridge):
    args = SimpleNamespace()
    bridge.update(args, "[31.5834765,120.4660492,10,0.9]")
    original = vars(args).copy()
    for invalid in ("[91,0,0,1]", "[0,181,0,1]", "[0,0,NaN,1]", "[0,0,0,0]"):
        with pytest.raises(ValueError):
            bridge.update(args, invalid)
        assert vars(args) == original


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX stdin pipe")
async def test_retarget_and_close_on_eof(bridge, monkeypatch):
    started = asyncio.Event()
    changed = asyncio.Event()
    closed = asyncio.Event()
    targets = []

    async def fake_run(args, **kwargs):
        targets.append(args.latitude)
        started.set()
        try:
            await changed.wait()
            targets.append(args.latitude)
            await asyncio.Future()
        finally:
            closed.set()

    def on_report(event):
        if event == "target_changed":
            changed.set()

    monkeypatch.setattr(bridge, "LocalAuthentication", object)
    monkeypatch.setattr(bridge, "run", fake_run)
    monkeypatch.setattr(bridge, "report", on_report)
    read, write = os.pipe()
    with os.fdopen(read, "rb") as reader, os.fdopen(write, "wb", buffering=0) as writer:
        monkeypatch.setattr(sys, "stdin", SimpleNamespace(buffer=reader))
        async with asyncio.timeout(3):
            task = asyncio.create_task(bridge.session())
            writer.write(b"[31,120,10,0.9]\n")
            await started.wait()
            writer.write(b"[32,120,10,0.9]\n")
            await changed.wait()
            writer.close()
            await task
    assert closed.is_set()
    assert targets == [31, 32]

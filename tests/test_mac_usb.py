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

    async def devices():
        return [SimpleNamespace(serial="fixture")]

    monkeypatch.setattr(bridge, "usb_devices", devices)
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


async def test_retry_pins_original_phone(bridge, monkeypatch):
    calls, events = [], []

    async def devices():
        return [SimpleNamespace(serial="original")]

    async def run(args, provider, report):
        calls.append(args.usb_serial)
        report("authentication_succeeded")
        if len(calls) == 1:
            raise EOFError()
        report("location_requested", sentences=[1, 2])

    async def immediate(_):
        pass

    monkeypatch.setattr(bridge, "usb_devices", devices)
    monkeypatch.setattr(bridge, "run", run)
    monkeypatch.setattr(bridge, "report", lambda event, **kw: events.append(event))
    monkeypatch.setattr(bridge.asyncio, "sleep", immediate)
    await bridge.supervise(SimpleNamespace(), object())
    assert calls == ["original", "original"]
    assert events.count("retry") == 1


async def test_subscription_timeout_limit(bridge, monkeypatch):
    events = []
    timeout = asyncio.timeout
    sleep = asyncio.sleep

    async def devices():
        return [SimpleNamespace(serial="original")]

    async def stalled(args, provider, report):
        report("authentication_succeeded")
        await asyncio.Future()

    def fast_timeout(_):
        deadline = timeout(None)
        schedule = deadline.reschedule
        deadline.reschedule = lambda _: schedule(asyncio.get_running_loop().time() + 0.01)
        return deadline

    monkeypatch.setattr(bridge, "usb_devices", devices)
    monkeypatch.setattr(bridge, "run", stalled)
    monkeypatch.setattr(bridge, "report", lambda event, **kw: events.append(event))
    monkeypatch.setattr(bridge.asyncio, "timeout", fast_timeout)
    monkeypatch.setattr(bridge.asyncio, "sleep", lambda _: sleep(0))
    with pytest.raises(ConnectionError, match="retry_limit"):
        await bridge.supervise(SimpleNamespace(), object())
    assert events.count("subscription_timeout") == 4
    assert events.count("retry") == 3


def test_bad_import_preserves_existing_identity(bridge, tmp_path, monkeypatch):
    monkeypatch.setattr(bridge, "SUPPORT", tmp_path)
    old = tmp_path / "Imported"
    old.mkdir()
    cert, key = tmp_path / "bad.p7b", tmp_path / "bad.pk8"
    cert.write_bytes(b"invalid")
    key.write_bytes(b"invalid")
    with pytest.raises(bridge.ProviderError):
        bridge.import_identity(cert, key)
    assert bridge.identity_directory()[0] == old
    assert list(old.iterdir()) == []


async def test_wait_for_original_phone(bridge, monkeypatch):
    seen = iter([[], ["other"], ["original"]])
    sleeps = []

    async def devices():
        return [SimpleNamespace(serial=value) for value in next(seen)]

    async def tick(seconds):
        sleeps.append(seconds)

    monkeypatch.setattr(bridge, "usb_devices", devices)
    monkeypatch.setattr(bridge.asyncio, "sleep", tick)
    await bridge.wait_for_phone("original")
    assert sleeps == [0.25, 0.25]


async def test_unplug_wait_is_cancellable(bridge, monkeypatch):
    async def devices():
        return []

    monkeypatch.setattr(bridge, "usb_devices", devices)
    with pytest.raises(TimeoutError):
        await bridge.wait_for_phone("original", timeout=0.02)
    pending = asyncio.create_task(bridge.wait_for_phone("original"))
    await asyncio.sleep(0.01)
    pending.cancel()
    with pytest.raises(asyncio.CancelledError):
        await pending

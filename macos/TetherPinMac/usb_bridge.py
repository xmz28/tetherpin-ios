"""Mac stdin controls for the Windows USB session. EOF always ends the session."""
import asyncio
import json
import os
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace

from local_mfi_v3_helper import LocalMfiV3, ProviderError, validate_identity
from pymobiledevice3.lockdown import create_using_usbmux
from pymobiledevice3.usbmux import list_devices

from iap2_location_bridge_windows.auth import AuthenticationProvider
from iap2_location_bridge_windows.cli import run

SUPPORT = Path.home() / "Library/Application Support/TetherPin Mac"
BUNDLED = Path(sys.executable).parent.parent / "Identity"


def identity_directory():
    custom = SUPPORT / "Imported"
    if custom.is_dir():
        return custom, "已导入"
    if getattr(sys, "frozen", False) and BUNDLED.is_dir():
        return BUNDLED, "内置"
    return SUPPORT / "Identity", "本机"


def import_identity(cert, key):
    files = (Path(cert), Path(key))
    if any(not path.is_file() or path.stat().st_size > 65536 for path in files):
        raise ValueError("无效文件")
    data = [path.read_bytes() for path in files]
    validate_identity(*data)
    SUPPORT.mkdir(mode=0o700, parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=SUPPORT) as temp:
        pair = Path(temp) / "pair"
        pair.mkdir(mode=0o700)
        for name, content in zip(("certificate.p7b", "identity.pk8"), data):
            path = pair / name
            path.write_bytes(content)
            path.chmod(0o600)
        dest = SUPPORT / "Imported"
        backup = Path(temp) / "previous"
        if dest.exists():
            dest.rename(backup)
        try:
            pair.rename(dest)
        except OSError:
            if backup.exists():
                backup.rename(dest)
            raise


async def usb_devices():
    return [d for d in await list_devices() if d.is_usb]


async def watch_devices():
    previous = None
    while os.getppid() != 1:
        try:
            devices = await asyncio.wait_for(usb_devices(), 4)
            current = tuple((d.devid, d.serial) for d in devices)
            if current != previous:
                label = "未连接 USB 设备" if not devices else "请只连接一台 iPhone"
                if len(devices) == 1:
                    phone = await asyncio.wait_for(create_using_usbmux(
                        serial=devices[0].serial, connection_type="USB", autopair=False), 5)
                    try:
                        info = phone.all_values
                        label = f"{info.get('DeviceName', 'iPhone')} · iOS {info.get('ProductVersion', '未知')}"
                    finally:
                        await phone.close()
                print(" ".join(label.split()), flush=True)
                previous = current
        except BrokenPipeError:
            return
        except Exception:
            previous = None
            print("请解锁设备并信任这台 Mac", flush=True)
        await asyncio.sleep(3)


class LocalAuthentication(AuthenticationProvider):
    def __init__(self):
        directory, self.source = identity_directory()
        os.environ["IAP2_LOCATION_BRIDGE_WINDOWS_CERT_FILE"] = str(directory / "certificate.p7b")
        os.environ["IAP2_LOCATION_BRIDGE_WINDOWS_KEY_FILE"] = str(directory / "identity.pk8")
        self.helper = LocalMfiV3()
        self.helper.load()

    async def request(self, operation, **fields):
        return self.helper.handle({"op": operation, **fields})

    async def close(self):
        pass


def report(event, **data):
    detail = data.get("identifier", data.get("count", ""))
    print(event, detail, flush=True)


def update(args, line):
    lat, lon, alt, hdop = json.loads(line)
    if not (-90 <= lat <= 90 and -180 <= lon <= 180 and
            -12000 <= alt <= 100000 and 0.1 <= hdop <= 99.9):
        raise ValueError("坐标或参数超出范围")
    args.latitude, args.longitude, args.altitude, args.hdop = lat, lon, alt, hdop


async def wait_for_phone(serial, timeout=90):
    # Absence does not consume handshake attempts. Never switch to a different phone.
    async with asyncio.timeout(timeout):
        while True:
            try:
                devices = await asyncio.wait_for(usb_devices(), 2)
                if any(device.serial == serial for device in devices):
                    return
            except (OSError, TimeoutError):
                pass
            await asyncio.sleep(0.25)


async def supervise(args, auth):
    devices = await asyncio.wait_for(usb_devices(), 5)
    if len(devices) != 1:
        raise ValueError("single_device_required")
    args.usb_serial = devices[0].serial
    args.report_every = 1
    for attempt in range(4):
        # Limit setup and subscription waits independently of the live stream.
        loop = asyncio.get_running_loop()
        async with asyncio.timeout(None) as deadline:
            def progress(event, **data):
                if event in ("authentication_succeeded", "location_stopped") or (
                    event == "location_requested" and not data.get("sentences")
                ):
                    deadline.reschedule(loop.time() + 20)
                elif event == "location_requested" and data.get("sentences"):
                    deadline.reschedule(None)
                report(event, **data)

            deadline.reschedule(loop.time() + 20)
            try:
                await run(args, provider=auth, report=progress)
                return
            except asyncio.CancelledError:
                if not deadline.expired():
                    raise
                report("subscription_timeout")
            except ProviderError:
                raise
            except Exception as exc:
                if "authentication" in str(exc).lower() or "rejected" in str(exc).lower():
                    raise
                report("interrupted", identifier=type(exc).__name__)
        if attempt == 3:
            raise ConnectionError("retry_limit")
        report("retry", count=attempt + 1)
        await asyncio.sleep((0.25, 0.75, 1.5)[attempt])
        await wait_for_phone(args.usb_serial)


async def session():
    args = SimpleNamespace(transport="usb", command="send", interval=1, duration=float("inf"))
    reader = asyncio.StreamReader()
    transport, _ = await asyncio.get_running_loop().connect_read_pipe(
        lambda: asyncio.StreamReaderProtocol(reader), sys.stdin.buffer)
    task = command = None
    try:
        first = await reader.readline()
        if not first:
            return
        update(args, first)
        auth = LocalAuthentication()
        report("identity_valid")
        task = asyncio.create_task(supervise(args, auth))
        while True:
            command = asyncio.create_task(reader.readline())
            await asyncio.wait([task, command], return_when=asyncio.FIRST_COMPLETED)
            if task.done():
                return task.result()
            line = command.result()
            if not line:
                break
            update(args, line)
            report("target_changed")
    finally:
        transport.close()
        pending = [t for t in (command, task) if t and not t.done()]
        for t in pending:
            t.cancel()
        await asyncio.gather(*pending, return_exceptions=True)


def main():
    try:
        if sys.argv[1] == "--devices":
            asyncio.run(watch_devices())
            return 0
        if sys.argv[1] in ("--identity", "--import"):
            if sys.argv[1] == "--import":
                import_identity(*sys.argv[2:])
            print(LocalAuthentication().source)
            return 0
        asyncio.run(session())
        report("closed")
    except Exception as exc:
        print("error", type(exc).__name__, flush=True)
        return 1
    return 0

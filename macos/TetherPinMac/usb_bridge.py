"""Mac stdin controls for the Windows USB session. EOF always ends the session."""
import asyncio
import json
import os
import sys
from pathlib import Path
from types import SimpleNamespace

from iap2_location_bridge_windows.auth import AuthenticationProvider
from iap2_location_bridge_windows.cli import run
from local_mfi_v3_helper import LocalMfiV3


class LocalAuthentication(AuthenticationProvider):
    def __init__(self):
        directory = Path.home() / "Library/Application Support/TetherPin Mac/Identity"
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
        task = asyncio.create_task(run(args, provider=auth, report=report))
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
        asyncio.run(session())
        report("closed")
    except Exception as exc:
        print("error", type(exc).__name__, str(exc)[:160], flush=True)
        return 1
    return 0

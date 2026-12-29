"""Drive the shared LAN inbox from the Mac app over a private stdin/stdout pipe."""

import argparse
import errno
import json
import sys
from pathlib import Path

from lan_transfer import TransferSession, local_address


def snapshot(session):
    return {
        "url": session.url,
        "invite": session.invite_url,
        "drop": session.drop_url,
        "folder": str(session.folder),
        "hasPassword": session.inbox.password_enabled(),
        "shares": [
            {"id": key, "path": str(path)} for key, path in session.shared_paths().items()
        ],
    }


def apply(session, request):
    action = request["action"]
    if action == "offer":
        if not session.offer(request["paths"]):
            raise ValueError("没有可添加的文件或文件夹。")
    elif action == "remove":
        session.remove(request["keys"])
    elif action == "folder":
        session.set_folder(Path(request["path"]))
    elif action == "password":
        session.set_password(request["password"])
    elif action == "reset":
        session.reset_pairing()
    else:
        raise ValueError("不支持的收件箱操作。")


def reply(payload):
    print(json.dumps(payload, ensure_ascii=True), flush=True)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--folder", type=Path, required=True)
    parser.add_argument("--database", type=Path, required=True)
    parser.add_argument("--address")
    parser.add_argument("--port", type=int, default=4993)
    args = parser.parse_args()
    try:
        address = args.address or local_address()
        try:
            session = TransferSession(args.folder, address, args.port, inbox_path=args.database)
        except OSError as exc:
            if exc.errno != errno.EADDRINUSE:
                raise
            session = TransferSession(args.folder, address, 0, inbox_path=args.database)
    except OSError as exc:
        reply({"error": f"无法开启收件箱：{exc}"})
        return 1

    try:
        reply({"state": snapshot(session)})
        for line in sys.stdin:
            try:
                request = json.loads(line)
                if request["action"] == "stop":
                    break
                apply(session, request)
                reply({"state": snapshot(session)})
            except (KeyError, OSError, ValueError) as exc:
                reply({"error": str(exc), "state": snapshot(session)})
    finally:
        session.close()
    return 0


if __name__ == "__main__":
    if sys.argv[1:2] in (["--usb"], ["--devices"], ["--identity"], ["--import"]):
        from usb_bridge import main as usb_main
        sys.exit(usb_main())
    sys.exit(main())

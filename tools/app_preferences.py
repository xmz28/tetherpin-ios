"""Local preferences for the portable Windows window."""
import json
import os
from contextlib import suppress
from pathlib import Path
from tempfile import NamedTemporaryFile


def preferences_path():
    return Path(os.environ["LOCALAPPDATA"]) / "TetherPin" / "preferences.json"


def load_preferences():
    try:
        result = json.loads(preferences_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return result if isinstance(result, dict) else {}


def save_preferences(tab, folder):
    target = preferences_path()
    temporary = None
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        with NamedTemporaryFile(dir=target.parent, delete=False, mode="w", encoding="utf-8") as stream:
            temporary = Path(stream.name)
            json.dump({"tab": tab, "receive_folder": str(folder)}, stream, ensure_ascii=False)
        temporary.replace(target)
    except OSError:
        return
    finally:
        if temporary:
            with suppress(OSError):
                temporary.unlink()

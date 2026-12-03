"""Keep the upstream interactive shell out of the frozen desktop app."""

import shutil
from importlib.metadata import distribution

SHELL_IMPORTS = (
    "from pygments import formatters, highlight, lexers\n",
    "from pymobiledevice3.utils import start_ipython_shell\n",
)


def prepare_overlay(destination):
    installed = distribution("pymobiledevice3")
    if installed.version != "9.40.0":
        raise ValueError("Recheck the interactive-shell imports before updating PyMobileDevice3")
    package = destination / "pymobiledevice3"
    shutil.copytree(installed.locate_file("pymobiledevice3"), package, dirs_exist_ok=True,
                    ignore=shutil.ignore_patterns("__pycache__"))
    connection = package / "service_connection.py"
    source = connection.read_text(encoding="utf-8")
    marker = "        start_ipython_shell(\n"
    if source.count(marker) != 1 or any(source.count(line) != 1 for line in SHELL_IMPORTS):
        raise ValueError("PyMobileDevice3 interactive-shell source has changed")
    for line in SHELL_IMPORTS:
        source = source.replace(line, "")
    imports = "".join("        " + line for line in SHELL_IMPORTS)
    connection.write_text(source.replace(marker, imports + "\n" + marker), encoding="utf-8")

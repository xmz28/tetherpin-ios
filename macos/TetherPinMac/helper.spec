import os
import sys
from pathlib import Path
from PyInstaller.utils.hooks import copy_metadata

here = Path(SPECPATH)
root = here.parents[1]
a = Analysis([str(here / "inbox_bridge.py")],
             pathex=[str(root / "tools"), str(root / "src")],
             datas=[(str(root / "tools/lan_ui"), "lan_ui")] + copy_metadata("pymobiledevice3"),
             excludes=["pytest", "tkinter"])
pyz = PYZ(a.pure)


def arm_binary(source):
    # Use exactly the same CPython build and package versions as the build host.
    base = Path(os.environ["TP_ARM_ROOT"])
    path = Path(source).resolve()
    host = Path(sys.base_prefix).resolve()
    packages = Path(sys.prefix).resolve() / "lib" / f"python{sys.version_info.major}.{sys.version_info.minor}" / "site-packages"
    if path.is_relative_to(packages):
        target = base / "site-packages" / path.relative_to(packages)
    elif path.is_relative_to(host):
        target = base / host.name.replace("x86_64", "aarch64") / path.relative_to(host)
    else:
        raise ValueError(f"Missing ARM mapping for {path}")
    if not target.is_file():
        raise FileNotFoundError(target)
    return str(target)


bootstrap = pyz.dependencies
for arch in os.environ["TP_ARCHS"].split(","):
    binaries = a.binaries
    pyz.dependencies = bootstrap
    if arch == "arm64" and os.uname().machine == "x86_64":
        binaries = [(dest, arm_binary(source) if kind in ("BINARY", "EXTENSION") else source, kind)
                    for dest, source, kind in binaries]
        pyz.dependencies = [(dest, arm_binary(source) if kind in ("BINARY", "EXTENSION") else source, kind)
                            for dest, source, kind in bootstrap]
    exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="tetherpin-inbox",
              target_arch=arch, console=True, codesign_identity=os.getenv("DEVELOPER_ID"))
    collection = COLLECT(exe, binaries, a.datas, name=arch)

"""Reject mixed-architecture runtime bundles, including nested Python extensions."""
import subprocess
import sys
from pathlib import Path

bundle, arch = Path(sys.argv[1]), sys.argv[2]
count = 0
for path in bundle.rglob("*"):
    if not path.is_file() or path.is_symlink():
        continue
    with path.open("rb") as file:
        magic = file.read(4).hex()
    if magic in ("cffaedfe", "cafebabe", "cafebabf", "feedfacf", "cefaedfe"):
        subprocess.run(["lipo", str(path), "-verify_arch", arch], check=True)
        count += 1
if count < 3:
    raise SystemExit("Incomplete runtime")
print(f"{arch}: {count} Mach-O files verified")

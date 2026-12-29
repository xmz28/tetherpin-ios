#!/usr/bin/env bash
set -euo pipefail

here="$(cd "$(dirname "$0")" && pwd)"
root="$(cd "$here/../.." && pwd)"
python="${PYTHON:-python3}"
build="$here/build"
mkdir -p "$build"
stage="$(mktemp -d "$build/.stage.XXXXXXXX")"
trap 'rm -rf "$stage"' EXIT
export TP_ARCHS="${ARCH:-$(uname -m)}"
IFS=, read -ra targets <<< "$TP_ARCHS"
if [[ -n "${NOTARY_PROFILE:-}" && -z "${DEVELOPER_ID:-}" ]]; then
    echo "Developer ID required for notarization" >&2
    exit 1
fi
if [[ -n "${IDENTITY_DIR:-}" ]]; then
    PYTHONPATH="$root/tools" "$python" - "$IDENTITY_DIR" <<'PYTHON'
from local_mfi_v3_helper import validate_identity
from pathlib import Path
import sys
folder = Path(sys.argv[1])
validate_identity((folder / "certificate.p7b").read_bytes(), (folder / "identity.pk8").read_bytes())
PYTHON
fi
icon="$root/ios/TetherPin/Assets.xcassets/AppIcon.appiconset/AppIcon.png"
mkdir "$stage/AppIcon.iconset"
for size in 16 32 128 256 512; do
    for scale in 1 2; do
        suffix=""
        if [[ $scale == 2 ]]; then suffix="@2x"; fi
        pixels=$((size * scale))
        sips -z "$pixels" "$pixels" "$icon" --out "$stage/AppIcon.iconset/icon_${size}x${size}${suffix}.png" >/dev/null
    done
done
iconutil -c icns "$stage/AppIcon.iconset" -o "$stage/AppIcon.icns"

"$python" -m PyInstaller -y --distpath "$stage/dist" --workpath "$stage/work" "$here/helper.spec"

for architecture in "${targets[@]}"; do
    [[ "$architecture" == x86_64 || "$architecture" == arm64 ]] || exit 1
    xcrun swiftc -whole-module-optimization -O -parse-as-library -swift-version 5 \
        -target "$architecture-apple-macos14.0" \
        "$root/ios/Vendor/Reloc/CoordinateTransform.swift" "$here"/Sources/*.swift \
        -o "$stage/ui-$architecture"
    bash "$here/package.sh" "$architecture" "$stage/ui-$architecture" \
        "$stage/dist/$architecture" "$stage/AppIcon.icns"
done

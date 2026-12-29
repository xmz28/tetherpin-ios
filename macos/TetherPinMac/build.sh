#!/usr/bin/env bash
set -euo pipefail

here="$(cd "$(dirname "$0")" && pwd)"
root="$(cd "$here/../.." && pwd)"
architecture="${ARCH:-$(uname -m)}"
python="${PYTHON:-python3}"
build="$here/build"
mkdir -p "$build"
stage="$(mktemp -d "$build/.stage.XXXXXXXX")"
trap 'rm -rf "$stage"' EXIT
app="$stage/TetherPin Mac.app"
archive="$stage/TetherPin Mac-$architecture.zip"

mkdir -p "$app/Contents/MacOS" "$app/Contents/Resources"
cp "$here/Info.plist" "$app/Contents/Info.plist"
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
iconutil -c icns "$stage/AppIcon.iconset" -o "$app/Contents/Resources/AppIcon.icns"
cp "$root/ios/LICENSE" "$app/Contents/Resources/Reloc-AGPL.txt"
xcrun swiftc -O -parse-as-library -swift-version 5 \
    -target "$architecture-apple-macos14.0" \
    "$root/ios/Vendor/Reloc/CoordinateTransform.swift" "$here"/Sources/*.swift -o "$app/Contents/MacOS/TetherPinMac"

"$python" -m PyInstaller --noconfirm --clean --onedir \
    --target-architecture "$architecture" --name tetherpin-inbox \
    --paths "$root/src" --copy-metadata pymobiledevice3 --paths "$root/tools" --add-data "$root/tools/lan_ui:lan_ui" \
    --distpath "$stage/dist" --workpath "$stage/python-build" --specpath "$stage" \
    "$here/inbox_bridge.py"
mv "$stage/dist/tetherpin-inbox" "$app/Contents/Resources/Inbox"
cp "$root/LICENSE" "$app/Contents/Resources/LICENSE"

codesign --force --sign - "$app"
codesign --verify --deep --strict "$app"
ditto -c -k --keepParent "$app" "$archive"

published_app="$build/TetherPin Mac.app"
if [[ -d "$published_app" ]]; then
    mv "$published_app" "$stage/previous.app"
fi
if ! mv "$app" "$published_app"; then
    if [[ -d "$stage/previous.app" ]]; then
        mv "$stage/previous.app" "$published_app"
    fi
    exit 1
fi
mv -f "$archive" "$build/$(basename "$archive")"
printf '%s\n' "$published_app" "$build/$(basename "$archive")"

#!/usr/bin/env bash
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
root="$(cd "$here/../.." && pwd)"
architecture="$1"
build="$here/build"
version=$(plutil -extract CFBundleShortVersionString raw "$here/Info.plist")
stage="$(mktemp -d "$build/.package.XXXXXXXX")"
trap 'rm -rf "$stage"' EXIT
app="$stage/TetherPin Mac.app"
archive="$stage/TetherPin-Mac-$version-$architecture.zip"
resources="$app/Contents/Resources"
mkdir -p "$app/Contents/MacOS" "$resources"
cp "$here/Info.plist" "$app/Contents/Info.plist"
cp "$2" "$app/Contents/MacOS/TetherPinMac"
ditto "$3" "$resources/Inbox"
cp "$4" "$resources/AppIcon.icns"
cp "$root/ios/LICENSE" "$resources/Reloc-AGPL.txt"
cp "$root/LICENSE" "$root/THIRD_PARTY_NOTICES.md" "$resources/"
if [[ -n "${IDENTITY_DIR:-}" ]]; then
    mkdir "$resources/Identity"
    cp "$IDENTITY_DIR/certificate.p7b" "$IDENTITY_DIR/identity.pk8" "$resources/Identity/"
    chmod 644 "$resources/Identity/"*
fi
"${PYTHON:-python3}" "$here/check_arch.py" "$app" "$architecture"
if [[ -n "${DEVELOPER_ID:-}" ]]; then
    codesign --force --options runtime --timestamp --sign "$DEVELOPER_ID" "$app"
else
    codesign --force --sign - "$app"
fi
codesign --verify --deep --strict "$app"
if [[ -n "${IDENTITY_DIR:-}" && "$(uname -m)" == "$architecture" ]]; then
    mkdir "$stage/home"
    source=$(HOME="$stage/home" "$resources/Inbox/tetherpin-inbox" --identity)
    [[ "$source" == 内置 ]] || exit 1
fi
ditto -c -k --keepParent "$app" "$archive"
if [[ -n "${NOTARY_PROFILE:-}" ]]; then
    xcrun notarytool submit "$archive" --keychain-profile "$NOTARY_PROFILE" --wait
    xcrun stapler staple "$app"
    xcrun stapler validate "$app"
    spctl --assess --type execute "$app"
    ditto -c -k --keepParent "$app" "$archive"
fi
unzip -tq "$archive"
dest="$build/$architecture"
mkdir -p "$dest"
if [[ -d "$dest/TetherPin Mac.app" ]]; then
    mv "$dest/TetherPin Mac.app" "$stage/previous.app"
fi
if ! mv "$app" "$dest/"; then
    if [[ -d "$stage/previous.app" ]]; then mv "$stage/previous.app" "$dest/TetherPin Mac.app"; fi
    exit 1
fi
mv "$archive" "$build/"
echo "$build/$(basename "$archive")"

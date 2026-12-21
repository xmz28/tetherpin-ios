#!/usr/bin/env bash
# 构建 TetherPin Mac.app：SwiftUI/MapKit 界面 + iAP2 配件发送器驱动
# 依赖：Xcode Command Line Tools（swiftc）
set -euo pipefail

HERE="$(cd "$(dirname "$0")" && pwd)"
APP="$HERE/build/TetherPin Mac.app"
ARCH="${ARCH:-arm64}"
MIN_MACOS="${MIN_MACOS:-14.0}"

if ! command -v swiftc >/dev/null 2>&1; then
  echo "缺少 swiftc，请先安装 Command Line Tools：xcode-select --install" >&2
  exit 1
fi

rm -rf "$APP"
mkdir -p "$APP/Contents/MacOS" "$APP/Contents/Resources"
cp "$HERE/Info.plist" "$APP/Contents/Info.plist"

swiftc -O -parse-as-library -swift-version 5 \
  -target "${ARCH}-apple-macos${MIN_MACOS}" \
  -framework SwiftUI -framework MapKit -framework AppKit \
  "$HERE/Sources/main.swift" \
  -o "$APP/Contents/MacOS/TetherPinMac"

codesign --force --deep -s - "$APP" >/dev/null 2>&1 || true

echo "已生成：$APP"
echo "直接运行：open \"$APP\""
echo "首次打开若被 Gatekeeper 拦截：xattr -dr com.apple.quarantine \"$APP\""
echo "Intel Mac 构建：ARCH=x86_64 ./build.sh"

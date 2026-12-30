#!/usr/bin/env bash
# 准备 macOS 端后端：克隆上游 accessory-location、装依赖、导入实验性认证材料，
# 并把仓库位置写入 TetherPin Mac 的配置文件。
#
# 用法：./setup-backend.sh [安装目录]
# 默认安装目录：$HOME/accessory-location
set -euo pipefail

DEST="${1:-$HOME/accessory-location}"

command -v git >/dev/null 2>&1 || { echo "缺少 git" >&2; exit 1; }
command -v uv >/dev/null 2>&1 || { echo "缺少 uv，请先安装：brew install uv" >&2; exit 1; }

if [ ! -d "$DEST/.git" ]; then
  echo "▸ 克隆上游：https://github.com/aur3l14no/accessory-location.git → $DEST"
  git clone --depth 1 https://github.com/aur3l14no/accessory-location.git "$DEST"
fi

cd "$DEST"
echo "▸ 同步 Python 依赖"
uv sync

echo "▸ 导入实验性认证材料（下载 DiPlay v0.2.7 APK 并校验 SHA-256）"
uv run python tools/import_diplay_identity.py --download

mkdir -p "$HOME/Library/Application Support/TetherPinMac"
printf '{"backendRepo": "%s"}\n' "$DEST" > \
  "$HOME/Library/Application Support/TetherPinMac/config.json"

echo
echo "✓ 后端就绪：$DEST"
echo "  配置文件：$HOME/Library/Application Support/TetherPinMac/config.json"
echo "  下一步：解锁 iPhone、连 USB、点「信任」，然后 ./build.sh 构建并打开 App。"
echo "  注意：认证材料只存在本机，不要提交到任何仓库。"

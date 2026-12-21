# TetherPin Mac

macOS 14 或更新版本的本机测试版。SwiftUI 地图选点参考了 [oktake 提交的 PR #6](https://github.com/xmz28/tetherpin-ios/pull/6)。局域网收件箱复用 TetherPin 1.1.0 的服务、手机网页与消息存储。

- **地图选点**：地图点击、城市预设、坐标、海拔和 HDOP 输入、Mac 本机定位。三个常用地点支持保存、重命名和清空。选点可复制或导出 GPX，用于 Xcode 定位测试。
- **局域网收件箱**：Mac 上开启服务后，手机在同一局域网扫码。支持设备配对、访问密码、访客文件投递、文字和文件记录，以及选取或拖入共享文件和文件夹。从 Mac 浏览器也可进入收件箱。默认将文件存到下载目录下的 `TetherPin`，可更改目录。登录后自动开启可在应用内启用；启用后手动打开应用也会开启收件箱。
- **收件箱数据**：配对和记录保存在 `~/Library/Application Support/TetherPin Mac/inbox.sqlite3`。关闭收件箱或退出应用会关闭服务。网页使用局域网 HTTP。
- **定位验证**：此版提供选点与 Xcode GPX 工作流。没有接入 USB 配件定位后端。

## 本机构建

用 Xcode 命令行工具、支持当前架构的 Python 3.11+ 和 PyInstaller 6。在仓库根目录运行：

```sh
python3 -m venv .venv/macos
.venv/macos/bin/python -m pip install 'pyinstaller>=6,<7'
PYTHON="$PWD/.venv/macos/bin/python" macos/TetherPinMac/build.sh
```

默认构建当前架构。产物位于 `macos/TetherPinMac/build/TetherPin Mac.app` 及同目录的便携 ZIP。包内包含收件箱运行时，运行端无需另装 Python。测试包使用临时签名，适合本机构建和测试。

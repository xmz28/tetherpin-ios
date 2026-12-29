# TetherPin Mac

macOS 14 或更新版本的本机测试版。SwiftUI 地图选点参考了 [oktake 提交的 PR #6](https://github.com/xmz28/tetherpin-ios/pull/6)。局域网收件箱复用 TetherPin 1.1.0 的服务、手机网页与消息存储。

- **地图选点**：地图点击、城市预设、坐标、海拔和 HDOP 输入、Mac 本机定位。三个常用地点支持保存、重命名和清空。选点可复制或导出 GPX，用于 Xcode 定位测试。
- **局域网收件箱**：Mac 上开启服务后，手机在同一局域网扫码。支持设备配对、访问密码、访客文件投递、文字和文件记录，以及选取或拖入共享文件和文件夹。从 Mac 浏览器也可进入收件箱。默认将文件存到下载目录下的 `TetherPin`，可更改目录。登录后自动开启可在应用内启用；启用后手动打开应用也会开启收件箱。
- **收件箱数据**：配对和记录保存在 `~/Library/Application Support/TetherPin Mac/inbox.sqlite3`。关闭收件箱或退出应用会关闭服务。网页使用局域网 HTTP。
- **USB 定位**：通过数据线连接一台已信任这台 Mac 的 iPhone，打开苹果地图，再从地图选点或选择「无锡学院」并开始定位。输入、收藏及发送均使用 WGS-84，仅地图显示与点击转换大陆坐标。旧版直接从大陆地图点击保存的收藏需重新选取。运行中换点自动更新，诊断日志区分鉴权、订阅、链路确认。请在手机点「我的位置」验证，停止后拔线确认恢复。
- **本地身份**：请将有使用授权的 certificate.p7b、identity.pk8 放在 `~/Library/Application Support/TetherPin Mac/Identity/`，仅允许当前用户读取。源码和 Mac 构建产物均不附带身份文件。
- **共享与投屏**：可查看 SMB 目录，以管理员授权添加或移除名为 TetherPin 的只读共享。文件共享开关、账户权限与 AirPlay 接收器由 macOS 管理。可启动已安装的 Popyachsa AirPlay，或在支持的 Mac 上使用系统接收器。
- **检查更新**：手动检查最近 100 条 GitHub 发布中的 macos-vX.Y.Z 正式版本。大陆转换复用 iOS 的 Reloc 移植代码，许可见 ios/LICENSE。

## 本机构建

用 Xcode 命令行工具、支持当前架构的 Python 3.11+ 和 PyInstaller 6。在仓库根目录运行：

```sh
python3 -m venv .venv/macos
.venv/macos/bin/python -m pip install 'pyinstaller>=6,<7' 'pymobiledevice3==9.40.0' 'cryptography>=43,<47'
PYTHON="$PWD/.venv/macos/bin/python" macos/TetherPinMac/build.sh
```

默认构建当前架构。产物位于 `macos/TetherPinMac/build/TetherPin Mac.app` 及同目录的便携 ZIP。包内包含收件箱运行时，运行端无需另装 Python。测试包使用临时签名，适合本机构建和测试。

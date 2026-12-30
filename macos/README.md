# TetherPin Mac

macOS 14 或更新版本的桌面应用。SwiftUI 地图选点参考了 [oktake 提交的 PR #6](https://github.com/xmz28/tetherpin-ios/pull/6)。局域网收件箱复用 TetherPin 1.1.0 的服务、手机网页与消息存储。

- **地图选点**：地图点击、城市预设、坐标、海拔和 HDOP 输入、Mac 本机定位。三个常用地点支持保存、重命名和清空。选点可复制或导出 GPX，用于 Xcode 定位测试。
- **局域网收件箱**：Mac 上开启服务后，手机在同一局域网扫码。优先使用以太网，其次是 Wi-Fi，跳过 VPN 隧道。切换网络后请关闭收件箱，刷新并选择监听网络，再启动和扫码。支持设备配对、访问密码、访客文件投递、文字和文件记录，以及选取或拖入共享文件和文件夹。从 Mac 浏览器也可进入收件箱。默认将文件存到下载目录下的 `TetherPin`，可更改目录。登录后自动开启可在应用内启用；启用后手动打开应用也会开启收件箱。
- **收件箱数据**：配对和记录保存在 `~/Library/Application Support/TetherPin Mac/inbox.sqlite3`。关闭收件箱或退出应用会关闭服务。网页使用局域网 HTTP。
- **USB 定位**：通过数据线连接一台已信任这台 Mac 的 iPhone，打开苹果地图，再从地图选点或搜索地点并开始定位。输入、收藏及发送均使用 WGS-84，仅地图显示与点击转换大陆坐标。旧版直接从大陆地图点击保存的收藏需重新选取。运行中换点自动更新，诊断日志区分鉴权、订阅、链路确认。请在手机点「我的位置」验证，停止后拔线确认恢复。
- **连接状态**：显示 USB 设备和系统版本、身份校验、累计确认数、时间和重连次数。连接建立或等待订阅超过 20 秒会尝试恢复，最多重连原设备三次。断线后每 250 毫秒检查一次原设备，单次等待最多 90 秒，等待期间可随时停止。请勿同时连接多台手机。换点以手机核对结果为准。
- **配件身份**：便携发布包包含可提取的共享配件证书和私钥。源码不包含身份文件。可以同时选择有权使用的 .p7b 与 .pk8 文件导入，验证通过才覆盖本地导入项。优先使用用户导入的身份，其次为内置身份，最后兼容旧版 Identity 目录。退出应用后移走 `~/Library/Application Support/TetherPin Mac/Imported/` 可恢复默认选择。
- **共享与投屏**：在系统设置开启文件共享并配置用户，以管理员授权添加 TetherPin 共享。默认为只读，取消「仅允许读取」后按账户权限写入。仅能移除本应用在本机登记且路径一致的共享，旧版共享请从系统设置管理。支持启动、请求退出已安装的 Popyachsa AirPlay 和查看进程状态，系统接收器由 macOS 管理。镜像连接请在 iPhone 控制中心核对。
- **更新**：关于页只列出 `macos-vX.Y.Z` 正式版，按当前应用架构下载 ZIP，通过 GitHub 附件 SHA-256 校验后保存。退出应用后手动解压替换。大陆坐标转换复用 iOS 的 Reloc 移植代码，许可见 ios/LICENSE。

## 安装与本机构建

需要 macOS 14 或更新版本。Apple 芯片选 arm64，Intel 选 x86_64。解压到应用程序目录即可，无需另装 Python。临时签名测试包可能被系统阻止，建议使用可信来源的签名公证包或本机编译。不要关闭系统安全保护。

在装有 Xcode 命令行工具和 uv 的 Mac 上，从仓库根目录执行以下命令。

```sh
uv venv --python 3.12 .venv/macos
export PYTHON="$PWD/.venv/macos/bin/python"
uv pip install --python "$PYTHON" pyinstaller==6.22.3 pymobiledevice3==9.40.0 'cryptography>=43,<47'
macos/TetherPinMac/build.sh
```

默认按当前架构构建，不附带身份。在本机按需设置 `IDENTITY_DIR` 指向有分发权限的 certificate.p7b、identity.pk8 所在目录。设置 `DEVELOPER_ID` 选择签名证书，另设 `NOTARY_PROFILE` 可使用本机钥匙串中的公证配置提交并装订。未设置签名证书时仅作临时签名。

Intel Mac 使用 uv 管理的 CPython 3.12 环境交叉构建时，沿用上面的 PYTHON 变量并执行以下命令。需在 Apple 芯片设备上另行验证运行。

```sh
export TP_ARM_ROOT="$(mktemp -d)"
macos/TetherPinMac/cross-arm.sh
ARCH=x86_64,arm64 macos/TetherPinMac/build.sh
```

输出位于 `macos/TetherPinMac/build/<架构>/TetherPin Mac.app` 和 `build/TetherPin-Mac-<版本>-<架构>.zip`。Mac 标签为 `macos-v<版本>`，使用非 Latest 发布，保留 Windows 的 Latest 入口。

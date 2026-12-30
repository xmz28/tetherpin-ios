![TetherPin](docs/images/banner.webp)

**简体中文** · [English](README.en.md)

[![Windows x64](https://img.shields.io/badge/Windows-x64-0078D4)](https://github.com/xmz28/tetherpin-ios/releases/latest) [![Release](https://img.shields.io/github/v/release/xmz28/tetherpin-ios)](https://github.com/xmz28/tetherpin-ios/releases/latest)

**用 Windows 或 Mac 与 iPhone 互传文件、镜像屏幕，或通过 USB 设置位置。** 只想临时传文件，可以直接用网页版。

## macOS

在 [发布列表](https://github.com/xmz28/tetherpin-ios/releases) 中查找 `macos-v` 版本。macOS 14 及以上，在「关于本机」查看芯片，Apple 芯片选 `arm64`，Intel 选 `x86_64`。解压后把 TetherPin Mac 拖入「应用程序」。临时签名包未公证，系统可能阻止打开。请先核实来源及校验值，或按 [Mac 构建说明](macos/README.md) 自行构建。

用数据线接入一台已信任这台 Mac 的 iPhone。搜索地点或点击地图，选择「开始定位」，在苹果地图核对蓝点。结束后停止、拔线并重新定位。Mac 便携包内含可提取的共享配件证书和私钥，源码不含身份文件。局域网收件箱、SMB 共享及 AirPlay 接收器入口可独立使用。

收件箱优先使用以太网，跳过 VPN 隧道。切换网络后请关闭再开启收件箱，必要时在「监听网络」选择 Wi-Fi 并重新扫码。

## iPhone 本机定位

[下载 iOS 1.0.0 未签名 IPA](https://github.com/xmz28/tetherpin-ios/releases/download/ios-v1.0.0/TetherPin-1.0.0.ipa) · [源码构建与使用说明](ios/README.md)

在 iPhone 上选点即可测试位置，无需连接电脑。使用自己的签名工具签名安装，允许精确定位，点选地图后选择「开始定位」。运行中可轻点地图换点。用「实测与日志」查看定位来源和误差，结束时点「停止并恢复」并确认手机定位已恢复。

最低部署版本为 iOS 17。开发版已在 iPhone 17 Pro Max（iOS 27.2.1）验证。依赖系统私有配件接口，兼容性随系统版本变化。IPA 含共享配件证书和匹配私钥，可从包内提取。源码不含这两个文件。

## Windows 下载与运行

从 [Latest Release](https://github.com/xmz28/tetherpin-ios/releases/latest) 下载 [TetherPin.exe](https://github.com/xmz28/tetherpin-ios/releases/latest/download/TetherPin.exe)，双击运行。

| 想做什么 | 从这里开始 |
| --- | --- |
| 双向传文件 | 打开[网页版](https://xmz28.github.io/tetherpin-ios/)扫码配对，或用[便携版](#局域网传文件)离线传输 |
| 投到电脑 | [AirPlay 投屏](#airplay-投屏)，首次使用需下载接收器 |
| 地图选点 | [USB 定位](#usb-定位)，需要 Apple USB 驱动 |

发布提供一个 Windows x64 单文件程序 **TetherPin.exe**，内置配件证书和匹配私钥，首次使用也无需下载认证材料。源码仓库不包含证书和私钥。

启动时会在后台检查本机已安装的 Apple USB 驱动，无需先连接手机。检测到驱动后正常使用，缺少驱动时在状态栏提示安装。权限导致检测无法完成时，可通过安装入口和 Apple 设备手动确认。

EXE 自带 Python 运行环境。Windows 仍需 Apple 设备或 iTunes 提供的 USB 驱动和服务。缺少时可点「安装 USB 支持」，程序确认后通过 WinGet 从 Microsoft Store 安装 Apple 设备，失败时打开官方商店页面。

地图加载、IP 定位和驱动安装需要网络。EXE 当前未做 Authenticode 签名。

## 使用步骤

### 局域网传文件

**免安装网页版**

[![TetherPin 网页互传示意图](docs/assets/tetherpin-web-transfer.png)](https://xmz28.github.io/tetherpin-ios/)

1. 让电脑和 iPhone 接入同一个能互通的局域网。电脑打开 [TetherPin 网页互传](https://xmz28.github.io/tetherpin-ios/)，iPhone 用相机扫描电脑上的二维码。二维码有效期为 10 分钟。
2. 电脑可拖入多个文件。iPhone 可从相册或「文件」App 选择文件。接收方点「下载」，传完后点「保存文件」。单个文件最多 256 MiB。

两台设备都需要访问网页和配对服务。配对完成后，文件通过 WebRTC 在局域网直传。如果网页提示无法连接配对服务，可使用下方的便携版入口。

**Windows 便携版**

让手机和电脑接入同一个能互通的局域网。在 TetherPin 的「局域网收件箱」扫码自动配对，或先设置访问密码，再在其他设备的浏览器打开显示的网址并输入密码。选择「仅上传文件」可以免配对投递，也可在电脑端复制投递链接。已配对设备可以发送文字、照片和文件，并查看保存在电脑上的消息记录。电脑可添加文件或文件夹供浏览下载。收件目录可以更改，Windows 登录后自动开启可在页面勾选。网页入口使用局域网 HTTP，请在可信网络中使用。

经常使用时，可点「开启 Windows 共享」。在 iPhone「文件」App 里选「连接服务器」，粘贴程序显示的服务器地址，选择「注册用户」，用程序显示的完整 Windows 用户名和账号密码登录，再打开「TetherPin」共享目录。登录使用 Windows 账号密码，PIN 无法用于 SMB 登录。

<details>
<summary>查看 Windows 便携版传文件界面</summary>

![TetherPin](docs/assets/tetherpin-portable-transfer.png)

</details>

### AirPlay 投屏

让 iPhone 和电脑接入同一局域网。在「投屏」首次点「下载」获取接收器，下载完成后点「启动」。打开 iPhone 控制中心，点「屏幕镜像」并选择电脑。结束时可在 iPhone 停止镜像，或在 TetherPin 点「停止」。

### USB 定位

1. 用支持数据传输的 USB 线连接 iPhone，解锁并信任电脑。先在 Apple 设备中确认电脑能识别手机。
2. 开启 iPhone「设置 → 隐私与安全性 → 定位服务」，在「系统服务」中开启「系统自定义」。允许苹果地图使用精确位置。
3. 在 TetherPin 选择预设、点击地图或输入坐标，点「开始模拟」。
4. 打开苹果地图，点「我的位置」，观察当前定位蓝点。必要时保持插线和程序发送，关闭定位服务约 10 秒后重新打开，再回地图请求位置。
5. 使用结束点「停止」，拔下 USB，并在苹果地图重新请求真实位置，确认恢复。

地图会记住上次的中心、缩放和选点，侧栏可保存三个常用地点，也可调整海拔和 HDOP。点击「本机位置」只会选取坐标并移动地图，确认后再点「开始模拟」。Windows 定位依赖系统服务和权限，IP 估算可能显示 VPN、代理或宽带出口所在地，可在地图上继续微调。

<a id="功能"></a>

<details>
<summary>功能</summary>

- 地图点击选点、拖动平移、平滑缩放，加载新瓦片时保留已浏览地图作缓冲。
- 香港九龙、东京、新加坡、旧金山预设，以及手动输入十进制度经纬度。
- 本机位置优先查询 Windows 定位服务，可利用 Wi-Fi 等系统定位来源，失败后查询出口 IP 的大致位置。
- 开始和停止 USB 定位，显示连接、配件认证和坐标发送状态。
- 提供官方 Apple 设备的安装入口。
- 局域网双向传文件。两端可直接用浏览器扫码互传，也可通过 Windows 便携版开启本地网页共享或 SMB 共享。
- 「投屏」支持把 iPhone 屏幕通过 AirPlay 镜像到 Windows。首次下载接收器，后续可从程序直接启动。
- 「关于」提供检查更新、版本记录和作者入口。抖音与支付宝入口悬停可显示二维码。

</details>

<a id="窗口与显示缩放"></a>

<details>
<summary>窗口与显示缩放</summary>

右侧操作面板使用紧凑布局，在 125% 等显示缩放或较小窗口下，超出的内容可通过面板滚动条或鼠标滚轮访问。鼠标位于地图上时，滚轮仍用于地图缩放。

</details>

## 常见问题

<details>
<summary>连接、传输与显示问题</summary>

**坐标已发送，但地图没移动**

此状态表示定位包获得 iAP2 链路确认，最终位置以 iPhone 蓝点为准。检查地图权限和「系统自定义」，尝试上述开关定位流程。

**重插后定位无效**

拔线会结束当前会话，重插并解锁后需要重新开始模拟。如果认证正常且开关定位仍无效，可拔线重启 iPhone，再连接重试。本项目曾在一次实测中通过重启恢复。

**地图暂时不可用**

等待网络恢复，或先用预设、手动经纬度选点。已浏览瓦片按缓存策略保存在电脑上。程序不会下载整座城市的离线地图。

**可以开启 Apple Watch 的地区功能吗**

程序提供配件定位。地区功能还取决于设备、系统和服务可用性。项目曾在用户设备上完成高血压通知设置，其他设备组合需要自行验证。

**退出后还显示旧位置**

退出程序不等于真实定位已恢复。拔线后重新请求位置，必要时开关定位服务、重开地图，并等待重新定位。

</details>

## 认证材料与本地数据

发布的 TetherPin.exe 内置共享配件证书和匹配私钥，内置数据可被提取。源码仓库排除这些文件。源码运行时，本机缺少身份材料则按需下载固定版本 DiPlay APK，校验 SHA-256 后在电脑端提取认证材料，APK 不会安装到 iPhone。

该共享身份来自 DiPlay 所引用的 Carlinkit 固件，第三方认证材料没有按本项目 GPL 许可证重新授权，详见[认证材料来源与边界](docs/authentication.md)。

认证缓存和地图缓存保存在 `%LOCALAPPDATA%\iap2-location-bridge-windows`。本机位置仅在点击按钮时查询，IP 回退通过 HTTPS 访问 ipwho.is。二维码图片随程序打包，显示二维码无需联网。

<a id="从源码运行"></a>

<details>
<summary>从源码运行</summary>

在 Windows x64 上安装 Python 3.12（含 Tcl/Tk）和 uv，然后执行：

```powershell
uv sync --locked --python 3.12
uv run --no-sync python tools/portable_gui.py
```

检查代码：

```powershell
uv run --no-sync ruff check src tests tools
uv run --no-sync pytest -p no:xonsh -q
```

</details>

<a id="打包-windows-单文件版"></a>

<details>
<summary>打包 Windows 单文件版</summary>

```powershell
uv pip install --python .venv\Scripts\python.exe pyinstaller==6.16.0
.venv\Scripts\python.exe -m PyInstaller --noconfirm TetherPin.spec
```

输出为 `dist/TetherPin.exe`。

主窗口「投屏」右侧的「关于」标签提供检查更新和版本记录。Windows 便携版从本项目的 GitHub Release 下载并校验 `TetherPin.exe`，更新时退出并替换原 EXE，随后重新打开。GitHub Release 需同时提供 `TetherPin.exe` 和包含其 SHA-256 的 `SHA256SUMS.txt`。

打包前在本机准备配件证书和匹配私钥。默认读取 `%LOCALAPPDATA%\iap2-location-bridge-windows\identity`，也可以使用环境变量指定：

```powershell
$env:TETHERPIN_IDENTITY_DIR = 'C:\你的本机认证目录'
.venv\Scripts\python.exe -m PyInstaller --noconfirm TetherPin.spec
Remove-Item Env:TETHERPIN_IDENTITY_DIR
```

目录须包含 `certificate.p7b` 和 `identity.pk8`。构建会检查文件存在，再将其加入 EXE，缺少材料时会停止。产物统一为 `dist/TetherPin.exe`。这些材料与 EXE 都已在 Git 忽略规则中，公开源码只保留读取和打包逻辑。

本地验证打包可在构建命令前设置 `$env:TETHERPIN_WITHOUT_IDENTITY = '1'`，构建后执行 `Remove-Item Env:TETHERPIN_WITHOUT_IDENTITY`。该包首次定位时仍走认证材料准备流程。

</details>

## 关注与支持

| 支付宝收款码 | 微信赞赏码 | 抖音关注码 |
| :---: | :---: | :---: |
| <img src="assets/coffee.png" alt="支付宝收款码" width="200"> | <img src="assets/wechat.png" alt="微信赞赏码" width="200"> | <img src="assets/douyin.png" alt="抖音关注码" width="200"> |
| [打开支付宝链接](https://qr.alipay.com/fkx16608y1puemmltuocze0) | [查看微信赞赏码大图](assets/wechat.png) | [关注作者（抖音）](https://v.douyin.com/x64M2NbYj0A/) |

Copyright © 2026 xmz28

## 来源与许可

- 本项目基于 [iap2-location-bridge-windows](https://github.com/xpqball/iap2-location-bridge-windows) 的提交 `3d0af910ac6868df99978f593adb2fcbd2de8cc1`，上游源自 [accessory-location](https://github.com/aur3l14no/accessory-location)。
- 协议与研究来源见[协议说明](docs/protocol.md)和[来源记录](docs/sources.md)。
- 地图数据来自 [© OpenStreetMap contributors](https://www.openstreetmap.org/copyright)。
- 源码按 [GPL-3.0-only](LICENSE) 发布，依赖遵循各自许可证，见[第三方声明](THIRD_PARTY_NOTICES.md)。

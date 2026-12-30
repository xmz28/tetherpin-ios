# TetherPin Mac（macOS GUI）

一个把 iAP2 配件定位接到 macOS 上的图形界面：左边是 MapKit 地图，点任意位置取点；右边是城市预设、坐标输入、链路状态和事件流。

**它不是 Windows 版的移植**，也不是重新实现协议。它驱动上游项目 [`aur3l14no/accessory-location`](https://github.com/aur3l14no/accessory-location) 的 Python 发送器，把 USB iAP2 配件通道（`com.apple.carkit.service`）包了一层原生界面。

```
┌─────────────── TetherPin Mac.app（SwiftUI + MapKit）────────────────┐
│  地图选点 / 预设 / 坐标 → 启停 → 事件流                             │
└───────────────────────────────┬────────────────────────────────────┘
                                │ 拉起子进程（uv run accessory-location send）
┌───────────────────────────────▼────────────────────────────────────┐
│  accessory-location（Python，iAP2 协议 + MFi-v3 认证 helper）        │
└───────────────────────────────┬────────────────────────────────────┘
                                │ USB
                             iPhone（配件定位）
```

## 和 Windows 版的关系

| | Windows（`TetherPin.exe`） | 本目录（`TetherPin Mac.app`） |
|---|---|---|
| 通道 | iAP2 配件（`com.apple.carkit.service`） | 同左 |
| 协议实现 | 仓库内 Python + Apple 设备服务 | 上游 `accessory-location`（GPL-3.0） |
| 认证材料 | 内置在 EXE 里 | 由用户本机导入，**不进仓库** |
| 平台前提 | Apple 设备/iTunes 的 USB 驱动 | macOS 自带，无需驱动 |

两者都不需要越狱、不需要在手机上装 App、不需要开发者模式。

## 构建

```bash
# 1. 准备后端（克隆上游、装依赖、导入实验性认证材料、写配置）
./scripts/setup-backend.sh            # 默认装到 ~/accessory-location

# 2. 编译（需要 Xcode Command Line Tools）
./build.sh                            # 产物：build/TetherPin Mac.app
open "build/TetherPin Mac.app"
```

Intel Mac 用 `ARCH=x86_64 ./build.sh`。

首次打开若被 Gatekeeper 拦截：`xattr -dr com.apple.quarantine "build/TetherPin Mac.app"`。

## 使用

1. 数据线连接 iPhone，解锁，点「信任」。
2. App 里选预设或点地图，按「开始发送定位」。
3. 右侧四个指示灯依次亮起：USB → 识别 → 认证 → 发送。
4. 手机上打开「地图」点定位按钮。若蓝点不动，把「设置 › 隐私与安全性 › 定位服务」关约 10 秒再打开，回地图重新请求一次。
5. 「停止并恢复真实定位」结束会话。

「持续发送」开关打开后，每段会话上限 1 小时（上游 CLI 的 `--duration` 硬限制），结束后自动续接下一段，短命失败按 2→4→8→16→30 秒退避重试，直到手动停止。关闭窗口时 App 会连带结束子进程，不留孤儿占用配件通道。

## 配置

后端仓库位置按以下顺序解析：

1. 环境变量 `TETHER_PIN_BACKEND`
2. `~/Library/Application Support/TetherPinMac/config.json` 里的 `backendRepo`
3. 默认 `~/accessory-location`

认证材料位置由上游决定（默认 `~/Library/Application Support/accessory-location/identity/`），本仓库不包含、不生成。

## 已知限制

- **一次只能有一个程序占用配件通道**，App 和命令行发送器同时开会互相抢占。
- **会话级生效**：停止发送或拔线，手机回到真实定位（部分 App 会缓存上一次位置，需要重启 App）。
- **认证身份是第三方共享的实验性材料**（来自 DiPlay 引用的 Carlinkit 固件），设备是否接受因机型/系统而异，Apple 一旦吊销即全体失效。详见上游的 `docs/authentication.md`。
- App 未做开发者签名与公证，只做了 ad-hoc 签名。
- 只在 macOS 14+ / arm64 上验证过；`ARCH=x86_64` 可编译但未实机测试。

## 许可

本目录代码随仓库按 GPL-3.0-only 发布。它依赖的 `accessory-location` 同为 GPL-3.0-only；第三方认证材料不属于任何一方的许可范围，也不随代码分发。

本项目与 Apple 无关联。仅用于在自己拥有的设备上做开发与测试；不少 App 的服务条款禁止模拟定位，使用后果自负。

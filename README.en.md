![TetherPin](docs/images/banner.webp)

[简体中文](README.md) · **English**

[![Windows x64](https://img.shields.io/badge/Windows-x64-0078D4)](https://github.com/xmz28/tetherpin-ios/releases/latest) [![Release](https://img.shields.io/github/v/release/xmz28/tetherpin-ios)](https://github.com/xmz28/tetherpin-ios/releases/latest)

**Transfer files between your iPhone and a Windows PC or Mac, mirror the screen or set a location over USB.** For a quick transfer you can use the browser alone.

## macOS

Look for a `macos-v` tag in [Releases](https://github.com/xmz28/tetherpin-ios/releases). On macOS 14 or later, choose `arm64` for Apple silicon or `x86_64` for Intel in About This Mac. Unzip and drag TetherPin Mac into Applications. macOS may block ad hoc builds without notarization. Verify the source and checksum or [build locally](macos/README.md).

Connect one unlocked iPhone over USB and trust the Mac. Search for a place or click the map, start positioning and verify the blue dot in Apple Maps. Stop, unplug and request a fresh fix afterward. Mac distribution builds contain an extractable shared accessory certificate and private key. Source archives omit both. The LAN inbox, SMB controls and AirPlay receiver shortcuts work independently of USB positioning.

The inbox prefers Ethernet and skips VPN tunnels. After a network change, stop the inbox, select Wi-Fi if needed, restart it and scan the new QR code.

## On-device location testing for iPhone

[Download the unsigned iOS 1.0.0 IPA](https://github.com/xmz28/tetherpin-ios/releases/download/ios-v1.0.0/TetherPin-1.0.0.ipa) · [Build and usage notes in Chinese](ios/README.md)

Sign and install the IPA, allow precise location, pick a point and tap 开始定位. Tap the map again to move the target. Check the source and distance in 实测与日志. Tap 停止并恢复 and verify that the phone has resumed normal positioning.

The deployment target is iOS 17. The development build was tested on an iPhone 17 Pro Max running iOS 27.2.1. Private accessory interfaces may change between system versions. The IPA contains a shared accessory certificate and extractable private key. Both are excluded from source archives.

## Windows download and setup

Download [TetherPin.exe](https://github.com/xmz28/tetherpin-ios/releases/latest/download/TetherPin.exe) from the [latest release](https://github.com/xmz28/tetherpin-ios/releases/latest) and run it on Windows x64.

| Task | Start here |
| --- | --- |
| Send or receive files | Pair on the [web](https://xmz28.github.io/tetherpin-ios/) or use the [portable app](#local-file-transfer) offline |
| Show iPhone on PC | [AirPlay mirroring](#airplay-mirroring) requires a receiver download on first use |
| Pick a map location | [USB location](#usb-location) requires Apple USB drivers |

The single-file executable includes Python, an accessory certificate and its matching private key. The source repository excludes these credentials. The executable is not Authenticode-signed.

On startup, TetherPin checks for Apple USB support in the background, even if no phone is connected. If the driver is missing, the status bar offers an installation entry. If permissions prevent detection, check manually using Apple Devices.

Apple Devices or iTunes must provide the Windows USB driver and services. The **Install USB support** action asks for confirmation, then uses WinGet to install Apple Devices from the Microsoft Store. If that fails, it opens the official store page. Internet access is required for map tiles, IP-based location and driver installation.

## Use

### Local file transfer

![Browser pairing](docs/assets/tetherpin-web-transfer.png)

**Browser transfer without installation**

1. Connect the computer and iPhone to the same local network and make sure they can reach each other. Open [TetherPin Web Transfer](https://xmz28.github.io/tetherpin-ios/) on the computer and scan the QR code with the iPhone camera. The code is valid for 10 minutes.
2. Drag one or more files into the page on the computer, or choose files from Photos or Files on the iPhone. On the receiving device, choose Download, then Save File when the transfer finishes. Each file can be up to 256 MiB.

Both devices need access to the web page and its pairing service. Once paired, files travel directly over the local network using WebRTC. If the page cannot reach the pairing service, use the portable app below.

**Portable Windows app**

Connect the devices to the same reachable local network. Open the LAN inbox in TetherPin and scan the QR code to pair, or set a password and enter it at the displayed address. The upload-only link accepts files without pairing. Paired devices can exchange text, photos and files, with history stored on the host. Use the sharing menu to offer files and folders, and choose a receive directory. The host can start at Windows sign-in. The local web page uses HTTP, so use it on a trusted network.

For regular access, enable Windows sharing in the same tab. In the iPhone Files app, choose **Connect to Server**, enter the displayed server address, and sign in as a registered user. Use the full Windows username shown in TetherPin and the Windows account password. A Windows PIN cannot be used for SMB. Open the **TetherPin** share.

<details>
<summary>Preview the Windows file transfer view</summary>

![TetherPin](docs/assets/tetherpin-portable-transfer.png)

</details>

### AirPlay mirroring

Connect the iPhone and PC to the same local network. Open the AirPlay tab, download the receiver on first use, and start it. Open **Screen Mirroring** in iPhone Control Center and select the PC. Stop mirroring from the iPhone or stop the receiver from TetherPin.

### USB location

1. Connect an iPhone with a data-capable USB cable, unlock it, and trust the computer. Confirm Apple Devices can see the phone.
2. On the iPhone, enable **Settings → Privacy & Security → Location Services → System Services → System Customization**. Allow Apple Maps to use precise location.
3. Choose a preset, click the map, or enter coordinates, then click **Start simulation**. The map restores the last view and selected point. Three favorites and optional altitude and HDOP settings are available.
4. Open Apple Maps and tap **My Location** to check the blue dot. If needed, keep the cable and program running, turn Location Services off for about 10 seconds, then turn it back on and request the location again.
5. Click **Stop**, unplug USB, and request the real location again in Apple Maps to confirm it has recovered.

**My location** only selects coordinates and moves the map. Start simulation separately after checking them. Windows location depends on system services and permission; IP fallback may point to a VPN, proxy or broadband exit, so adjust the point on the map if needed.

<a id="features"></a>

<details>
<summary>Features</summary>

- Click to select a map location, drag to pan, and zoom smoothly. Previously viewed tiles remain visible while new ones load.
- Presets for Kowloon, Tokyo, Singapore and San Francisco, plus manual decimal latitude and longitude.
- Find the computer's location using Windows location services first, with approximate public-IP geolocation as a fallback.
- Start and stop USB location updates and view connection, accessory authentication and coordinate delivery status.
- Links to install and open Apple's device software.
- Two-way file transfer on a local network. Pair two browsers with a QR code, or use the portable Windows app for local web or SMB sharing.
- Mirror the iPhone screen to Windows over AirPlay. Download the receiver on first use and launch it from TetherPin afterward.
- An About tab with update checks, release history, and author links. Hover over Douyin or the Alipay support button to show its QR code.

</details>

<a id="window-and-display-scaling"></a>

<details>
<summary>Window and display scaling</summary>

The right panel scrolls when content exceeds the available height, such as at 125% display scaling or in a small window. The mouse wheel still zooms the map when the pointer is over it.

</details>

## Troubleshooting

<details>
<summary>Connection, transfer and display issues</summary>

**Coordinates sent, but the map did not move** — This means the iAP2 link acknowledged the location packet. Check the iPhone's blue dot, Maps permission and System Customization, then try the Location Services toggle above.

**Location no longer works after reconnecting** — Unplugging ends the session. Reconnect, unlock and start the simulation again. If authentication succeeds but toggling Location Services does not help, restart the iPhone and reconnect. A restart restored one tested device.

**Map unavailable** — Wait for connectivity or choose a preset or manual coordinates. Viewed tiles are cached according to the cache policy; the app does not download entire cities for offline use.

**Can it enable Apple Watch regional features?** — The program supplies accessory location. Availability also depends on the device, OS and service. Hypertension notification setup succeeded on one user's device; other combinations require testing.

**The old location remains after quitting** — Quitting does not confirm real location has returned. Unplug the cable and request location again; if necessary, toggle Location Services, reopen Maps and wait for a new fix.

</details>

## Authentication and local data

The released EXE embeds a shared accessory certificate and matching private key, which can be extracted from the binary. The source repository excludes them. When running from source without local credentials, the app can download a pinned DiPlay APK, verify its SHA-256 and extract the authentication material on the computer; the APK is not installed on the iPhone.

The shared identity comes from Carlinkit firmware referenced by DiPlay. These third-party credentials are not relicensed under this project's GPL license. See [authentication provenance](docs/authentication.md).

Authentication and map caches are stored in `%LOCALAPPDATA%\iap2-location-bridge-windows`. Computer location is queried only when requested; IP fallback calls ipwho.is over HTTPS. QR images are bundled and require no network to display.

<a id="run-from-source"></a>

<details>
<summary>Run from source</summary>

Install Python 3.12 with Tcl/Tk and uv on Windows x64:

```powershell
uv sync --locked --python 3.12
uv run --no-sync python tools/portable_gui.py
```

Run checks:

```powershell
uv run --no-sync ruff check src tests tools
uv run --no-sync pytest -p no:xonsh -q
```

</details>

<a id="build-the-windows-executable"></a>

<details>
<summary>Build the Windows executable</summary>

```powershell
uv pip install --python .venv\Scripts\python.exe pyinstaller==6.16.0
.venv\Scripts\python.exe -m PyInstaller --noconfirm TetherPin.spec
```

The output is `dist/TetherPin.exe`. Prepare the accessory certificate and matching private key locally before packaging. The default directory is `%LOCALAPPDATA%\iap2-location-bridge-windows\identity`; alternatively:

```powershell
$env:TETHERPIN_IDENTITY_DIR = 'C:\path\to\your\local\identity'
.venv\Scripts\python.exe -m PyInstaller --noconfirm TetherPin.spec
Remove-Item Env:TETHERPIN_IDENTITY_DIR
```

The directory must contain `certificate.p7b` and `identity.pk8`. Packaging checks for both files and embeds them in the EXE; it stops if they are missing. Credentials and the EXE are ignored by Git.

For a local test build, set `$env:TETHERPIN_WITHOUT_IDENTITY = '1'` before packaging and clear it afterward with `Remove-Item Env:TETHERPIN_WITHOUT_IDENTITY`. This build prepares credentials on first use.

Open the **About** tab next to **AirPlay** to check for updates or browse release history. The Windows portable app verifies the downloaded EXE using the `SHA256SUMS.txt` file in the same GitHub release, then closes, replaces the existing EXE, and restarts.

</details>

## Follow and support

| Alipay QR code | WeChat appreciation code | Douyin QR code |
| :---: | :---: | :---: |
| <img src="assets/coffee.png" alt="Alipay QR code" width="200"> | <img src="assets/wechat.png" alt="WeChat appreciation code" width="200"> | <img src="assets/douyin.png" alt="Douyin QR code" width="200"> |
| [Open the Alipay link](https://qr.alipay.com/fkx16608y1puemmltuocze0) | [View full-size WeChat code](assets/wechat.png) | [Follow on Douyin](https://v.douyin.com/x64M2NbYj0A/) |

Copyright © 2026 xmz28

## Sources and license

- Based on [iap2-location-bridge-windows](https://github.com/xpqball/iap2-location-bridge-windows) commit `3d0af910ac6868df99978f593adb2fcbd2de8cc1`, originally based on [accessory-location](https://github.com/aur3l14no/accessory-location).
- See the [protocol](docs/protocol.md) and [sources](docs/sources.md) documents.
- Map data © [OpenStreetMap contributors](https://www.openstreetmap.org/copyright).
- Source code is [GPL-3.0-only](LICENSE). Dependencies retain their own licenses; see [third-party notices](THIRD_PARTY_NOTICES.md).

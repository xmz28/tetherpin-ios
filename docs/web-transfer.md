# 网页版局域网传文件

网页版入口位于 `docs/transfer/`。电脑打开网页，手机扫码加入。双方都可以发起传输，电脑也可以一次拖入多个文件。双方均可访问网页和信令服务时，文件通过 WebRTC 数据通道直连。网页没有配置 STUN 或 TURN，只交换局域网相关的 ICE 候选。

网页下方的「手机打不开网页？」指向现有的便携版 TetherPin。电脑在 TetherPin 的「传文件」页启动本地服务后，手机只需在同一个可互通的局域网中打开它显示的 IP 和端口。这个入口不需要 GitHub Pages 或网页信令。

## 部署

1. 从 `web-signaling/` 使用 Cloudflare Wrangler 运行 `npx wrangler deploy`。Worker 配置通过 SQLite Durable Object 管理配对会话，可以部署到 Workers Free。若使用 GitHub Pages 自定义域名，部署前把 `wrangler.toml` 里的 `PAGE_ORIGIN` 改成网页的完整来源（协议和主机，不含路径）。
2. 把 Worker 的 `wss://…workers.dev` 地址填入 `docs/transfer/config.js`。这里是公开地址，无需填账号凭据。
3. 在 GitHub 仓库的 Settings → Pages 中选择从 `main` 的 `/docs` 发布。网页入口是在项目 Pages 地址后加 `/transfer/`。如果仓库已有 Pages 发布流程，把 `docs/transfer/` 作为该站点的 `transfer/` 路径发布即可。

## 本地预览

在项目根目录运行 `python -m http.server 8000 --bind 127.0.0.1 --directory docs`。另开终端，在 `web-signaling/` 运行 `npx wrangler dev --var PAGE_ORIGIN:http://127.0.0.1:8000`。在本机打开 `http://127.0.0.1:8000/transfer/?signal=ws://127.0.0.1:8787`，然后在另一窗口打开配对链接。同机预览可验证网页流程，Windows 和 iPhone 的跨设备验证需使用两台设备可访问的 HTTPS 页面和信令服务。

## 使用范围

- 配对二维码有效期为五分钟。两端连通后，配对服务退出文件传输流程。
- 单个文件最多 256 MiB，每台设备每次会话最多共享 100 个文件。接收文件暂存在浏览器，传完后点「保存文件」。每个方向可以一次接收一个文件。
- 传输时保持两个网页打开。配对后出现直连失败时，检查两台设备是否能互通，再重新配对。

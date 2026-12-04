const ui = Object.fromEntries(
  [...document.querySelectorAll("[id]")].map(element => [element.id, element]),
);
const FILE_LIMIT = 256 * 1024 * 1024;
const CHUNK_SIZE = 16 * 1024;
const BUFFER_LIMIT = 512 * 1024;
const MAX_FILES = 100;
const PAIRING_TIMEOUT = 10 * 60_000;
const SIGNAL_HEARTBEAT = 15_000;
const DIRECT_TIMEOUT = 25_000;
const TRANSFER_TIMEOUT = 45_000;
const localFiles = new Map();
const remoteFiles = new Map();
let socket;
let peer;
let channel;
let connectionTimer;
let heartbeatTimer;
let transferTimer;
let receiving;
let sending;
let pendingSave;
let finished = false;

const roomId = new URLSearchParams(location.hash.slice(1)).get("join");
const guest = roomId !== null;
ui.restart.onclick = () => location.assign(location.pathname);

function closeSignaling() {
  clearInterval(heartbeatTimer);
  if (socket && socket.readyState < WebSocket.CLOSING) socket.close();
}

function stop(message) {
  if (finished) return;
  finished = true;
  clearTimeout(connectionTimer);
  clearTimeout(transferTimer);
  closeSignaling();
  peer?.close();
  ui.status.textContent = message;
  ui.pairing.hidden = true;
  ui.restart.hidden = false;
  ui.files.disabled = true;
  if (receiving) receiving = undefined;
  updateDownloads();
}

function startPairing() {
  const configured = window.TETHERPIN_SIGNALING;
  // Allow an explicit Worker override only when previewing on localhost.
  const local = ["localhost", "127.0.0.1"].includes(location.hostname);
  const endpoint = new URL((local && new URLSearchParams(location.search).get("signal")) || configured);
  if (endpoint.protocol !== "wss:" && !(local && endpoint.protocol === "ws:" &&
      ["localhost", "127.0.0.1"].includes(endpoint.hostname))) {
    throw new Error("信令服务需要使用安全连接。");
  }
  const id = guest ? roomId : crypto.randomUUID().replaceAll("-", "");
  if (!/^[a-f0-9]{32}$/.test(id)) throw new Error("配对链接无效，请重新扫码。");
  endpoint.pathname = "/pair/" + id + (guest ? "/guest" : "/host");

  ui.status.textContent = guest ? "正在加入配对…" : "正在创建配对…";
  peer = new RTCPeerConnection({ iceServers: [] });
  peer.onconnectionstatechange = () => {
    if (peer.connectionState === "failed") {
      stop("局域网直连失败，请检查两台设备是否能互通。");
    } else if (peer.connectionState === "closed") {
      stop("连接已结束。");
    }
  };
  peer.ondatachannel = event => bindChannel(event.channel);
  socket = new WebSocket(endpoint);
  socket.onopen = () => {
    heartbeatTimer = setInterval(() => {
      if (socket.readyState === WebSocket.OPEN) socket.send("ping");
    }, SIGNAL_HEARTBEAT);
  };
  socket.onclose = () => {
    clearInterval(heartbeatTimer);
    if (channel?.readyState !== "open") stop("配对会话已关闭，请在电脑上重新生成二维码。");
  };
  socket.onerror = () => {
    if (channel?.readyState !== "open") stop("无法连接配对服务，请检查网络。");
  };
  if (!guest) bindChannel(peer.createDataChannel("files"));
  socket.onmessage = async ({ data }) => {
    if (finished || data === "pong") return;
    try {
      const signal = JSON.parse(data);
      if (signal.type === "ready" && !guest) {
        const invite = new URL(location.href);
        invite.hash = "join=" + id;
        const qr = window.qrcode(0, "M");
        qr.addData(invite.href);
        qr.make();
        ui.qr.innerHTML = qr.createSvgTag(4, 4);
        ui.invite.href = invite.href;
        ui.pairing.hidden = false;
        ui.status.textContent = "用另一台设备扫码加入，二维码有效期为 10 分钟。";
      } else if (signal.type === "peer" && !guest) {
        waitingForDirect();
        await sendDescription(await peer.createOffer());
      } else if (signal.type === "offer" && guest) {
        waitingForDirect();
        await peer.setRemoteDescription(filterCandidates(signal));
        await sendDescription(await peer.createAnswer());
      } else if (signal.type === "answer" && !guest) {
        await peer.setRemoteDescription(filterCandidates(signal));
      }
    } catch (error) {
      console.error(error);
      stop("建立直连失败，请重新配对。");
    }
  };
  connectionTimer = setTimeout(() => stop("二维码已过期，请重新配对。"), PAIRING_TIMEOUT);
}

function waitingForDirect() {
  ui.pairing.hidden = true;
  ui.status.textContent = "已扫码，正在建立局域网直连…";
  clearTimeout(connectionTimer);
  connectionTimer = setTimeout(() => {
    stop("局域网直连超时，请确认两台设备可以互通。");
  }, DIRECT_TIMEOUT);
}

// Use host candidates on private/link-local addresses or browser-generated mDNS names.
function filterCandidates({ type, sdp }) {
  const lines = sdp.split(/\r?\n/).filter(line => {
    if (!line.startsWith("a=candidate:")) return true;
    const fields = line.split(/ +/);
    const address = fields[4] || "";
    const localAddress = /^(10\.|192\.168\.|172\.(1[6-9]|2\d|3[01])\.|169\.254\.)/.test(address) ||
      /^(f[cd][\da-f]{2}|fe[89ab][\da-f]):/i.test(address) ||
      /^[\da-f-]+\.local$/i.test(address);
    return localAddress && fields[7] === "host";
  });
  return { type, sdp: lines.join("\r\n") };
}

async function sendDescription(description) {
  await peer.setLocalDescription(description);
  if (peer.iceGatheringState !== "complete") {
    await new Promise(resolve => {
      const check = () => {
        if (peer.iceGatheringState !== "complete") return;
        clearTimeout(timeout);
        peer.removeEventListener("icegatheringstatechange", check);
        resolve();
      };
      const timeout = setTimeout(() => {
        peer.removeEventListener("icegatheringstatechange", check);
        resolve();
      }, 4_000);
      peer.addEventListener("icegatheringstatechange", check);
      check();
    });
  }
  if (!finished) socket.send(JSON.stringify(filterCandidates(peer.localDescription)));
}

function bindChannel(dataChannel) {
  channel = dataChannel;
  channel.binaryType = "arraybuffer";
  channel.bufferedAmountLowThreshold = BUFFER_LIMIT / 2;
  channel.onopen = () => {
    if (finished) return;
    clearTimeout(connectionTimer);
    ui.status.textContent = "已通过局域网连接。";
    ui.transfer.hidden = false;
    ui.restart.hidden = false;
    // Both peers close signaling after their own data channel is open.
    closeSignaling();
  };
  channel.onclose = () => stop("文件连接已断开，请重新配对。");
  channel.onerror = () => stop("文件连接发生错误，请重新配对。");
  channel.onmessage = ({ data }) => {
    if (finished) return;
    try {
      if (typeof data === "string") receiveControl(JSON.parse(data));
      else receiveChunk(data);
    } catch (error) {
      console.error(error);
      stop("传输数据异常，请重新配对。");
    }
  };
}

function send(message) {
  channel.send(JSON.stringify(message));
}

function formatSize(size) {
  if (size >= 1024 * 1024) return (size / (1024 * 1024)).toFixed(1) + " MiB";
  if (size >= 1024) return (size / 1024).toFixed(1) + " KiB";
  return size + " B";
}

function row(list, name, size) {
  const item = document.createElement("li");
  const label = document.createElement("span");
  label.textContent = name + " · " + formatSize(size);
  item.append(label);
  list.append(item);
  return { item, label };
}

function addFiles(files) {
  if (finished || channel?.readyState !== "open") return;
  let skipped = 0;
  for (const file of files) {
    if (file.size > FILE_LIMIT || localFiles.size >= MAX_FILES) {
      skipped++;
      continue;
    }
    const id = crypto.randomUUID();
    localFiles.set(id, file);
    row(ui.outgoing, file.name, file.size);
    send({ type: "file", id, name: file.name, size: file.size });
  }
  ui.feedback.hidden = !skipped;
  ui.feedback.textContent = "跳过 " + skipped + " 个文件。每个文件最多 256 MiB，每次配对最多共享 100 个文件。";
}

ui.files.onchange = () => {
  addFiles(ui.files.files);
  ui.files.value = "";
};
ui.drop.ondragover = event => {
  event.preventDefault();
  if (!finished) ui.drop.classList.add("active");
};
ui.drop.ondragleave = () => ui.drop.classList.remove("active");
ui.drop.ondrop = event => {
  event.preventDefault();
  ui.drop.classList.remove("active");
  addFiles(event.dataTransfer.files);
};
window.addEventListener("dragover", event => event.preventDefault());
window.addEventListener("drop", event => event.preventDefault());

function updateDownloads() {
  for (const { button } of remoteFiles.values()) button.disabled = finished || !!receiving || !!pendingSave;
}

function receiveControl(message) {
  const { type, id } = message;
  if (typeof id !== "string" || !/^[a-f0-9-]{36}$/.test(id)) throw new Error("Invalid file ID");
  if (type === "file") {
    const { name, size } = message;
    if (remoteFiles.has(id) || remoteFiles.size >= MAX_FILES ||
        typeof name !== "string" || !name || name.length > 1024 ||
        !Number.isSafeInteger(size) || size < 0 || size > FILE_LIMIT) {
      throw new Error("Invalid file offer");
    }
    const { item } = row(ui.incoming, name, size);
    const button = document.createElement("button");
    button.type = "button";
    button.textContent = "下载";
    item.append(button);
    const file = { id, name, size, button };
    button.onclick = () => {
      receiving = { ...file, bytes: 0, chunks: [] };
      button.textContent = "接收中…";
      updateDownloads();
      touchTransfer();
      send({ type: "request", id });
    };
    remoteFiles.set(id, file);
    ui.empty.hidden = true;
    updateDownloads();
  } else if (type === "request" && !sending && localFiles.has(id)) {
    sendFile(id).catch(error => {
      console.error(error);
      stop("读取或发送文件失败，请重新配对。");
    });
  } else if (type === "end" && receiving?.id === id && receiving.bytes === receiving.size) {
    completeDownload();
  } else {
    throw new Error("Unexpected transfer message");
  }
}

function touchTransfer() {
  clearTimeout(transferTimer);
  transferTimer = setTimeout(() => stop("接收超时，请重新配对。"), TRANSFER_TIMEOUT);
}

function receiveChunk(data) {
  if (!receiving || !(data instanceof ArrayBuffer) || data.byteLength === 0 ||
      data.byteLength > CHUNK_SIZE || receiving.bytes + data.byteLength > receiving.size) {
    throw new Error("Invalid file chunk");
  }
  receiving.chunks.push(data);
  receiving.bytes += data.byteLength;
  const percent = Math.floor(100 * receiving.bytes / receiving.size);
  const progress = percent + "%";
  if (receiving.button.textContent !== progress) receiving.button.textContent = progress;
  touchTransfer();
}

function completeDownload() {
  clearTimeout(transferTimer);
  const { chunks, name, button } = receiving;
  receiving = undefined;
  const url = URL.createObjectURL(new Blob(chunks, { type: "application/octet-stream" }));
  const link = document.createElement("a");
  link.href = url;
  link.download = name.replace(/[/\\]/g, "_");
  link.textContent = "保存文件";
  pendingSave = link;
  button.replaceWith(link);
  link.onclick = () => {
    // Keep the object URL alive while the browser starts the download.
    setTimeout(() => {
      URL.revokeObjectURL(url);
      link.replaceWith(button);
      button.textContent = "再次下载";
      pendingSave = undefined;
      updateDownloads();
    }, 3_000);
    link.onclick = null;
  };
}

function waitForBuffer() {
  if (channel.bufferedAmount <= BUFFER_LIMIT) return Promise.resolve();
  return new Promise((resolve, reject) => {
    const signal = new AbortController();
    const finish = (error) => {
      clearTimeout(timer);
      signal.abort();
      if (error) reject(error);
      else resolve();
    };
    const aborted = () => finish(new Error("Transfer interrupted"));
    const timer = setTimeout(aborted, TRANSFER_TIMEOUT);
    const options = { once: true, signal: signal.signal };
    channel.addEventListener("bufferedamountlow", () => finish(), options);
    channel.addEventListener("close", aborted, options);
  });
}

async function sendFile(id) {
  sending = id;
  const file = localFiles.get(id);
  try {
    for (let offset = 0; offset < file.size; offset += CHUNK_SIZE) {
      await waitForBuffer();
      channel.send(await file.slice(offset, offset + CHUNK_SIZE).arrayBuffer());
    }
    send({ type: "end", id });
  } finally {
    sending = undefined;
  }
}

try {
  startPairing();
} catch (error) {
  stop(window.TETHERPIN_SIGNALING || new URLSearchParams(location.search).has("signal")
    ? error.message : "网页配对服务尚未配置。可使用下方的 TetherPin 局域网入口。");
}

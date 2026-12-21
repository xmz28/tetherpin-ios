"use strict";

const byId = id => document.getElementById(id);
const [pairPane, pairForm, pairFeedback, room, timeline, messages, older, message, composer,
  connection, sendStatus, progress, empty, fileList, folderName, filesFeedback] = [
  "pair-pane", "pair-form", "pair-feedback", "room-pane", "timeline", "messages", "older",
  "message", "composer", "connection", "send-status", "progress", "empty", "file-list",
  "folder-name", "files-feedback",
].map(byId);
let navigation = 0;
const clock = new Intl.DateTimeFormat(undefined, { month: "numeric", day: "numeric", hour: "2-digit", minute: "2-digit" });
const rasterImage = /\.(?:jpe?g|png|gif|webp|avif)$/i;
let device, first, last, refreshing = false, loaded = false, uploading = false, reconnectTimer;
let folder = null;
let panel = "inbox";

async function api(path, options) {
  const response = await fetch("/room/" + path, { ...options, cache: "no-store" });
  const data = response.headers.get("content-type")?.includes("application/json") ? await response.json() : null;
  if (!response.ok) throw Object.assign(new Error(data?.error || "操作失败，请稍后再试"), { status: response.status });
  return data;
}

function post(path, value) {
  return api(path, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(value) });
}

function showEntry(drop = false) {
  clearTimeout(reconnectTimer);
  room.hidden = true;
  byId("navigation").hidden = true;
  pairPane.hidden = false;
  byId("pair-card").hidden = drop;
  byId("drop-card").hidden = !drop;
  pairForm.hidden = true;
  pairFeedback.textContent = "";
  byId("pair-hint").textContent = "正在连接主机…";
}

async function showPair(error, attempt = ++navigation) {
  showEntry();
  pairFeedback.textContent = error || "";
  try {
    const access = await api("access");
    if (navigation !== attempt) return;
    pairForm.hidden = !access.password;
    byId("pair-hint").textContent = access.password
      ? "输入电脑端设置的密码，或扫描邀请二维码。"
      : "扫描电脑端的邀请二维码。也可以在主机上设置访问密码。";
  } catch {
    if (navigation === attempt) byId("pair-hint").textContent = "连接主机失败，请刷新重试。";
  }
}

function connect(value) {
  if (device?.id !== value.id) {
    messages.replaceChildren();
    first = last = undefined;
    loaded = false;
    empty.hidden = false;
    older.hidden = true;
  }
  device = value;
  if (location.hash) history.replaceState(null, "", location.pathname);
  pairPane.hidden = true;
  room.hidden = false;
  byId("navigation").hidden = false;
  byId("device-name").textContent = device.name;
  byId("device-avatar").textContent = Array.from(device.name)[0];
  refresh();
}

function updateConnection(isOnline) {
  connection.textContent = isOnline ? "已连接" : "正在重连";
  connection.classList.toggle("offline", !isOnline);
}

function linkText(parent, text) {
  const candidate = text.trim();
  if (/^https?:\/\/\S+$/i.test(candidate)) {
    const link = document.createElement("a");
    link.href = candidate;
    link.target = "_blank";
    link.rel = "noopener noreferrer";
    link.textContent = candidate;
    parent.append(link);
  } else {
    parent.textContent = text;
  }
}

function readableSize(bytes) {
  if (bytes < 1024) return bytes + " B";
  const power = Math.min(3, Math.floor(Math.log(bytes) / Math.log(1024)));
  return (bytes / 1024 ** power).toFixed(power > 1 ? 1 : 0) + " " + ["B", "KiB", "MiB", "GiB"][power];
}

function messageRow(entry) {
  const row = document.createElement("li");
  row.className = entry.device_id === device.id ? "message mine" : "message";
  const meta = document.createElement("div");
  meta.className = "message-meta";
  meta.textContent = (entry.device_id === device.id ? "我" : entry.sender) + " · " + clock.format(entry.created * 1000);
  const bubble = document.createElement("div");
  bubble.className = "bubble";
  if (entry.filename) {
    if (rasterImage.test(entry.filename)) {
      const image = document.createElement("img");
      image.src = "/room/preview/" + entry.id;
      image.alt = entry.filename;
      image.loading = "lazy";
      image.addEventListener("error", () => image.remove(), { once: true });
      bubble.append(image);
    }
    const link = document.createElement("a");
    link.href = "/room/file/" + entry.id;
    link.download = entry.filename;
    link.textContent = "下载 " + entry.filename;
    const size = document.createElement("p");
    size.className = "file-size";
    size.textContent = readableSize(entry.size);
    bubble.append(link, size);
  } else {
    const text = document.createElement("p");
    text.className = "message-text";
    linkText(text, entry.text);
    const copy = document.createElement("button");
    copy.type = "button";
    copy.className = "copy-message";
    copy.textContent = "复制";
    copy.addEventListener("click", () => {
      const selection = window.getSelection();
      const range = document.createRange();
      range.selectNodeContents(text);
      selection.removeAllRanges();
      selection.addRange(range);
      if (document.execCommand("copy")) {
        selection.removeAllRanges();
        copy.textContent = "已复制";
        setTimeout(() => { copy.textContent = "复制"; }, 1600);
      }
    });
    bubble.append(text, copy);
  }
  row.append(meta, bubble);
  return row;
}

async function refresh() {
  if (refreshing || room.hidden) return;
  refreshing = true;
  clearTimeout(reconnectTimer);
  try {
    const entries = await api(last ? "messages?after=" + last : "messages");
    if (entries.length) {
      const nearBottom = timeline.scrollHeight - timeline.scrollTop - timeline.clientHeight < 100;
      empty.hidden = true;
      messages.append(...entries.map(messageRow));
      first ||= entries[0].id;
      last = entries.at(-1).id;
      if (!loaded) older.hidden = entries.length < 60;
      if (nearBottom || !loaded || entries.some(entry => entry.device_id === device.id)) {
        timeline.scrollTop = timeline.scrollHeight;
      }
    }
    loaded = true;
    updateConnection(true);
  } catch (error) {
    if (error.status === 401) {
      if (!room.hidden) showPair("设备需要重新加入，请扫码或输入密码。");
    } else {
      updateConnection(false);
    }
  } finally {
    refreshing = false;
    if (!room.hidden) reconnectTimer = setTimeout(refresh, 1800);
  }
}

older.addEventListener("click", async () => {
  older.disabled = true;
  try {
    const entries = await api("messages?before=" + first);
    const previousHeight = timeline.scrollHeight;
    messages.prepend(...entries.map(messageRow));
    if (entries.length) first = entries[0].id;
    older.hidden = entries.length < 60;
    timeline.scrollTop += timeline.scrollHeight - previousHeight;
  } catch {
    status("暂时无法读取更早的消息。");
  } finally {
    older.disabled = false;
  }
});

function status(text) {
  sendStatus.textContent = text;
  sendStatus.hidden = !text;
}

byId("message-form").addEventListener("submit", async event => {
  event.preventDefault();
  const button = byId("send-button");
  const text = message.value.trim();
  if (!text || button.disabled) return;
  button.disabled = true;
  status("");
  try {
    await post("messages", { text });
    if (message.value.trim() === text) message.value = "";
    await refresh();
  } catch (error) {
    status(error.message);
  } finally {
    button.disabled = false;
  }
});

message.addEventListener("keydown", event => {
  if (event.key === "Enter" && (event.ctrlKey || event.metaKey) && !event.isComposing) {
    event.preventDefault();
    byId("message-form").requestSubmit();
  }
});

function upload(file, track, guest) {
  return new Promise((resolve, reject) => {
    const request = new XMLHttpRequest();
    request.open("POST", (guest ? "/room/drop/" : "/room/upload/") + encodeURIComponent(file.name));
    request.setRequestHeader("Content-Type", "application/octet-stream");
    request.upload.onprogress = event => {
      if (event.lengthComputable) track.value = event.loaded / event.total;
    };
    request.onload = () => {
      if (request.status === 201) return resolve();
      let reason;
      try { reason = JSON.parse(request.responseText).error; } catch {}
      reject(new Error(reason || "上传失败，请重试"));
    };
    request.onerror = () => reject(new Error("连接已中断，请重试"));
    request.send(file);
  });
}

async function uploadFiles(files, guest = false) {
  if (!files.length || uploading) return;
  const track = guest ? byId("drop-progress") : progress;
  const feedback = guest ? byId("drop-status") : sendStatus;
  const report = text => {
    feedback.textContent = text;
    feedback.hidden = !text;
  };
  uploading = true;
  track.hidden = false;
  byId("send-drop").disabled = true;
  const failures = [];
  for (const [index, file] of Array.from(files).entries()) {
    track.value = 0;
    report("正在发送 " + (index + 1) + "/" + files.length + " · " + file.name);
    try {
      if (file.size > 2 * 1024 ** 3) throw new Error("单个文件最多 2 GiB");
      await upload(file, track, guest);
      if (!guest) await refresh();
    } catch (error) {
      failures.push(file.name + "：" + error.message);
    }
  }
  uploading = false;
  track.hidden = true;
  byId("send-drop").disabled = false;
  report(failures.length ? failures.join("；") : "已发送 " + files.length + " 个文件");
}

for (const [button, input] of [["attach-button", "attachments"], ["photo-button", "photos"], ["camera-button", "camera"]]) {
  const field = byId(input);
  byId(button).addEventListener("click", () => {
    if (uploading) return status("请等待本批文件发送完成。");
    field.click();
  });
  field.addEventListener("change", () => {
    uploadFiles(Array.from(field.files));
    field.value = "";
  });
}
message.addEventListener("paste", event => {
  if (!event.clipboardData.files.length) return;
  event.preventDefault();
  uploadFiles(event.clipboardData.files);
});
let dragDepth = 0;
timeline.addEventListener("dragenter", event => {
  if (!event.dataTransfer.types.includes("Files")) return;
  event.preventDefault();
  dragDepth++;
  timeline.classList.add("dragging");
});
timeline.addEventListener("dragover", event => {
  if (event.dataTransfer.types.includes("Files")) event.preventDefault();
});
timeline.addEventListener("dragleave", () => {
  dragDepth = Math.max(0, dragDepth - 1);
  if (!dragDepth) timeline.classList.remove("dragging");
});
timeline.addEventListener("drop", event => {
  event.preventDefault();
  dragDepth = 0;
  timeline.classList.remove("dragging");
  uploadFiles(event.dataTransfer.files);
});

function sharedURL(action, entry) {
  return "shared/" + action + (entry ? "/" + entry.id + "?path=" + encodeURIComponent(entry.path) : "");
}

async function listFiles(selected = folder) {
  folder = selected;
  filesFeedback.textContent = "正在读取…";
  try {
    const entries = await api(sharedURL("files", selected));
    if (folder !== selected) return;
    fileList.replaceChildren();
    byId("back").hidden = !selected;
    folderName.textContent = selected ? selected.name : "电脑共享";
    filesFeedback.textContent = entries.length ? "" : "这里还没有文件。可在电脑端添加共享。";
    for (const entry of entries) {
      const row = document.createElement("li");
      const item = document.createElement(entry.kind === "folder" ? "button" : "a");
      item.textContent = entry.name + (entry.kind === "folder" ? " ›" : "");
      if (entry.kind === "folder") {
        item.type = "button";
        item.addEventListener("click", () => listFiles({ ...entry, parent: selected }));
      } else {
        item.href = "/room/" + sharedURL("download", entry);
        item.download = entry.name;
      }
      row.append(item);
      fileList.append(row);
    }
  } catch {
    if (folder === selected) {
      byId("back").hidden = !selected;
      fileList.replaceChildren();
      filesFeedback.textContent = "无法读取电脑共享，请返回或刷新。";
    }
  }
}

function showPanel(next) {
  if (next === panel) return;
  panel = next;
  const inbox = next === "inbox";
  timeline.hidden = composer.hidden = !inbox;
  byId("shared").hidden = inbox;
  byId("inbox-tab").toggleAttribute("aria-current", inbox);
  byId("files-tab").toggleAttribute("aria-current", !inbox);
  document.querySelector("[aria-current]").setAttribute("aria-current", "page");
  byId("room-title").textContent = inbox ? "局域网收件箱" : "电脑共享";
  byId("room-description").textContent = inbox ? "已配对的设备都能查看这里的内容" : "在电脑端添加的共享文件和文件夹";
  if (inbox) timeline.scrollTop = timeline.scrollHeight;
  else listFiles();
}
byId("inbox-tab").addEventListener("click", () => showPanel("inbox"));
byId("files-tab").addEventListener("click", () => showPanel("files"));
byId("back").addEventListener("click", () => listFiles(folder?.parent || null));
byId("refresh-files").addEventListener("click", () => listFiles());

pairForm.addEventListener("submit", async event => {
  event.preventDefault();
  const button = pairForm.querySelector("button");
  button.disabled = true;
  try {
    const value = await post("join", {
      name: byId("pair-name").value, password: byId("pair-password").value,
    });
    byId("pair-password").value = "";
    connect(value);
  } catch (error) {
    pairFeedback.textContent = error.message;
  } finally {
    button.disabled = false;
  }
});

const dropFile = byId("drop-file");
byId("send-drop").addEventListener("click", () => dropFile.click());
dropFile.addEventListener("change", () => {
  uploadFiles(Array.from(dropFile.files), true);
  dropFile.value = "";
});

async function openEntry() {
  const attempt = ++navigation;
  const invite = location.hash.slice(1);
  if (invite === "upload") {
    showEntry(true);
    return;
  }
  showEntry();
  try {
    let value;
    try {
      value = await api("device");
    } catch (error) {
      if (error.status !== 401 || !invite || attempt !== navigation) throw error;
      byId("pair-hint").textContent = "正在自动配对…";
      value = await post("join", { name: byId("pair-name").value, invite });
    }
    if (attempt === navigation) connect(value);
  } catch (error) {
    if (attempt === navigation) showPair(error.status === 401 ? "" : error.message, attempt);
  }
}

const platform = navigator.userAgent.match(/iPhone|iPad|Android|Windows|Macintosh/);
byId("pair-name").value = platform ? platform[0].replace("Macintosh", "Mac") : "我的设备";
window.addEventListener("hashchange", openEntry);
openEntry();


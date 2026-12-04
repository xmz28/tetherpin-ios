const ROOM_LIFETIME = 10 * 60 * 1000;
const MAX_SIGNAL_LENGTH = 48 * 1024;

export default {
  fetch(request, env) {
    const url = new URL(request.url);
    const match = /^\/pair\/([a-f0-9]{32})\/(host|guest)$/.exec(url.pathname);
    if (!match) return new Response("Not found", { status: 404 });
    if (request.headers.get("Origin") !== env.PAGE_ORIGIN) {
      return new Response("Forbidden", { status: 403 });
    }
    if (request.headers.get("Upgrade")?.toLowerCase() !== "websocket") {
      return new Response("WebSocket required", { status: 426 });
    }
    return env.ROOMS.get(env.ROOMS.idFromName(match[1])).fetch(request);
  },
};

export class PairingRoom {
  constructor(context) {
    this.context = context;
    context.setWebSocketAutoResponse(new WebSocketRequestResponsePair("ping", "pong"));
  }

  async fetch(request) {
    const role = new URL(request.url).pathname.split("/").at(-1);
    return this.context.blockConcurrencyWhile(async () => {
      const sockets = this.context.getWebSockets().filter(socket => socket.readyState === 1);
      const host = sockets.find(socket => socket.deserializeAttachment() === "host");
      const { 0: client, 1: server } = new WebSocketPair();
      this.context.acceptWebSocket(server);
      server.serializeAttachment(role);
      if (sockets.some(socket => socket.deserializeAttachment() === role) ||
          (role === "guest" && !host)) {
        server.close(1008, "Pairing unavailable");
      } else if (role === "host") {
        await this.context.storage.setAlarm(Date.now() + ROOM_LIFETIME);
        server.send(JSON.stringify({ type: "ready" }));
      } else {
        host.send(JSON.stringify({ type: "peer" }));
      }
      return new Response(null, { status: 101, webSocket: client });
    });
  }

  webSocketMessage(socket, raw) {
    if (typeof raw !== "string" || raw.length > MAX_SIGNAL_LENGTH) {
      socket.close(1008, "Invalid signal");
      return;
    }
    const role = socket.deserializeAttachment();
    let signal;
    try {
      signal = JSON.parse(raw);
    } catch {
      socket.close(1008, "Invalid signal");
      return;
    }
    const expected = role === "host" ? "offer" : "answer";
    if (signal?.type !== expected || typeof signal.sdp !== "string") {
      socket.close(1008, "Invalid signal");
      return;
    }
    const other = this.context.getWebSockets().find(peer =>
      peer.readyState === 1 && peer.deserializeAttachment() !== role);
    other?.send(JSON.stringify({ type: expected, sdp: signal.sdp }));
  }

  webSocketClose(socket, code, reason) {
    socket.close(code, reason);
  }

  webSocketError(socket) {
    socket.close(1011, "Signaling error");
  }

  alarm() {
    for (const socket of this.context.getWebSockets()) {
      socket.close(1001, "Pairing expired");
    }
  }
}

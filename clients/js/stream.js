// GLOSSY result stream (Phase 1): a WebSocket per session that reconnects.
// Messages: {type: "hello"} on connect, {type: "utterance", utterance} on status
// changes, {type: "transcript", utterance, transcript} when a transcript is ready.

export class ResultStream {
  constructor({ baseUrl, sessionId, token, WebSocket: WS = globalThis.WebSocket, retryMs = 1000 }) {
    const u = new URL(baseUrl);
    u.protocol = u.protocol === "https:" ? "wss:" : "ws:";
    u.pathname = `${u.pathname.replace(/\/$/, "")}/sessions/${encodeURIComponent(sessionId)}/stream`;
    u.search = `token=${encodeURIComponent(token)}`;
    this.url = u.toString();
    this.WS = WS;
    this.retryMs = retryMs;
    this.ws = null;
    this.closed = false;
    this.connected = false;
    this._listeners = new Set();
  }

  on(fn) { this._listeners.add(fn); return () => this._listeners.delete(fn); }

  connect() {
    this.closed = false;
    const ws = new this.WS(this.url);
    this.ws = ws;
    ws.onopen = () => { this.connected = true; this._emit({ type: "open" }); };
    ws.onmessage = (e) => { try { this._emit(JSON.parse(e.data)); } catch (_) {} };
    ws.onclose = () => {
      this.connected = false;
      this._emit({ type: "close" });
      if (!this.closed) setTimeout(() => this.connect(), this.retryMs);
    };
    ws.onerror = () => {};
    return this;
  }

  close() { this.closed = true; this.ws?.close(); }

  _emit(m) { for (const fn of this._listeners) fn(m); }
}

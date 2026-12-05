// GLOSSY upload queue (Phase 1).
//
// Every clip is saved locally first, then uploaded with PUT
// /sessions/{session}/utterances/{id}, and retried with backoff until the server
// answers 200 or 201. Because the id is chosen on the client and the server
// treats a repeated id as the same utterance, retries never create duplicates.
//
// Storage is pluggable: IndexedDBStorage survives reloads and going offline;
// MemoryStorage is for tests. fetch is injectable (use flakyFetch from mock.js
// to simulate a bad network); setOnline(false) pauses uploads on purpose.

export class MemoryStorage {
  constructor() { this.items = new Map(); }
  async put(item) { this.items.set(item.id, item); }
  async delete(id) { this.items.delete(id); }
  async all() { return [...this.items.values()].sort((a, b) => a.pressStart - b.pressStart); }
}

export class IndexedDBStorage {
  constructor(name = "glossy-uploads") { this.name = name; this._db = null; }
  _open() {
    if (this._db) return this._db;
    this._db = new Promise((resolve, reject) => {
      const req = indexedDB.open(this.name, 1);
      req.onupgradeneeded = () => req.result.createObjectStore("clips", { keyPath: "id" });
      req.onsuccess = () => resolve(req.result);
      req.onerror = () => reject(req.error);
    });
    return this._db;
  }
  async _tx(mode, fn) {
    const db = await this._open();
    return new Promise((resolve, reject) => {
      const tx = db.transaction("clips", mode);
      const out = fn(tx.objectStore("clips"));
      tx.oncomplete = () => resolve(out && "result" in out ? out.result : undefined);
      tx.onerror = () => reject(tx.error);
    });
  }
  put(item) { return this._tx("readwrite", (s) => s.put(item)); }
  delete(id) { return this._tx("readwrite", (s) => s.delete(id)); }
  async all() {
    const items = await this._tx("readonly", (s) => s.getAll());
    return (items || []).sort((a, b) => a.pressStart - b.pressStart);
  }
}

export class Uploader {
  constructor({
    baseUrl,
    sessionId,
    token,
    clientId = "browser",
    clock = null, // a ClockSync; its estimate is attached to each upload
    storage = new MemoryStorage(),
    fetch: fetchImpl = (...a) => globalThis.fetch(...a),
    minBackoffMs = 500,
    maxBackoffMs = 15000,
  }) {
    this.baseUrl = baseUrl.replace(/\/$/, "");
    this.sessionId = sessionId;
    this.token = token;
    this.clientId = clientId;
    this.clock = clock;
    this.storage = storage;
    this.fetch = fetchImpl;
    this.minBackoffMs = minBackoffMs;
    this.maxBackoffMs = maxBackoffMs;
    this.online = true;
    this._running = false;
    this._wake = null;
    this._listeners = new Set();
    this.status = new Map(); // id -> {state, attempts, error, response}
  }

  onStatus(fn) { this._listeners.add(fn); return () => this._listeners.delete(fn); }
  _emit(id, s) {
    this.status.set(id, s);
    for (const fn of this._listeners) fn(id, s);
  }

  // Queue a clip from PushToTalk. Clock data is captured now, at release time.
  // extra: {events, trace} from an EventLogger window, attached to the upload.
  async add(clip, extra = {}) {
    const est = this.clock?.estimate;
    const item = {
      id: clip.id,
      sessionId: this.sessionId,
      blob: clip.blob,
      mime: clip.mime,
      pressStart: clip.pressStart,
      pressEnd: clip.pressEnd,
      audioStart: clip.audioStart,
      clockOffset: est ? est.offset : null,
      clockRtt: est ? est.rtt : null,
      context: clip.context || {},
      events: extra.events || null,
      trace: extra.trace || null,
      attempts: 0,
      queuedAt: Date.now(),
    };
    await this.storage.put(item);
    this._emit(item.id, { state: "pending", attempts: 0 });
    this.kick();
    return item.id;
  }

  setOnline(on) {
    this.online = on;
    if (on) this.kick();
  }

  async pending() { return (await this.storage.all()).filter((i) => i.sessionId === this.sessionId); }

  kick() { if (this._wake) this._wake(); else this.run(); }

  async run() {
    if (this._running) return;
    this._running = true;
    try {
      for (;;) {
        const items = this.online ? await this.pending() : [];
        if (!items.length) break;
        let failed = false;
        for (const item of items) {
          if (!this.online) break;
          const ok = await this._send(item);
          if (!ok) { failed = true; break; } // keep order: retry the oldest first
        }
        if (failed) {
          const n = Math.max(...items.map((i) => i.attempts));
          const wait = Math.min(this.maxBackoffMs, this.minBackoffMs * 2 ** Math.min(n, 8));
          await new Promise((r) => { this._wake = r; setTimeout(r, wait); });
          this._wake = null;
        }
      }
    } finally {
      this._running = false;
    }
  }

  async _send(item) {
    item.attempts += 1;
    this._emit(item.id, { state: "uploading", attempts: item.attempts });
    const meta = {
      client_id: this.clientId,
      mime: item.mime,
      press_start_local_ms: item.pressStart,
      press_end_local_ms: item.pressEnd,
      audio_start_local_ms: item.audioStart,
      clock_offset_ms: item.clockOffset,
      clock_rtt_ms: item.clockRtt,
      context: item.context,
    };
    if (item.events) meta.events = item.events;
    if (item.trace) meta.trace = item.trace;
    const form = new FormData();
    form.append("audio", item.blob, `${item.id}${extFor(item.mime)}`);
    form.append("meta", JSON.stringify(meta));
    const url = `${this.baseUrl}/sessions/${encodeURIComponent(item.sessionId)}/utterances/${encodeURIComponent(item.id)}`;
    try {
      const res = await this.fetch(url, {
        method: "PUT",
        body: form,
        headers: { Authorization: `Bearer ${this.token}` },
      });
      if (res.status === 200 || res.status === 201) {
        const body = await res.json();
        await this.storage.delete(item.id);
        this._emit(item.id, { state: "sent", attempts: item.attempts, response: body, duplicate: res.status === 200 });
        return true;
      }
      if (res.status >= 400 && res.status < 500 && res.status !== 408 && res.status !== 429) {
        // The server will never accept this one; keep it out of the queue but report it.
        await this.storage.delete(item.id);
        this._emit(item.id, { state: "rejected", attempts: item.attempts, error: `${res.status} ${await res.text()}` });
        return true;
      }
      throw new Error(`HTTP ${res.status}`);
    } catch (e) {
      await this.storage.put(item);
      this._emit(item.id, { state: "retrying", attempts: item.attempts, error: String(e.message || e) });
      return false;
    }
  }
}

function extFor(mime = "") {
  if (mime.includes("webm")) return ".webm";
  if (mime.includes("mp4")) return ".m4a";
  if (mime.includes("ogg")) return ".ogg";
  if (mime.includes("wav")) return ".wav";
  return ".bin";
}

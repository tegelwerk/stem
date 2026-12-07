// GLOSSY push-to-talk recorder (Phase 1).
//
// Hold a key (space by default) or a button to record; release to finish.
// Each press produces one clip: { id, blob, mime, pressStart, pressEnd, audioStart }
// with local timestamps (ms). Server times are added by the uploader from ClockSync.
//
// Injectable for tests and mocks:
//   getStream()  returns a MediaStream (default: the microphone; mockMicrophone() works too)
//   now()        local clock
//   MediaRecorder

import { localNow } from "./clock.js";

// Bumped on every change to the browser clients; pages show it so a stale
// cached script is easy to spot.
export const CLIENT_VERSION = "2026-12-04.5";

const PREFERRED = ["audio/webm;codecs=opus", "audio/webm", "audio/mp4", "audio/ogg;codecs=opus"];

export function pickMime(MR = globalThis.MediaRecorder) {
  if (!MR || typeof MR.isTypeSupported !== "function") return "";
  return PREFERRED.find((m) => MR.isTypeSupported(m)) || "";
}

export function newId() {
  return globalThis.crypto?.randomUUID?.() ||
    "u-" + Date.now().toString(36) + "-" + Math.random().toString(36).slice(2, 10);
}

export class PushToTalk {
  constructor({
    getStream = () => navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true } }),
    now = localNow,
    MediaRecorder: MR = globalThis.MediaRecorder,
    key = " ", // a printing key (space) is ignored while typing; a non-printing one ("Alt", "F8") works everywhere
    minMs = 150,
    keepStream = true,
    blurOnPress = true, // false keeps the focus (and selection) in an editor while talking
  } = {}) {
    this.blurOnPress = blurOnPress;
    this.getStream = getStream;
    this.now = now;
    this.MR = MR;
    this.key = key;
    this.minMs = minMs;
    this.keepStream = keepStream;
    this.stream = null;
    this.rec = null;
    this.current = null;
    this._listeners = { start: new Set(), clip: new Set(), error: new Set() };
    this._onKeyDown = this._onKeyDown.bind(this);
    this._onKeyUp = this._onKeyUp.bind(this);
  }

  on(event, fn) {
    this._listeners[event].add(fn);
    return () => this._listeners[event].delete(fn);
  }

  _emit(event, arg) {
    for (const fn of this._listeners[event]) fn(arg);
  }

  get recording() {
    return this.current !== null;
  }

  async start(context = {}) {
    if (this.current) return;
    const clip = { id: newId(), pressStart: this.now(), audioStart: null, context, chunks: [] };
    this.current = clip;
    try {
      if (!this.stream || !this.stream.active) this.stream = await this.getStream();
      if (this.current !== clip) return; // released while the microphone was opening
      const mime = pickMime(this.MR);
      const rec = new this.MR(this.stream, mime ? { mimeType: mime } : undefined);
      clip.mime = rec.mimeType || mime || "audio/webm";
      rec.ondataavailable = (e) => { if (e.data && e.data.size) clip.chunks.push(e.data); };
      rec.onstart = () => { clip.audioStart = this.now(); };
      clip.done = new Promise((resolve) => { rec.onstop = resolve; });
      this.rec = rec;
      rec.start();
      this._emit("start", clip);
    } catch (e) {
      this.current = null;
      this._emit("error", e);
    }
  }

  async stop() {
    const clip = this.current;
    if (!clip) return null;
    clip.pressEnd = this.now();
    this.current = null;
    const rec = this.rec;
    this.rec = null;
    if (!rec) return null; // never started
    if (rec.state !== "inactive") rec.stop();
    await clip.done;
    if (!this.keepStream && this.stream) {
      this.stream.getTracks().forEach((t) => t.stop());
      this.stream = null;
    }
    if (clip.pressEnd - clip.pressStart < this.minMs) return null; // accidental tap
    const blob = new Blob(clip.chunks, { type: clip.mime });
    const out = {
      id: clip.id,
      blob,
      mime: clip.mime,
      pressStart: clip.pressStart,
      pressEnd: clip.pressEnd,
      audioStart: clip.audioStart ?? clip.pressStart,
      context: clip.context,
    };
    this._emit("clip", out);
    return out;
  }

  // Space-bar push-to-talk, ignored while typing in a text field.
  bindKey(target = window, contextFn = () => ({})) {
    this._contextFn = contextFn;
    // Capture phase: runs before any element's own handling of the key.
    target.addEventListener("keydown", this._onKeyDown, true);
    target.addEventListener("keyup", this._onKeyUp, true);
    this._keyTarget = target;
    return () => {
      target.removeEventListener("keydown", this._onKeyDown, true);
      target.removeEventListener("keyup", this._onKeyUp, true);
    };
  }

  // Press-and-hold on a button (mouse or touch).
  bindButton(el, contextFn = () => ({})) {
    const down = (e) => { e.preventDefault(); el.setPointerCapture?.(e.pointerId); this.start(contextFn()); };
    const up = (e) => { e.preventDefault(); this.stop(); };
    el.addEventListener("pointerdown", down);
    el.addEventListener("pointerup", up);
    el.addEventListener("pointercancel", up);
    return () => {
      el.removeEventListener("pointerdown", down);
      el.removeEventListener("pointerup", up);
      el.removeEventListener("pointercancel", up);
    };
  }

  // Only text entry keeps the space bar; buttons, radios and checkboxes do not.
  _typing(e) {
    const t = e.target;
    if (!t) return false;
    if (t.isContentEditable || t.tagName === "TEXTAREA" || t.tagName === "SELECT") return true;
    if (t.tagName === "INPUT") return !["radio", "checkbox", "button", "submit", "range", "color"].includes(t.type);
    return false;
  }

  _ignored(e) {
    return e.key !== this.key || (this.key.length === 1 && this._typing(e));
  }

  _onKeyDown(e) {
    if (this._ignored(e)) return;
    // Block the browser's own action (scrolling, pressing a focused button) on
    // every key event, including the repeats sent while the key is held.
    e.preventDefault();
    if (e.repeat || this.current) return;
    if (this.blurOnPress && document.activeElement && document.activeElement !== document.body) document.activeElement.blur?.();
    this.start(this._contextFn ? this._contextFn() : {});
  }

  _onKeyUp(e) {
    if (this._ignored(e)) return;
    e.preventDefault();
    this.stop();
  }
}

// stem event logger (Phase 2).
//
// Records two things from a pointing device:
//   events  explicit actions (click, select, ...) with a payload, e.g. {item, x, y}
//   trace   the pointer position sampled at a fixed rate, with the item under it,
//           kept in a rolling buffer
//
// Sampling runs on a timer, not only on pointermove: a resting pointer fires no
// events, and resting is exactly what pointing looks like.
//
// The logger has its own clock (now) and its own ClockSync, so it can stand for
// a separate device (a tablet pointer next to a phone microphone). Events are
// sent to the server in batches with this device's clock offset, and the window
// around each utterance can be attached to that utterance.

import { localNow } from "./clock.js";
import { newId } from "./recorder.js";

export class EventLogger {
  constructor({
    clientId = "pointer",
    now = localNow,
    clock = null, // ClockSync for this device; its estimate converts to server time
    hitTest = () => null, // (x, y) -> item id or null
    describe = null, // optional (x, y) -> target record (see a11y.js describeAt), added to clicks
    locate = null, // optional (x, y) -> locus in data coordinates (view.js LinearView.locus), added to clicks and trace samples
    sampleHz = 30,
    bufferMs = 15000,
    baseUrl = null,
    sessionId = null,
    token = null,
    fetch: fetchImpl = (...a) => globalThis.fetch(...a),
    flushMs = 1000,
  } = {}) {
    Object.assign(this, { clientId, now, clock, hitTest, describe, locate, sampleHz, bufferMs, baseUrl, sessionId, token, flushMs });
    this.fetch = fetchImpl;
    this.events = [];   // all explicit events, local time
    this.trace = [];    // [t, x, y, item] or, with locate, [t, x, y, item, locus]
    this.pending = [];  // events not yet sent
    this.pos = null;    // last known pointer position {x, y}
    this._timers = [];
    this._listeners = new Set();
  }

  onEvent(fn) { this._listeners.add(fn); return () => this._listeners.delete(fn); }

  start() {
    this.stop();
    this._timers.push(setInterval(() => this.sampleNow(), 1000 / this.sampleHz));
    if (this.baseUrl) this._timers.push(setInterval(() => this.flush().catch(() => {}), this.flushMs));
    return this;
  }

  stop() { this._timers.forEach(clearInterval); this._timers = []; }

  // Pointer moved (or entered); position in the element's own coordinates.
  move(x, y) {
    this.pos = { x, y };
    this.sampleNow();
  }

  leave() { this.pos = null; }

  sampleNow() {
    if (!this.pos) return;
    const t = this.now();
    const last = this.trace[this.trace.length - 1];
    if (last && t - last[0] < 1000 / this.sampleHz / 2) return; // avoid doubled samples
    const sample = [t, this.pos.x, this.pos.y, this.hitTest(this.pos.x, this.pos.y)];
    if (this.locate) sample.push(this.locate(this.pos.x, this.pos.y) || null);
    this.trace.push(sample);
    const cut = t - this.bufferMs;
    while (this.trace.length && this.trace[0][0] < cut) this.trace.shift();
  }

  // An explicit action. Returns the event.
  log(type, payload = {}) {
    const ev = { event_id: newId(), type, t_local_ms: this.now(), payload, client_id: this.clientId };
    this.events.push(ev);
    this.pending.push(ev);
    for (const fn of this._listeners) fn(ev);
    return ev;
  }

  click(x, y) {
    this.move(x, y);
    const payload = { item: this.hitTest(x, y), x, y };
    if (this.describe) payload.target = this.describe(x, y);
    if (this.locate) {
      const locus = this.locate(x, y);
      if (locus) {
        payload.locus = locus;
        if (locus.view) payload.view = locus.view;
      }
    }
    return this.log("click", payload);
  }

  offset() { return this.clock?.estimate ? this.clock.estimate.offset : null; }

  // Events and trace between two local times, ready to attach to an utterance.
  window(t0, t1) {
    return {
      events: {
        client_id: this.clientId,
        clock_offset_ms: this.offset(),
        events: this.events.filter((e) => e.t_local_ms >= t0 && e.t_local_ms <= t1),
      },
      trace: {
        client_id: this.clientId,
        clock_offset_ms: this.offset(),
        samples: this.trace.filter((s) => s[0] >= t0 && s[0] <= t1),
      },
    };
  }

  // Send pending events to the session's event log (deduplicated by the server).
  async flush() {
    if (!this.baseUrl || !this.pending.length) return 0;
    const batch = this.pending.splice(0);
    try {
      const r = await this.fetch(`${this.baseUrl}/sessions/${encodeURIComponent(this.sessionId)}/events`, {
        method: "POST",
        headers: { "Content-Type": "application/json", Authorization: `Bearer ${this.token}` },
        body: JSON.stringify({ client_id: this.clientId, clock_offset_ms: this.offset(), events: batch }),
      });
      if (!r.ok) throw new Error(`events ${r.status}`);
      return batch.length;
    } catch (e) {
      this.pending.unshift(...batch); // keep for the next flush
      throw e;
    }
  }

  // Wire to a DOM element: coordinates relative to its top-left corner.
  bind(el) {
    const xy = (e) => {
      const r = el.getBoundingClientRect();
      return [e.clientX - r.left, e.clientY - r.top];
    };
    const onMove = (e) => this.move(...xy(e));
    const onDown = (e) => this.click(...xy(e));
    const onLeave = () => this.leave();
    el.addEventListener("pointermove", onMove);
    el.addEventListener("pointerdown", onDown);
    el.addEventListener("pointerleave", onLeave);
    return () => {
      el.removeEventListener("pointermove", onMove);
      el.removeEventListener("pointerdown", onDown);
      el.removeEventListener("pointerleave", onLeave);
    };
  }
}

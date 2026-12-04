// GLOSSY clock synchronisation (Phase 0).
//
// Estimates the offset between this browser's clock and the GLOSSY server clock
// with an NTP-style exchange: offset = ((t1 - t0) + (t2 - t3)) / 2,
// round trip = (t3 - t0) - (t2 - t1). Each round takes several samples and keeps
// the median offset of the fastest half, which rejects samples delayed by the
// network. Server time for a local timestamp t is t + offset.
//
// Every dependency is injectable so tests and toys can mock time:
//   now()   local clock in ms (default: performance.timeOrigin + performance.now())
//   fetch   fetch implementation (wrap it to add delay or failures)

export function localNow() {
  return performance.timeOrigin + performance.now();
}

// Pure estimator; samples are {t0, t1, t2, t3}.
export function estimateOffset(samples) {
  const rows = samples
    .map((s) => ({
      offset: ((s.t1 - s.t0) + (s.t2 - s.t3)) / 2,
      rtt: (s.t3 - s.t0) - (s.t2 - s.t1),
    }))
    .filter((r) => Number.isFinite(r.offset) && Number.isFinite(r.rtt))
    .sort((a, b) => a.rtt - b.rtt);
  if (rows.length === 0) return null;
  const keep = rows.slice(0, Math.max(1, Math.ceil(rows.length / 2)));
  const offsets = keep.map((r) => r.offset).sort((a, b) => a - b);
  const mid = Math.floor(offsets.length / 2);
  const median = offsets.length % 2 ? offsets[mid] : (offsets[mid - 1] + offsets[mid]) / 2;
  return {
    offset: median,
    rtt: keep[0].rtt,
    spread: offsets[offsets.length - 1] - offsets[0],
    n: rows.length,
  };
}

export class ClockSync {
  constructor({
    baseUrl,
    sessionId,
    token,
    samples = 8,
    intervalMs = 180000,
    now = localNow,
    fetch: fetchImpl = (...a) => globalThis.fetch(...a),
  }) {
    this.baseUrl = baseUrl.replace(/\/$/, "");
    this.sessionId = sessionId;
    this.token = token;
    this.samples = samples;
    this.intervalMs = intervalMs;
    this.now = now;
    this.fetch = fetchImpl;
    this.estimate = null; // {offset, rtt, spread, n, at}
    this.history = [];
    this._timer = null;
    this._listeners = new Set();
  }

  onUpdate(fn) {
    this._listeners.add(fn);
    return () => this._listeners.delete(fn);
  }

  async sample() {
    const t0 = this.now();
    const url = `${this.baseUrl}/sessions/${encodeURIComponent(this.sessionId)}/clock?t0=${t0}`;
    const res = await this.fetch(url, {
      headers: { Authorization: `Bearer ${this.token}` },
      cache: "no-store",
    });
    const t3 = this.now();
    if (!res.ok) throw new Error(`clock ${res.status}`);
    const body = await res.json();
    return { t0, t1: body.t1, t2: body.t2, t3 };
  }

  async measure() {
    const samples = [];
    for (let i = 0; i < this.samples; i++) {
      try {
        samples.push(await this.sample());
      } catch (e) {
        // a failed sample is skipped; the round still counts the rest
      }
    }
    const est = estimateOffset(samples);
    if (est) {
      this.estimate = { ...est, at: this.now() };
      this.history.push(this.estimate);
      for (const fn of this._listeners) fn(this.estimate, samples);
    }
    return this.estimate;
  }

  start() {
    this.stop();
    const tick = () => this.measure().catch(() => {});
    tick();
    this._timer = setInterval(tick, this.intervalMs);
    return this;
  }

  stop() {
    if (this._timer) clearInterval(this._timer);
    this._timer = null;
  }

  // Server time (UTC ms) for a local timestamp; null before the first estimate.
  toServer(localMs = this.now()) {
    return this.estimate ? localMs + this.estimate.offset : null;
  }
}

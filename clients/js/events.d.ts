// Types for events.js (stem contract v0). Wire format: schemas/v0/event.schema.json
// and trace.schema.json.
import type { ClockSync } from "./clock.js";
export interface StemEvent {
  event_id: string; type: string; t_local_ms: number; client_id?: string | null;
  payload: { item?: string | null; x?: number; y?: number; [key: string]: unknown };
}
import type { Locus } from "./view.js";
export type TraceSample =
  | [t_local_ms: number, x: number, y: number, item: string | null]
  | [t_local_ms: number, x: number, y: number, item: string | null, locus: Locus | null];
export interface EventWindow {
  events: { client_id: string; clock_offset_ms: number | null; events: StemEvent[] };
  trace: { client_id: string; clock_offset_ms: number | null; samples: TraceSample[] };
}
export type HitTest = (x: number, y: number) => string | null;
export class EventLogger {
  constructor(opts?: {
    clientId?: string; now?: () => number; clock?: ClockSync | null; hitTest?: HitTest;
    describe?: ((x: number, y: number) => unknown) | null; locate?: ((x: number, y: number) => Locus | null) | null;
    sampleHz?: number; bufferMs?: number;
    baseUrl?: string | null; sessionId?: string | null; token?: string | null; fetch?: typeof fetch; flushMs?: number;
  });
  clientId: string;
  now: () => number;
  hitTest: HitTest;
  locate: ((x: number, y: number) => Locus | null) | null;
  events: StemEvent[];
  trace: TraceSample[];
  onEvent(fn: (event: StemEvent) => void): () => void;
  start(): this;
  stop(): void;
  move(x: number, y: number): void;
  leave(): void;
  sampleNow(): void;
  log(type: string, payload?: Record<string, unknown>): StemEvent;
  click(x: number, y: number): StemEvent;
  offset(): number | null;
  window(t0: number, t1: number): EventWindow;
  flush(): Promise<number>;
  bind(el: Element): () => void;
}

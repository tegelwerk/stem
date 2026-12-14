// Types for clock.js (stem contract v0).
export interface ClockEstimate { offset: number; rtt: number; spread: number; n: number; at: number }
export interface ClockSample { t0: number; t1: number; t2: number; t3: number }
export function localNow(): number;
export function estimateOffset(samples: ClockSample[]): Omit<ClockEstimate, "at"> | null;
export class ClockSync {
  constructor(opts: {
    baseUrl: string; sessionId: string | null; token: string;
    samples?: number; intervalMs?: number; now?: () => number; fetch?: typeof fetch;
  });
  baseUrl: string; sessionId: string | null; token: string;
  estimate: ClockEstimate | null;
  history: ClockEstimate[];
  now: () => number;
  onUpdate(fn: (estimate: ClockEstimate, samples: ClockSample[]) => void): () => void;
  sample(): Promise<ClockSample>;
  measure(): Promise<ClockEstimate | null>;
  start(): this;
  stop(): void;
  toServer(localMs?: number): number;
}

// Types for mock.js (stem contract v0).
export interface ScriptWord { word: string; start_ms: number; end_ms: number }
export interface Script { text: string; words: ScriptWord[]; durationMs: number }
export function skewedNow(opts?: { offsetMs?: number; driftPpm?: number; jitterMs?: number; base?: () => number }): () => number;
export function flakyFetch(opts?: { upMs?: number; downMs?: number; jitterMs?: number; failRate?: number; base?: typeof fetch }): typeof fetch;
export function scriptTimings(text: string, opts?: { wordsPerMinute?: number; leadMs?: number; tailMs?: number; gapMs?: number; pauses?: Record<number, number> }): Script;
export function mockMicrophone(text: string, opts?: Record<string, unknown>): { stream: MediaStream; script: Script; start: () => number; stop: () => void };

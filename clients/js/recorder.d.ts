// Types for recorder.js (stem contract v0).
export const CLIENT_VERSION: string;
export function pickMime(MR?: unknown): string;
export function newId(): string;
export interface Clip {
  id: string; blob: Blob; mime: string;
  pressStart: number; pressEnd: number; audioStart: number;
  context: Record<string, unknown>;
}
export type ContextFn = () => Record<string, unknown>;
export class PushToTalk {
  constructor(opts?: {
    getStream?: () => Promise<MediaStream>; now?: () => number; MediaRecorder?: unknown;
    key?: string; minMs?: number; keepStream?: boolean; blurOnPress?: boolean;
  });
  stream: MediaStream | null;
  key: string;
  on(event: "start", fn: (arg?: unknown) => void): () => void;
  on(event: "clip", fn: (clip: Clip) => void): () => void;
  on(event: "error", fn: (error: { name?: string } & Record<string, unknown>) => void): () => void;
  readonly recording: boolean;
  start(context?: Record<string, unknown>): Promise<void>;
  stop(): Promise<Clip | null> | void;
  bindKey(target?: EventTarget, contextFn?: ContextFn): () => void;
  bindButton(el: HTMLElement, contextFn?: ContextFn): () => void;
}

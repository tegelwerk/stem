// Types for uploader.js (stem contract v0).
import type { ClockSync } from "./clock.js";
import type { Clip } from "./recorder.js";
import type { EventWindow } from "./events.js";
export interface Storage {
  put(item: unknown): Promise<unknown> | unknown;
  delete(id: string): Promise<unknown> | unknown;
  all(): Promise<unknown[]> | unknown[];
}
export class MemoryStorage implements Storage {
  constructor();
  put(item: unknown): Promise<unknown>; delete(id: string): Promise<unknown>; all(): Promise<unknown[]>;
}
export class IndexedDBStorage implements Storage {
  constructor(name?: string);
  put(item: unknown): Promise<unknown>; delete(id: string): Promise<unknown>; all(): Promise<unknown[]>;
}
export interface UploadStatus {
  state: "pending" | "uploading" | "sent" | "retrying" | "rejected";
  attempts: number; error?: string; response?: unknown; duplicate?: boolean;
}
export class Uploader {
  constructor(opts: {
    baseUrl: string; sessionId: string | null; token: string; clientId?: string;
    clock?: ClockSync | null; storage?: Storage; fetch?: typeof fetch;
    minBackoffMs?: number; maxBackoffMs?: number;
  });
  status: Map<string, UploadStatus>;
  onStatus(fn: (id: string, status: UploadStatus) => void): () => void;
  add(clip: Clip, extra?: Partial<EventWindow>): Promise<string>;
  setOnline(on: boolean): void;
  pending(): Promise<unknown[]>;
  kick(): void;
  run(): Promise<void>;
}

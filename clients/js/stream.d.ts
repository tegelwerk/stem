// Types for stream.js (stem contract v0). Message shapes: schemas/v0/message.schema.json.
// Clients ignore message types they do not know; stem may add types within v0.
export interface StreamMessage { type: string; [key: string]: unknown }
export class ResultStream {
  constructor(opts: { baseUrl: string; sessionId: string | null; token: string; WebSocket?: unknown; retryMs?: number });
  url: string; connected: boolean; closed: boolean;
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  on(fn: (message: StreamMessage & Record<string, any>) => void): () => void;
  connect(): this;
  close(): void;
}

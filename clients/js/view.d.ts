// Types for view.js (stem contract, layers and locus).
export interface Axis { name: string; type?: string; unit?: string | null; scale?: number; translation?: number }
export interface Layer {
  layer_id: string; uri?: string | null; kind: string; shape?: number[]; dtype?: string | null;
  axes: Axis[];
  spectral?: { axis: string; coefficients?: number[]; unit?: string | null; values_uri?: string | null };
  displayed?: string[];
  pyramid?: { levels?: number; downsample?: number[][] };
  segmentation_version?: string | null;
  derived?: { from: string; region?: string; reduction: string; over?: string[] };
  view_group?: string | null;
  metadata?: Record<string, unknown>;
  version?: number;
}
export interface Locus {
  layer: string; view?: string; axes?: string[];
  index: number[]; world?: number[]; px?: number[]; footprint?: number[]; item?: string | null;
}
export interface ViewState {
  view: string; layer: string; axes: string[]; scale: number[]; offset: number[];
  level?: number; view_group?: string; slice?: Record<string, number>;
}
export function axisOf(layer: Layer, name: string): Axis;
export function toWorld(layer: Layer, name: string, i: number): number;
export function toIndex(layer: Layer, name: string, w: number): number;
export function worldPerIndex(layer: Layer, name: string, i?: number): number;
export class LinearView {
  constructor(opts: {
    view: string; layer: Layer; axes: string[]; scale?: number[]; offset?: number[];
    level?: number; viewGroup?: string | null; slice?: Record<string, number> | null; tolerance?: number;
  });
  view: string; layer: Layer; axes: string[]; scale: number[]; offset: number[];
  level: number; viewGroup: string | null; slice: Record<string, number> | null; tolerance: number;
  readonly dims: number;
  toIndex(...screen: number[]): number[];
  toScreen(...index: number[]): number[];
  toWorld(index: number[]): number[];
  zoomAt(f: number, ...screen: number[]): this;
  panBy(...d: number[]): this;
  fit(k: number, lo: number, hi: number, pixels: number, margin?: number): this;
  state(): ViewState;
  pixelItem(...screen: number[]): string | null;
  locus(...screen: number[]): Locus;
}
export function declareLayer(
  conn: { baseUrl: string; sessionId: string; token: string; fetch?: typeof fetch }, layer: Layer,
): Promise<Layer & { version: number }>;

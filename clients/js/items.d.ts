// Types for items.js (stem contract v0, docs/contract/v0.md section D).
export const TEXT: RegExp;
export const FIGURE: RegExp;
export const BOX: RegExp;
export const PIXEL: RegExp;
export const SEGMENT: RegExp;
export const REGION: RegExp;
export const RANGE: RegExp;
export const JOINT: RegExp;
export type ParsedItem =
  | { kind: "text"; surface: string | null; start: number; end: number }
  | { kind: "figure"; page: number; figure: string }
  | { kind: "box"; page: number; rect: [number, number, number, number] }
  | { kind: "pixel"; layer: string; index: number[] }
  | { kind: "segment"; layer: string; label: string }
  | { kind: "region"; layer: string; roi: string }
  | { kind: "range"; layer: string; from: number; to: number }
  | { kind: "joint"; layer: string; roi: string; from: number; to: number }
  | { kind: "app"; item: string };
export function parseAnyItem(item: string | null | undefined): ParsedItem | null;
export function spanItem(start: number, end: number, surface?: string | null): string;
export function figureItem(page: number, figureId: string): string;
export function boxItem(page: number, rect: number[]): string;
export function pixelItem(layer: string, index: number[]): string;
export function segmentItem(layer: string, label: number | string): string;
export function regionItem(layer: string, roiId: string): string;
export function rangeItem(layer: string, lo: number, hi: number): string;
export function jointItem(layer: string, roiId: string, lo: number, hi: number): string;

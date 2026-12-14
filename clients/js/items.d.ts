// Types for items.js (stem contract v0, docs/contract/v0.md section D).
export const TEXT: RegExp;
export const FIGURE: RegExp;
export const BOX: RegExp;
export type ParsedItem =
  | { kind: "text"; surface: string | null; start: number; end: number }
  | { kind: "figure"; page: number; figure: string }
  | { kind: "box"; page: number; rect: [number, number, number, number] }
  | { kind: "app"; item: string };
export function parseAnyItem(item: string | null | undefined): ParsedItem | null;
export function spanItem(start: number, end: number, surface?: string | null): string;
export function figureItem(page: number, figureId: string): string;
export function boxItem(page: number, rect: number[]): string;

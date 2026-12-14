// Types for text.js (stem contract v0). Item grammar: docs/contract/v0.md, section D.
import type { EventLogger } from "./events.js";
export interface Token { start: number; end: number; text: string }
export interface Span { surface: string | null; start: number; end: number }
// eslint-disable-next-line @typescript-eslint/no-explicit-any
export type Selector = Record<string, any>;
export const UNITS: Record<string, string>;
export function tokenize(text: string): Token[];
export function spanItem(start: number, end: number, surface?: string | null): string;
export function parseItem(item: string | null | undefined): Span | null;
export function quote(text: string, start: number, end: number, context?: number): Selector;
export function selectors(text: string, start: number, end: number, page?: number | null): Selector[];
export function exactOf(selectors: Selector[]): string | undefined;
export function anchor(text: string, selector: Selector): { start: number; end: number } | null;
export function expand(text: string, start: number, end: number, unit: string): { start: number; end: number };
// eslint-disable-next-line @typescript-eslint/no-explicit-any
export function linkTarget(text: string, link: any, transcriptWords?: { word: string }[], source?: string | null, page?: number | null): any;
export interface WordHit { start: number; end: number; text: string; item: string; surface?: TextSurface }
export class TextSurface {
  constructor(root: Element, opts?: { source?: string | null; id?: string | null; page?: number | null; separateElements?: boolean });
  root: Element; id: string | null; page: number | null; source: string | null; text: string;
  reindex(): void;
  offsetOf(node: Node, offset: number): number | null;
  rangeFor(start: number, end: number): Range | null;
  wordAt(x: number, y: number): WordHit | null;
  hitTest(): (x: number, y: number) => string | null;
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  selection(): any;
  bindSelection(logger: EventLogger): () => void;
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  linkTarget(link: any, transcriptWords?: { word: string }[]): any;
}
export class SurfaceSet {
  constructor(container: Element, surfaces?: TextSurface[]);
  container: Element;
  surfaces: Map<string, TextSurface>;
  add(surface: TextSurface): TextSurface;
  surfaceAt(clientX: number, clientY: number): TextSurface | null;
  wordAt(x: number, y: number): (WordHit & { surface: TextSurface }) | null;
  hitTest(): (x: number, y: number) => string | null;
  bindSelection(logger: EventLogger): () => void;
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  linkTarget(link: any, transcriptWords?: { word: string }[]): any;
}

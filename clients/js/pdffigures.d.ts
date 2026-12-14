// Types for pdffigures.js (stem contract v0). Figure ids are the "fig:1" / "fig@0"
// part of the figure item grammar ("p2/fig:1").
export interface Figure {
  id: string; number: string | null; caption: string | null; kinds: string[];
  rect: { x: number; y: number; w: number; h: number };
  [key: string]: unknown;
}
export function findFigures(
  opList: { fnArray: number[]; argsArray: unknown[] }, OPS: Record<string, number>,
  view: number[], textItems?: unknown[], opts?: { minFrac?: number; maxFrac?: number },
): Figure[];
export function figureAt(figures: Figure[], x: number, y: number): { figure: Figure; u: number; v: number } | null;

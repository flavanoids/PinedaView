// SPDX-License-Identifier: Apache-2.0
import { describe, expect, it } from "vitest";

import { flowField, paintFigures } from "./glassField";

/** A W×H signed distance (inside positive) of filled rects. */
function fieldOf(
  W: number,
  H: number,
  rects: [number, number, number, number][],
): Float32Array {
  const f = new Float32Array(W * H);
  for (let y = 0; y < H; y++)
    for (let x = 0; x < W; x++) {
      let best = -Infinity;
      for (const [x0, y0, x1, y1] of rects) {
        const dx = Math.max(x0 - x, x - x1);
        const dy = Math.max(y0 - y, y - y1);
        const out = Math.hypot(Math.max(dx, 0), Math.max(dy, 0));
        best = Math.max(best, out > 0 ? -out : -Math.max(dx, dy));
      }
      f[y * W + x] = best;
    }
  return f;
}

describe("the melt's flow", () => {
  const W = 80;
  const H = 80;
  const all = [[0, 0, W, H]] as const;

  it("finds a stroke that moved", () => {
    const a = fieldOf(W, H, [[20, 20, 32, 60]]);
    const b = fieldOf(W, H, [[28, 20, 40, 60]]);
    const u = flowField(a, b, W, H, all, 6, 30);
    const at = (x: number, y: number) => [
      u[(y * W + x) * 2]!,
      u[(y * W + x) * 2 + 1]!,
    ];
    const [ux, uy] = at(34, 40) as [number, number];
    // The old field read 8 px to the left matches the new one here.
    expect(ux).toBeLessThan(-5);
    expect(ux).toBeGreaterThan(-11);
    expect(Math.abs(uy)).toBeLessThan(2);
  });

  it("leaves what didn't move, and stays within its cap", () => {
    const a = fieldOf(W, H, [[20, 20, 32, 60]]);
    const same = flowField(a, a, W, H, all, 6, 30);
    // (The transport's blur draws the edge cells in by under a pixel.)
    expect(Math.max(...same.map(Math.abs))).toBeLessThan(1);
    const far = fieldOf(W, H, [[60, 20, 72, 60]]);
    const u = flowField(a, far, W, H, all, 6, 10);
    for (let i = 0; i < W * H; i++)
      expect(Math.hypot(u[i * 2]!, u[i * 2 + 1]!)).toBeLessThanOrEqual(10.01);
  });

  it("is zero outside the rects", () => {
    const a = fieldOf(W, H, [[20, 20, 32, 60]]);
    const b = fieldOf(W, H, [[28, 20, 40, 60]]);
    const u = flowField(a, b, W, H, [[10, 10, 50, 70]], 6, 30);
    expect(u[(5 * W + 5) * 2]).toBe(0);
    expect(u[(40 * W + 75) * 2]).toBe(0);
  });
});

describe("paintFigures", () => {
  const cell = (x0: number, x1: number, line = 0) => ({
    x0,
    x1,
    y0: line * 10,
    y1: line * 10 + 8,
    line,
  });

  it("turns two colours about and leaves the colon clear", () => {
    const aux = new Uint8Array(10 * 8 * 4);
    const cells = [0, 2, 4, 6, 8].map((x) => cell(x, x + 1));
    paintFigures(aux, 10, 8, cells, "12:34");
    const row = [0, 2, 4, 6, 8].map((x) => aux[x * 4 + 3]);
    expect(row).toEqual([128, 255, 0, 128, 255]);
  });

  it("gives a stacked clock's second line its own turns", () => {
    const aux = new Uint8Array(4 * 20 * 4);
    const cells = [cell(0, 1), cell(2, 3), cell(0, 1, 1), cell(2, 3, 1)];
    paintFigures(aux, 4, 20, cells, "1234");
    const px = (x: number, y: number) => aux[(y * 4 + x) * 4 + 3];
    expect([px(0, 2), px(3, 2), px(0, 16), px(3, 16)]).toEqual([
      128, 255, 128, 255,
    ]);
  });
});

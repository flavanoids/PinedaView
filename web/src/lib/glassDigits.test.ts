// SPDX-License-Identifier: Apache-2.0
import { describe, expect, it } from "vitest";

import type { Cell, Shape } from "./glass";
import { fromHalf, packField, toHalf } from "./glassField";
import {
  changedFigures,
  meltStats,
  pourAt,
  spring,
  STAGGER_MS,
  MELT_MS,
} from "./glassDigits";

describe("the minute's pour", () => {
  it("starts at the old figures and settles exactly on the new", () => {
    expect(pourAt(0)).toEqual({ grow: 0, drain: 0, env: 0, shade: 0, move: 0 });
    expect(pourAt(1)).toEqual({ grow: 1, drain: 1, env: 0, shade: 1, move: 1 });
  });

  it("has the new figure lead the old one's draining", () => {
    for (const t of [0.25, 0.4, 0.55]) {
      const p = pourAt(t);
      expect(p.grow).toBeGreaterThan(p.drain);
    }
  });

  it("overshoots a little, then settles back (a sprung landing)", () => {
    let top = 0;
    for (let t = 0; t <= 1.5; t += 0.01) top = Math.max(top, spring(t));
    expect(top).toBeGreaterThan(1.03);
    expect(top).toBeLessThan(1.1);
    expect(Math.abs(spring(1.43) - 1)).toBeLessThan(0.002);
  });

  it("swells only mid-pour", () => {
    expect(pourAt(0.5).env).toBeCloseTo(1);
    expect(pourAt(0.02).env).toBeLessThan(0.1);
    expect(pourAt(0.98).env).toBeLessThan(0.1);
  });

  it("a staggered turn of four figures still ends within 1.3 s", () => {
    expect(MELT_MS + 3 * STAGGER_MS).toBeLessThanOrEqual(1300);
  });
});

describe("melt stats", () => {
  it("reports fps and the slow frames", () => {
    const stamps = [0];
    for (let i = 1; i <= 60; i++)
      stamps.push(stamps[i - 1]! + (i === 30 ? 50 : 16));
    const s = meltStats(stamps, 2)!;
    expect(s.frames).toBe(60);
    expect(s.worst).toBe(50);
    expect(s.p50).toBe(16);
    expect(s.fps).toBeGreaterThan(55);
    expect(s.gates).toBe(2);
  });

  it("says nothing of a melt too short to measure", () => {
    expect(meltStats([0, 16], 1)).toBeNull();
  });
});

/** A W×H shape of filled rects (device px) with a true-ish distance. */
function shapeOf(
  W: number,
  H: number,
  rects: [number, number, number, number][],
  cells: Cell[],
): Shape {
  const f = new Float32Array(W * H);
  for (let y = 0; y < H; y++)
    for (let x = 0; x < W; x++) {
      let best = -Infinity;
      for (const [x0, y0, x1, y1] of rects) {
        const dx = Math.max(x0 - x, x - x1);
        const dy = Math.max(y0 - y, y - y1);
        const out = Math.hypot(Math.max(dx, 0), Math.max(dy, 0));
        const d = out > 0 ? -out : -Math.max(dx, dy);
        best = Math.max(best, d);
      }
      f[y * W + x] = best;
    }
  return {
    W,
    H,
    dpr: 1,
    r: 3,
    half: 4,
    geo: new Uint8Array(W * H * 4),
    aux: new Uint8Array(W * H * 4),
    field: packField(f, W, H),
    cells,
    figures: null as unknown as HTMLCanvasElement,
  };
}

describe("which figures change", () => {
  const cells: Cell[] = [0, 1, 2, 3].map((i) => ({
    x0: 10 + i * 30,
    x1: 34 + i * 30,
    y0: 10,
    y1: 50,
    line: 0,
  }));
  const bar = (i: number, y0: number): [number, number, number, number] => [
    16 + i * 30,
    y0,
    28 + i * 30,
    y0 + 20,
  ];
  const same: [number, number, number, number] = [1, 1, 0, 0];

  it("finds only the figures that differ, last one first", () => {
    const a = shapeOf(
      140,
      60,
      [bar(0, 15), bar(1, 15), bar(2, 15), bar(3, 15)],
      cells,
    );
    const b = shapeOf(
      140,
      60,
      [bar(0, 15), bar(1, 15), bar(2, 28), bar(3, 28)],
      cells,
    );
    const got = changedFigures(a, b, same)!;
    expect(got.rects).toHaveLength(2);
    // The rightmost pours first.
    expect(got.rects[0]![0]).toBeGreaterThan(got.rects[1]![2]!);
    expect(got.rects[1]![0]).toBeGreaterThanOrEqual(cells[2]!.x0 - 2);
    expect(got.deepest).toBeGreaterThan(4);
  });

  it("ignores a few stray pixels a neighbour spills into a cell", () => {
    const a = shapeOf(140, 60, [bar(0, 15), bar(1, 15), bar(3, 15)], cells);
    // Figure 3 changes; a sliver of it reaches back into figure 2's cell.
    const b = shapeOf(
      140,
      60,
      [bar(0, 15), bar(1, 15), bar(3, 28), [97, 40, 100, 42]],
      cells,
    );
    const got = changedFigures(a, b, same)!;
    expect(got.rects).toHaveLength(1);
    expect(got.rects[0]![0]).toBeGreaterThanOrEqual(cells[3]!.x0 - 4);
  });

  it("is null when nothing changes", () => {
    const a = shapeOf(140, 60, [bar(0, 15)], cells);
    expect(changedFigures(a, a, same)).toBeNull();
  });
});

describe("the field as half floats", () => {
  it("round-trips distances and slopes closely", () => {
    for (const v of [0, 0.5, -0.5, 1, -1, 3.25, -17.8, 120.4, -300.7, 0.001]) {
      const back = fromHalf(toHalf(v));
      expect(Math.abs(back - v)).toBeLessThanOrEqual(
        Math.max(1e-3, Math.abs(v) / 1000),
      );
    }
  });

  it("clamps what a half float can't hold", () => {
    expect(fromHalf(toHalf(1e6))).toBe(65504);
    expect(fromHalf(toHalf(-1e6))).toBe(-65504);
  });
});

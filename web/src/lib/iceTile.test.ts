// SPDX-License-Identifier: Apache-2.0
import { describe, expect, it } from "vitest";
import { iceTile } from "./iceTile";

const N = 64;
const at = (t: Uint8Array, x: number, y: number, ch: number): number =>
  t[(((y + N) % N) * N + ((x + N) % N)) * 4 + ch] ?? 0;

describe("iceTile", () => {
  const tile = iceTile(N);

  it("is the same ice every time", () => {
    expect(iceTile(N)).toEqual(tile);
  });

  it("repeats without a seam", () => {
    // The frost changes no faster across the tile's edge than inside it.
    const step = (x: number): number => {
      let sum = 0;
      for (let y = 0; y < N; y++)
        sum += Math.abs(at(tile, x, y, 3) - at(tile, x - 1, y, 3));
      return sum / N;
    };
    const inside = Array.from({ length: N - 1 }, (_, i) => step(i + 1));
    expect(step(0)).toBeLessThanOrEqual(Math.max(...inside));
  });

  it("has cracks, but is mostly clear", () => {
    let cracked = 0;
    for (let i = 0; i < N * N; i++) if ((tile[i * 4 + 2] ?? 0) > 128) cracked++;
    expect(cracked / (N * N)).toBeGreaterThan(0.02);
    expect(cracked / (N * N)).toBeLessThan(0.4);
  });

  it("tilts both ways about straight through", () => {
    const tilts = Array.from({ length: N * N }, (_, i) => tile[i * 4] ?? 0);
    expect(Math.min(...tilts)).toBeLessThan(118);
    expect(Math.max(...tilts)).toBeGreaterThan(138);
  });
});

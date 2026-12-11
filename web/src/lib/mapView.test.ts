// SPDX-License-Identifier: Apache-2.0
import { describe, expect, it } from "vitest";

import { SINGLE_ZOOM, TILE, fitZoom, mapView, thin, worldPx } from "./mapView";

const PAD = { x: 160, y: 90 };

describe("mapView", () => {
  it("puts lat/lon where the slippy-tile maths says", () => {
    const [x, y] = worldPx([0, 0], 1);
    expect(x).toBeCloseTo(TILE);
    expect(y).toBeCloseTo(TILE);
  });

  it("zooms one place in to its street", () => {
    expect(fitZoom([[39.8, -105.4]], 1600, 900, PAD)).toBe(SINGLE_ZOOM);
  });

  it("picks the closest zoom that keeps every place on screen", () => {
    const pts: [number, number][] = [
      [39.8, -105.4],
      [39.9, -105.6],
    ];
    const z = fitZoom(pts, 1600, 900, PAD);
    const view = mapView(pts, 1600, 900, PAD);
    expect(view.zoom).toBe(z);
    for (const p of pts) {
      const { x, y } = view.project(p);
      expect(x).toBeGreaterThanOrEqual(PAD.x - 1);
      expect(x).toBeLessThanOrEqual(1600 - PAD.x + 1);
      expect(y).toBeGreaterThanOrEqual(PAD.y - 1);
      expect(y).toBeLessThanOrEqual(900 - PAD.y + 1);
    }
    // One step closer, they wouldn't fit.
    const closer = mapView(pts, 1600, 900, PAD);
    expect(fitZoom(pts, 800, 450, PAD)).toBeLessThan(closer.zoom);
  });

  it("covers the whole map with tiles and nothing far off it", () => {
    const view = mapView([[39.8, -105.4]], 1600, 900);
    for (const t of view.tiles) {
      expect(t.left).toBeGreaterThan(-TILE);
      expect(t.top).toBeGreaterThan(-TILE);
      expect(t.left).toBeLessThan(1600);
      expect(t.top).toBeLessThan(900);
      expect(t.base).toContain(`/tile/${view.zoom}/`);
    }
    const covered = (x: number, y: number) =>
      view.tiles.some(
        (t) =>
          x >= t.left && x < t.left + TILE && y >= t.top && y < t.top + TILE,
      );
    for (const [x, y] of [
      [0, 0],
      [1599, 0],
      [0, 899],
      [1599, 899],
      [800, 450],
    ] as const)
      expect(covered(x, y)).toBe(true);
    // The place is in the middle.
    const c = view.project([39.8, -105.4]);
    expect(c.x).toBeCloseTo(800);
    expect(c.y).toBeCloseTo(450);
  });

  it("thins a long route but keeps both ends", () => {
    const route = Array.from(
      { length: 1000 },
      (_, i) => [39 + i / 1000, -105] as const,
    );
    const t = thin(route, 100);
    expect(t).toHaveLength(100);
    expect(t[0]).toBe(route[0]);
    expect(t.at(-1)).toBe(route.at(-1));
    expect(thin(route.slice(0, 5))).toHaveLength(5);
  });
});

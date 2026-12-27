// SPDX-License-Identifier: Apache-2.0
/**
 * The inside of the Ice glass (lib/glassFestive.ts), as one tile that
 * repeats without a seam: how each facet tilts what's seen through it
 * (r, g; 128 is straight through), the cracks between facets (b) and the
 * feathery frost on its face (a). Worked out once, in lib/glassWorker.ts,
 * so the shader reads one texel where it would otherwise add up noise for
 * every pixel of every frame. Seeded: every screen has the same ice.
 */

/** A lattice point's value, 0–1, the same every `n` steps. */
function hash(x: number, y: number, n: number, seed: number): number {
  const i = ((x % n) + n) % n;
  const j = ((y % n) + n) % n;
  let h = Math.imul(i + 1, 374761393) ^ Math.imul(j + 1, 668265263);
  h = Math.imul(h ^ (h >>> 13) ^ Math.imul(seed + 1, 1274126177), 1103515245);
  return ((h ^ (h >>> 16)) >>> 0) / 4294967296;
}

/** Smooth noise on an `n`×`n` lattice; u and v in 0–1 across the tile. */
function noise(u: number, v: number, n: number, seed: number): number {
  const x = u * n;
  const y = v * n;
  const i = Math.floor(x);
  const j = Math.floor(y);
  const fx = x - i;
  const fy = y - j;
  const sx = fx * fx * (3 - 2 * fx);
  const sy = fy * fy * (3 - 2 * fy);
  const a = hash(i, j, n, seed);
  const b = hash(i + 1, j, n, seed);
  const c = hash(i, j + 1, n, seed);
  const d = hash(i + 1, j + 1, n, seed);
  return a + (b - a) * sx + (c - a + (a - b - c + d) * sx) * sy;
}

/** Four octaves of it, 0–1. */
function cloud(u: number, v: number, n: number, seed: number): number {
  let sum = 0;
  let amp = 0.533;
  for (let o = 0; o < 4; o++) {
    sum += amp * noise(u, v, n << o, seed + o);
    amp /= 2;
  }
  return sum;
}

/** The nearest two of an `n`×`n` scatter of points: the facet this is in
    (its two tilts, -0.5–0.5) and how far off the crack to the next is. */
function facet(
  u: number,
  v: number,
  n: number,
  seed: number,
): [number, number, number] {
  const x = u * n;
  const y = v * n;
  const i = Math.floor(x);
  const j = Math.floor(y);
  let near = Infinity;
  let next = Infinity;
  let ci = 0;
  let cj = 0;
  for (let q = -1; q <= 1; q++)
    for (let p = -1; p <= 1; p++) {
      const dx = i + p + hash(i + p, j + q, n, seed) - x;
      const dy = j + q + hash(i + p, j + q, n, seed + 1) - y;
      const d = Math.hypot(dx, dy);
      if (d < near) {
        next = near;
        near = d;
        ci = i + p;
        cj = j + q;
      } else if (d < next) next = d;
    }
  return [
    hash(ci, cj, n, seed + 2) - 0.5,
    hash(ci, cj, n, seed + 3) - 0.5,
    next - near,
  ];
}

const clamp01 = (x: number): number => Math.min(1, Math.max(0, x));

/** size × size RGBA. */
export function iceTile(size: number): Uint8Array {
  const out = new Uint8Array(size * size * 4);
  for (let y = 0; y < size; y++)
    for (let x = 0; x < size; x++) {
      const u = x / size;
      const v = y / size;
      // Wavering lines crack more like ice than straight ones.
      const wu = u + 0.05 * (cloud(u, v, 6, 11) - 0.5);
      const wv = v + 0.05 * (cloud(u, v, 6, 21) - 0.5);
      const big = facet(wu, wv, 7, 31);
      const small = facet(wu, wv, 17, 41);
      const crack =
        0.9 * (1 - clamp01(big[2] / 0.06)) +
        0.3 * (1 - clamp01(small[2] / 0.06));
      const warp = cloud(u, v, 14, 51) * 0.22;
      const fern = clamp01((cloud(u + warp, v + warp, 28, 61) - 0.3) / 0.45);
      const o = (y * size + x) * 4;
      out[o] =
        128 + 127 * clamp01(0.5 + big[0] * 0.75 + small[0] * 0.25) - 63.5;
      out[o + 1] =
        128 + 127 * clamp01(0.5 + big[1] * 0.75 + small[1] * 0.25) - 63.5;
      out[o + 2] = 255 * clamp01(crack);
      out[o + 3] = 255 * fern;
    }
  return out;
}

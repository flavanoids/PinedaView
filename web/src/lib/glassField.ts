// SPDX-License-Identifier: Apache-2.0
/**
 * The glass's shape maths, with nothing of the page in it: the distance
 * field, the lens it makes, the field a minute's melt blends, and packing
 * it all into the textures lib/glassDigits.ts draws from. lib/glass.ts
 * bakes with it on the page; lib/glassWorker.ts runs it off the main
 * thread, so a minute's bake never holds up a frame.
 */

import type { Look } from "./glass";

/** What of a look the lens depends on. */
export type LensLook = Pick<Look, "bevel" | "dome" | "magnify">;

export function boxBlur(
  src: Float32Array,
  w: number,
  h: number,
  r: number,
  tmp?: Float32Array,
  out?: Float32Array,
): Float32Array {
  const t = tmp ?? new Float32Array(w * h);
  const o = out ?? new Float32Array(w * h);
  const d = 2 * r + 1;
  for (let y = 0; y < h; y++) {
    let s = 0;
    const row = y * w;
    for (let x = -r; x <= r; x++)
      s += src[row + Math.min(w - 1, Math.max(0, x))]!;
    for (let x = 0; x < w; x++) {
      t[row + x] = s / d;
      s +=
        src[row + Math.min(w - 1, x + r + 1)]! - src[row + Math.max(0, x - r)]!;
    }
  }
  for (let x = 0; x < w; x++) {
    let s = 0;
    for (let y = -r; y <= r; y++)
      s += t[Math.min(h - 1, Math.max(0, y)) * w + x]!;
    for (let y = 0; y < h; y++) {
      o[y * w + x] = s / d;
      s +=
        t[Math.min(h - 1, y + r + 1) * w + x]! - t[Math.max(0, y - r) * w + x]!;
    }
  }
  return o;
}

/** Squared distance transform along one row or column (Felzenszwalb &
    Huttenlocher), in place over `f` with `n` samples. */
function edt1(
  f: Float64Array,
  n: number,
  d: Float64Array,
  v: Int32Array,
  z: Float64Array,
): void {
  let k = 0;
  v[0] = 0;
  z[0] = -Infinity;
  z[1] = Infinity;
  for (let q = 1; q < n; q++) {
    let s = (f[q]! + q * q - (f[v[k]!]! + v[k]! * v[k]!)) / (2 * q - 2 * v[k]!);
    while (s <= z[k]!) {
      k--;
      s = (f[q]! + q * q - (f[v[k]!]! + v[k]! * v[k]!)) / (2 * q - 2 * v[k]!);
    }
    k++;
    v[k] = q;
    z[k] = s;
    z[k + 1] = Infinity;
  }
  k = 0;
  for (let q = 0; q < n; q++) {
    while (z[k + 1]! < q) k++;
    d[q] = (q - v[k]!) * (q - v[k]!) + f[v[k]!]!;
  }
  for (let q = 0; q < n; q++) f[q] = d[q]!;
}

/** Each pixel's distance (px) to the nearest pixel where `seed` is true. */
function distance(
  seed: (i: number) => boolean,
  W: number,
  H: number,
): Float32Array {
  const BIG = 1e12;
  const n = Math.max(W, H);
  const f = new Float64Array(n);
  const d = new Float64Array(n);
  const v = new Int32Array(n);
  const z = new Float64Array(n + 1);
  const g = new Float64Array(W * H);
  for (let i = 0; i < W * H; i++) g[i] = seed(i) ? 0 : BIG;
  for (let x = 0; x < W; x++) {
    for (let y = 0; y < H; y++) f[y] = g[y * W + x]!;
    edt1(f, H, d, v, z);
    for (let y = 0; y < H; y++) g[y * W + x] = f[y]!;
  }
  const out = new Float32Array(W * H);
  for (let y = 0; y < H; y++) {
    const row = y * W;
    for (let x = 0; x < W; x++) f[x] = g[row + x]!;
    edt1(f, W, d, v, z);
    for (let x = 0; x < W; x++) out[row + x] = Math.sqrt(f[x]!);
  }
  return out;
}

/** The dome's profile across a stroke: its slope falls off as (1 − depth)
    to this power, and the rim keeps this much of its own slope inside it.
    Shared with glassDigits.ts's shader, which builds the same surface from
    the distance field while the figures melt. */
export const DOME = { pow: 1.35, rimKeep: 0.92 };

/** The rim's slope (sine of its tilt: 0 level, 1 upright) `u` of the way
    across it (0 the outline, 1 its inner edge). Its cross-section is a
    squircle quarter, h = (1 − (1 − u)⁴)^¼, rather than a circle's: upright
    at the outline as a circle is, but it rolls over sooner and lies flat
    sooner, so the bending and light gather in a narrow band at the edge
    and the face inside is clear, as Apple's Liquid Glass is. Shared with
    glassDigits.ts's shader. */
export function rimSlope(u: number): number {
  const q = 1 - Math.min(1, Math.max(0, u));
  const s = (q * q * q) / Math.pow(Math.max(1e-6, 1 - q * q * q * q), 0.75);
  return s / Math.sqrt(1 + s * s);
}

/** Refraction through the glass: its index, the slab it stands on below
    the rim (× the rim's width), and the scale that brings the bend at its
    strongest to REFRACT.peak × the look's bend. Shared with the shader. */
export const REFRACT = { ior: 1.5, base: 0.5, peak: 2 };

/** How far the glass shifts what's behind it (× the look's bend in rim
    widths) where its surface tilts by `tl` (sine) `t` of the way across
    the rim: a ray straight through bends at the tilted face by Snell's
    law (n = REFRACT.ior) and travels down through the glass's thickness
    there before it reaches the photo, so the shift is the turned angle's
    tangent × the thickness. Peaks just inside the outline and falls off
    fast inward; a level face shifts nothing. */
export function refractAt(tl: number, t: number): number {
  return (refractRaw(tl, t) * REFRACT.peak) / REFRACT_NORM;
}

function refractRaw(tl: number, t: number): number {
  const s = Math.min(1, Math.max(0, tl));
  const c = Math.sqrt(1 - s * s);
  const st = s / REFRACT.ior;
  const ct = Math.sqrt(1 - st * st);
  // tan(θ − θt), written without tan θ (upright at the outline).
  const turn = (s * ct - c * st) / Math.max(1e-4, c * ct + s * st);
  const q = 1 - Math.min(1, Math.max(0, t));
  const h = Math.pow(Math.max(0, 1 - q * q * q * q), 0.25);
  return turn * (REFRACT.base + h);
}

/** The unscaled shift's peak across the rim (the shader is given it), so
    REFRACT.peak means what it says. */
export const REFRACT_NORM = (() => {
  let m = 0;
  for (let i = 0; i <= 400; i++) {
    const u = i / 400;
    m = Math.max(m, refractRaw(rimSlope(u), u));
  }
  return m || 1;
})();

/** The slope (0 level, 1 upright) at `sd` px inside the outline: the
    rim's squircle `r` wide (rimSlope), and with a dome, a gentler rise all
    the way to the stroke's spine `half` px in. */
export function tiltAt(
  sd: number,
  r: number,
  half: number,
  dome: number,
): number {
  const rim = rimSlope(sd / r);
  if (dome <= 0) return rim;
  const body =
    Math.pow(1 - Math.min(1, Math.max(0, sd / half)), DOME.pow) * dome;
  return 1 - (1 - rim * DOME.rimKeep) * (1 - body);
}

/** The glass's surface, from a true distance to the outline (not a blur
    of it, which squares off every corner): across the rim it rises as a
    quarter circle, standing straight up at the outline and level by the
    rim's width in. With the look's dome (the figures, not the cards'
    slabs) the whole stroke rises gently to its spine, so the middle is a
    lens too rather than a flat window. Returns the rim width and the
    strokes' half-width (device px), the softened coverage for the caustic,
    and per pixel the outward normal's x and y (its z follows), how far in
    across the rim (0–1) and how far from the spine (0–1, for the
    magnifying). With `field`, also the signed distance itself, its
    ridges outside the outline rounded off, for a melt to blend, packed
    with its slope (see packField). */
export function lens(
  A: Float32Array,
  W: number,
  H: number,
  size: number,
  look: LensLook,
  body: boolean,
): {
  r: number;
  half: number;
  B: Float32Array;
  nx: Float32Array;
  ny: Float32Array;
  t: Float32Array;
  m: Float32Array;
  field: MeltField | null;
} {
  const r = Math.max(3, size * look.bevel);
  const din = distance((i) => A[i]! < 0.5, W, H);
  const dout = distance((i) => A[i]! >= 0.5, W, H);
  // Signed distance, inside positive, nudged by the anti-aliased coverage
  // and smoothed a little so the pixel grid doesn't step the rim.
  let sd: Float32Array = new Float32Array(W * H);
  for (let i = 0; i < W * H; i++)
    sd[i] = A[i]! >= 0.5 ? din[i]! - 1 + A[i]! : A[i]! - dout[i]!;
  sd = boxBlur(boxBlur(sd, W, H, 2), W, H, 2);
  const dome = body ? look.dome : 0;
  const mag = body ? look.magnify : 0;
  const half = dome > 0 || mag > 0 ? strokeHalf(sd, W, H, r) : r;
  const nx = new Float32Array(W * H);
  const ny = new Float32Array(W * H);
  const t = new Float32Array(W * H);
  const m = new Float32Array(W * H);
  for (let y = 1; y < H - 1; y++) {
    for (let x = 1; x < W - 1; x++) {
      const i = y * W + x;
      const k = Math.min(1, Math.max(0, sd[i]! / r));
      t[i] = k;
      if (mag > 0 && sd[i]! > -0.5)
        m[i] = Math.min(1, Math.max(0, (half - sd[i]!) / half));
      const tilt = tiltAt(sd[i]!, r, half, dome);
      const gx = sd[i + 1]! - sd[i - 1]!;
      const gy = sd[i + W]! - sd[i - W]!;
      const gl = Math.hypot(gx, gy);
      if (gl < 1e-6 || tilt <= 0) continue;
      // Tilted outward, i.e. against the gradient.
      nx[i] = (-gx / gl) * tilt;
      ny[i] = (-gy / gl) * tilt;
    }
  }
  const b = Math.max(2, Math.round(r * 0.6));
  const B = boxBlur(boxBlur(A, W, H, b), W, H, b);
  return {
    r,
    half,
    B,
    nx,
    ny,
    t,
    m,
    field: body ? packField(meltField(sd, W, H, half), W, H) : null,
  };
}

/** The strokes' half-width (device px): the median depth along their
    spines, where the distance peaks. */
function strokeHalf(sd: Float32Array, W: number, H: number, r: number): number {
  const ridge: number[] = [];
  for (let y = 1; y < H - 1; y++) {
    for (let x = 1; x < W - 1; x++) {
      const i = y * W + x;
      const s = sd[i]!;
      if (s < 3) continue;
      if (
        s >= sd[i - 1]! &&
        s >= sd[i + 1]! &&
        s >= sd[i - W]! &&
        s >= sd[i + W]!
      )
        ridge.push(s);
    }
  }
  if (!ridge.length) return r;
  ridge.sort((a, c) => a - c);
  return Math.max(r, ridge[Math.floor(ridge.length / 2)]!);
}

/** The distance a melt blends. Outside the figures it has ridges (halfway
    between two strokes) that a blend carries into the glass as creases,
    so there it's rounded off; the outline itself stays exact. */
function meltField(
  sd: Float32Array,
  W: number,
  H: number,
  half: number,
): Float32Array {
  const ro = Math.max(2, Math.round(half * 0.35));
  const soft = boxBlur(boxBlur(sd, W, H, ro), W, H, ro);
  const out = Float32Array.from(sd);
  for (let i = 0; i < W * H; i++) {
    if (sd[i]! >= -1) continue;
    const w = Math.min(1, (-1 - sd[i]!) / (half * 0.6));
    out[i] = sd[i]! + (Math.min(soft[i]!, -1) - sd[i]!) * w * w * (3 - 2 * w);
  }
  return out;
}

/** A melt's field: the signed distance (device px, inside positive) for
    the page to compare minutes by, and the texture the shader reads, half
    floats: per pixel the distance and its slope across x and y (≈ 1 long
    away from the strokes' spines, shorter towards them), then 0. With the
    slope beside it the shader reads a blend's slope off the two fields
    directly instead of sampling the blend four more times round each
    pixel; as half floats it uploads as it is (a float upload is converted
    on the main thread, a stall the Pi felt at every minute). */
export interface MeltField {
  sd: Float32Array;
  tex: Uint16Array;
}

export const FIELD_STRIDE = 4;

const f32 = new Float32Array(1);
const u32 = new Uint32Array(f32.buffer);

/** A float as a half float's bits (rounded to nearest, clamped to ±65504). */
export function toHalf(v: number): number {
  f32[0] = v;
  const x = u32[0]!;
  const sign = (x >>> 16) & 0x8000;
  const e = ((x >>> 23) & 0xff) - 127 + 15;
  const m = x & 0x7fffff;
  if (e <= 0) {
    if (e < -10) return sign;
    const mm = (m | 0x800000) >>> (1 - e);
    return sign | ((mm + 0x1000) >>> 13);
  }
  if (e >= 31) return sign | 0x7bff;
  const h = sign | (e << 10) | (m >>> 13);
  // Round half up on the dropped bits; a carry rolls into the exponent.
  return m & 0x1000 ? Math.min(h + 1, sign | 0x7bff) : h;
}

/** A half float's bits back as a number. */
export function fromHalf(h: number): number {
  const s = h & 0x8000 ? -1 : 1;
  const e = (h >>> 10) & 0x1f;
  const m = h & 0x3ff;
  if (e === 0) return s * m * 2 ** -24;
  return s * (1 + m / 1024) * 2 ** (e - 15);
}

export function packField(f: Float32Array, W: number, H: number): MeltField {
  const tex = new Uint16Array(W * H * FIELD_STRIDE);
  for (let y = 0; y < H; y++) {
    for (let x = 0; x < W; x++) {
      const i = y * W + x;
      const o = i * FIELD_STRIDE;
      const l = x > 0 ? i - 1 : i;
      const r = x < W - 1 ? i + 1 : i;
      const u = y > 0 ? i - W : i;
      const d = y < H - 1 ? i + W : i;
      tex[o] = toHalf(f[i]!);
      tex[o + 1] = toHalf((f[r]! - f[l]!) / Math.max(1, r - l));
      tex[o + 2] = toHalf((f[d]! - f[u]!) / Math.max(1, (d - u) / W));
    }
  }
  return { sd: f, tex };
}

/** The lens and shadows packed as lib/glassDigits.ts samples them (see
    glass.ts Shape: geo, aux), from the figures' coverage `A`, the lens and
    the shadows' alpha (RGBA, alpha used). */
export function packShape(
  A: Float32Array,
  l: ReturnType<typeof lens>,
  sh: Uint8ClampedArray,
  W: number,
  H: number,
): { geo: Uint8Array; aux: Uint8Array } {
  const { B, nx, ny, t, m } = l;
  const geo = new Uint8Array(W * H * 4);
  const aux = new Uint8Array(W * H * 4);
  for (let i = 0; i < W * H; i++) {
    const p = i * 4;
    aux[p] = B[i]! * 255;
    aux[p + 1] = sh[p + 3]!;
    aux[p + 2] = m[i]! * 255;
    geo[p] = Math.round(nx[i]! * 127.5 + 127.5);
    geo[p + 1] = Math.round(ny[i]! * 127.5 + 127.5);
    geo[p + 2] = t[i]! * 255;
    geo[p + 3] = A[i]! * 255;
  }
  return { geo, aux };
}

/** Which of two colours each figure is (aux's alpha: 0 neither, as the
    colon is; 128 the first, 255 the second), turn about along each line.
    Each column of a line goes to the figure whose cell it's nearest, so a
    swash that leaves its cell keeps its own figure's colour. */
export function paintFigures(
  aux: Uint8Array,
  W: number,
  H: number,
  cells: { x0: number; y0: number; x1: number; y1: number; line: number }[],
  chars: string,
): void {
  let turn = 0;
  const marked = cells.map((c, i) => ({
    ...c,
    mark: /\d/.test(chars.charAt(i)) ? (turn++ % 2 === 0 ? 128 : 255) : 0,
  }));
  const lines = [...new Set(cells.map((c) => c.line))].map((line) => {
    const own = marked.filter((c) => c.line === line);
    const row = Array.from({ length: W }, (_, x) => {
      let near = Infinity;
      let mark = 0;
      for (const c of own) {
        const d = Math.max(c.x0 - x, x - c.x1);
        if (d < near) {
          near = d;
          mark = c.mark;
        }
      }
      return mark;
    });
    const mid = own.reduce((sum, c) => sum + (c.y0 + c.y1) / 2, 0) / own.length;
    return { mid, row };
  });
  for (let y = 0; y < H; y++) {
    let near = Infinity;
    let row: number[] = [];
    for (const l of lines) {
      const d = Math.abs(l.mid - y);
      if (d < near) {
        near = d;
        row = l.row;
      }
    }
    row.forEach((mark, x) => (aux[(y * W + x) * 4 + 3] = mark));
  }
}

/** The glass lifted off the photo, just: a contact shadow and a soft one
    below. Each is cast by a copy drawn off the canvas, so only the shadow
    lands. */
export function castShadows(
  cx: CanvasRenderingContext2D | OffscreenCanvasRenderingContext2D,
  shape: CanvasImageSource,
  W: number,
  H: number,
  dpr: number,
  look: Pick<Look, "shadows">,
  darker = 1,
): void {
  const away = W + H;
  for (const [y, blur, alpha] of look.shadows) {
    cx.shadowColor = `rgb(0 0 0 / ${Math.min(1, alpha * darker)})`;
    cx.shadowBlur = blur * dpr;
    cx.shadowOffsetX = away;
    cx.shadowOffsetY = y * dpr;
    cx.drawImage(shape, -away, 0);
  }
  cx.shadowColor = "transparent";
}

/** Where each part of the old figures flows to become the new ones, for a
    melt to move strokes rather than only pour one shape into another: a
    displacement (device px) per pixel of the new shape, pointing back to
    where the ink there comes from in the old one, so that reading the old
    field at x + u(x) gives about the new figure. Worked out inside each
    rect (device px, [x0, y0, x1, y1]) by optimal transport of the old
    figure's ink onto the new one's on a coarse grid (entropic, Sinkhorn):
    the cheapest way to move one into the other, so a 7's stroke travels
    into the 8's lower loop while what both share stays put. Smoothed, so
    strokes move as a body, carried a little beyond the ink, and no longer
    than `cap` px; 0 outside the rects. `a` is the old field laid in the new
    shape's box. Returns x, y pairs, W × H of them. */
export function flowField(
  a: Float32Array,
  b: Float32Array,
  W: number,
  H: number,
  rects: readonly (readonly [number, number, number, number])[],
  half: number,
  cap: number,
): Float32Array {
  const out = new Float32Array(W * H * 2);
  for (const [rx0, ry0, rx1, ry1] of rects) {
    const x0 = Math.max(0, Math.floor(rx0));
    const y0 = Math.max(0, Math.floor(ry0));
    const x1 = Math.min(W, Math.ceil(rx1));
    const y1 = Math.min(H, Math.ceil(ry1));
    const w = x1 - x0;
    const h = y1 - y0;
    if (w < 8 || h < 8) continue;
    // The grid: about GRID cells along the longer side, at most a stroke's
    // half-width each so a stroke is a few cells across.
    const step = Math.max(1, Math.min(half, Math.max(w, h) / GRID));
    const gw = Math.max(2, Math.round(w / step));
    const gh = Math.max(2, Math.round(h / step));
    const sx = w / gw;
    const sy = h / gh;
    const ink = (f: Float32Array): { x: number[]; y: number[] } => {
      const xs: number[] = [];
      const ys: number[] = [];
      for (let j = 0; j < gh; j++)
        for (let i = 0; i < gw; i++) {
          const px = x0 + Math.min(w - 1, Math.floor((i + 0.5) * sx));
          const py = y0 + Math.min(h - 1, Math.floor((j + 0.5) * sy));
          if (f[py * W + px]! > 0) {
            xs.push(i + 0.5);
            ys.push(j + 0.5);
          }
        }
      return { x: xs, y: ys };
    };
    const src = ink(a);
    const dst = ink(b);
    if (!src.x.length || !dst.x.length) continue;
    const back = transport(src, dst, Math.max(gw, gh));
    // Each new cell's displacement, then spread a little beyond the ink
    // (normalized blur) and smoothed.
    const ux = new Float32Array(gw * gh);
    const uy = new Float32Array(gw * gh);
    const wt = new Float32Array(gw * gh);
    dst.x.forEach((cx, k) => {
      const i = Math.floor(dst.y[k]!) * gw + Math.floor(cx);
      ux[i] = (back.x[k]! - cx) * sx;
      uy[i] = (back.y[k]! - dst.y[k]!) * sy;
      wt[i] = 1;
    });
    const r = 2;
    const bw = boxBlur(boxBlur(wt, gw, gh, r), gw, gh, r);
    const bx = boxBlur(boxBlur(ux, gw, gh, r), gw, gh, r);
    const by = boxBlur(boxBlur(uy, gw, gh, r), gw, gh, r);
    for (let i = 0; i < gw * gh; i++) {
      const m = bw[i]!;
      // Fading out away from the ink, where nothing needs to move.
      const k = m > 1e-4 ? Math.min(1, m / 0.25) / m : 0;
      ux[i] = bx[i]! * k;
      uy[i] = by[i]! * k;
    }
    for (let y = 0; y < h; y++)
      for (let x = 0; x < w; x++) {
        const gx = (x + 0.5) / sx - 0.5;
        const gy = (y + 0.5) / sy - 0.5;
        let vx = bilinear(ux, gw, gh, gx, gy);
        let vy = bilinear(uy, gw, gh, gx, gy);
        const l = Math.hypot(vx, vy);
        if (l > cap) {
          vx *= cap / l;
          vy *= cap / l;
        }
        const o = ((y + y0) * W + x + x0) * 2;
        out[o] = vx;
        out[o + 1] = vy;
      }
  }
  return out;
}

/** Cells along a rect's longer side for its transport. */
const GRID = 40;

/** Entropic optimal transport of equal mass on each of `src`'s points onto
    `dst`'s (Sinkhorn, squared distance, `size` the grid's extent): for each
    destination point, where its mass comes from (the plan's barycentre). */
function transport(
  src: { x: number[]; y: number[] },
  dst: { x: number[]; y: number[] },
  size: number,
): { x: Float64Array; y: Float64Array } {
  const n = src.x.length;
  const m = dst.x.length;
  // Blur of about a cell and a half: sharp enough to keep strokes apart.
  const eps = (1.5 / size) ** 2;
  const K = new Float64Array(n * m);
  for (let i = 0; i < n; i++)
    for (let j = 0; j < m; j++) {
      const dx = (src.x[i]! - dst.x[j]!) / size;
      const dy = (src.y[i]! - dst.y[j]!) / size;
      K[i * m + j] = Math.exp(-(dx * dx + dy * dy) / eps) + 1e-300;
    }
  const a = 1 / n;
  const b = 1 / m;
  const u = new Float64Array(n).fill(1);
  const v = new Float64Array(m).fill(1);
  for (let it = 0; it < 120; it++) {
    for (let i = 0; i < n; i++) {
      let s = 0;
      for (let j = 0; j < m; j++) s += K[i * m + j]! * v[j]!;
      u[i] = a / s;
    }
    for (let j = 0; j < m; j++) {
      let s = 0;
      for (let i = 0; i < n; i++) s += K[i * m + j]! * u[i]!;
      v[j] = b / s;
    }
  }
  const x = new Float64Array(m);
  const y = new Float64Array(m);
  for (let j = 0; j < m; j++) {
    let s = 0;
    let sx = 0;
    let sy = 0;
    for (let i = 0; i < n; i++) {
      const p = u[i]! * K[i * m + j]! * v[j]!;
      s += p;
      sx += p * src.x[i]!;
      sy += p * src.y[i]!;
    }
    x[j] = s > 0 ? sx / s : dst.x[j]!;
    y[j] = s > 0 ? sy / s : dst.y[j]!;
  }
  return { x, y };
}

/** f sampled at (x, y) between pixels; the edge carries on beyond. */
function bilinear(
  f: Float32Array,
  w: number,
  h: number,
  x: number,
  y: number,
): number {
  const cx = Math.max(0, Math.min(w - 1.001, x));
  const cy = Math.max(0, Math.min(h - 1.001, y));
  const ix = Math.floor(cx);
  const iy = Math.floor(cy);
  const fx = cx - ix;
  const fy = cy - iy;
  const i = iy * w + ix;
  const top = f[i]! + (f[i + 1]! - f[i]!) * fx;
  const bot = f[i + w]! + (f[i + w + 1]! - f[i + w]!) * fx;
  return top + (bot - top) * fy;
}

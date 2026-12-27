// SPDX-License-Identifier: Apache-2.0
/**
 * Stained liquid glass for the Photo Clock's figures, baked into a canvas
 * once per minute / photo / setting rather than filtered live: an SVG
 * displacement or backdrop filter would re-run on every frame on the Pi.
 *
 * Each figure is a rounded lens. Its height falls off over the last few
 * pixels to the outline; the slope bends the photo behind it (with a slight
 * split between red and blue at the edges), lights the side facing the
 * photo's own brightest spot in that light's colour, rims the whole outline
 * thinly, and darkens the far edges. A tint pools in the thick middle of
 * the strokes, the way coloured glass is deeper where it's thicker, and
 * the glass throws a faint caustic of it onto the photo away from the light.
 */

import {
  castShadows,
  lens,
  packShape,
  paintFigures,
  refractAt,
  type MeltField,
} from "./glassField";
import { effectiveTier } from "./tier.svelte";

export {
  DOME,
  FIELD_STRIDE,
  REFRACT,
  REFRACT_NORM,
  refractAt,
  rimSlope,
  tiltAt,
} from "./glassField";

export type RGB = [number, number, number];

export interface Light {
  /** Where the light is, in the photo's own 0–1 coordinates. */
  u: number;
  v: number;
  rgb: RGB;
}

const lightCache = new Map<string, Light>();

/** The photo's light: the middle of its brightest tenth, and its colour.
    Evenly lit photos get a soft daylight from above left. Cached by image src / key. */
export function findLight(
  img: HTMLImageElement | HTMLCanvasElement,
  cacheKey?: string,
): Light {
  const fallback: Light = { u: 0.15, v: -0.3, rgb: [255, 250, 240] };
  const key = cacheKey ?? (img instanceof HTMLImageElement ? img.src : "");
  if (key && lightCache.has(key)) return lightCache.get(key)!;

  const w = 48;
  const [iw, ih] =
    img instanceof HTMLImageElement
      ? [img.naturalWidth, img.naturalHeight]
      : [img.width, img.height];
  const h = Math.max(1, Math.round((w * ih) / iw));
  const c = document.createElement("canvas");
  c.width = w;
  c.height = h;
  const ctx = c.getContext("2d", { willReadFrequently: true });
  if (!ctx) return fallback;
  ctx.drawImage(img, 0, 0, w, h);
  let px: Uint8ClampedArray;
  try {
    px = ctx.getImageData(0, 0, w, h).data;
  } catch {
    return fallback; // a cross-origin photo can't be read
  }
  const lum = new Float32Array(w * h);
  for (let i = 0; i < w * h; i++)
    lum[i] =
      0.2126 * px[i * 4]! + 0.7152 * px[i * 4 + 1]! + 0.0722 * px[i * 4 + 2]!;
  const sorted = Float32Array.from(lum).sort();
  const cut = sorted[Math.floor(sorted.length * 0.9)]!;
  if (cut - sorted[Math.floor(sorted.length * 0.5)]! < 30) {
    if (key) lightCache.set(key, fallback);
    return fallback;
  }
  let n = 0;
  let su = 0;
  let sv = 0;
  const rgb: RGB = [0, 0, 0];
  for (let i = 0; i < w * h; i++) {
    if (lum[i]! < cut) continue;
    n++;
    su += (i % w) + 0.5;
    sv += Math.floor(i / w) + 0.5;
    rgb[0] += px[i * 4]!;
    rgb[1] += px[i * 4 + 1]!;
    rgb[2] += px[i * 4 + 2]!;
  }
  // Lift the colour to a light: keep its hue, push it near full brightness.
  const top = Math.max(...rgb) || 1;
  const result: Light = {
    u: su / n / w,
    v: sv / n / h,
    rgb: rgb.map((c) => 155 + (100 * c) / top) as RGB,
  };
  if (key) {
    lightCache.set(key, result);
    if (lightCache.size > 50)
      lightCache.delete(lightCache.keys().next().value!);
  }
  return result;
}

export interface Bake extends Figures {
  canvas: HTMLCanvasElement;
  img: HTMLImageElement;
  /** Photo → screen: object-fit cover's scale and offset. */
  scale: number;
  x: number;
  y: number;
  look: Look;
  /** 0–1: how milky the glass is (the Glass opacity setting). */
  milk: number;
  tint: RGB | null;
  light: Light;
  /** 0–1: how bright the photo is behind the figures (glareOf). */
  glare: number;
  /** 0–1: mean photo luma behind the figures. */
  luma?: number;
}

/** How the glass answers a bright photo behind it (Bake.glare at 1): this
    much less milk, this much smoke, this much more shade on the rim away
    from the light, and its shadows this many times darker again. Shared
    with glassDigits.ts's shader. */
export const GLARE = { milk: 0.6, smoke: 0.14, shade: 0.6, shadow: 2.6 };

/** How clear glass answers a dark photo behind it (gloomOf at 1): its
    wash rises towards `veil` by `mix` of the way, and it's lifted this much
    towards white, so it still reads. Kept low: Liquid Glass stays clear
    and reads by its lit rim, not by a frost. Shared with the shader. */
export const GLOOM = { veil: 0.55, mix: 0.6, lift: 0.18 };

/** Glass reflects more the more it's tilted from the eye (Fresnel): the
    wash is this much of itself on a level face, and rises by `edge` × its
    own amount as the face turns upright (as (1 − nz)^1.5), so the rim
    reads bright over any photo while the face stays clear. Shared with
    the shader. */
export const FRESNEL = { face: 0.8, edge: 0.5 };

/** Frosted face, clear bevel (iOS 26's Liquid Glass): inside the bevel's
    shoulder the glass sees the photo through a heavy blur (a copy
    1/`down` the size blurred `blur` px there, so about down × blur px on
    screen), its colour kept a little richer (`sat`) and lifted, and the
    milk there is `wash` of itself, so the face is a bright frost of the
    photo's colours rather than a white veil. The shoulder, where the
    bevel meets the face, sits `at` of the way across the rim with a lit
    line `width` wide. Shared with the shader. */
export const FROST = { down: 8, blur: 4, sat: 1.2, lift: 0.1, wash: 0.55 };
export const SHOULDER = { at: 0.6, width: 0.12 };

/** A photo's brightness behind the glass (mean luma, 0–1) as glare: none
    up to a mid-grey, all of it by a pale wall or sky. */
export function glareOf(luma: number): number {
  const t = Math.min(1, Math.max(0, (luma - 0.45) / 0.35));
  return t * t * (3 - 2 * t);
}

/** A photo's darkness behind the glass (mean luma, 0–1) as gloom: none
    for pale or mid-tones, full for dark night skies or deep shadows. */
export function gloomOf(luma: number): number {
  const t = Math.min(1, Math.max(0, (0.45 - luma) / 0.35));
  return t * t * (3 - 2 * t);
}

/** Where and how the figures sit: everything their shape depends on. */
export interface Figures {
  /** The canvas's box on screen (CSS px), padded round the figures. */
  left: number;
  top: number;
  width: number;
  height: number;
  /** Ink box centre of the figures, screen px. */
  cx: number;
  cy: number;
  text: string;
  font: (px: number) => string;
  size: number;
  spacing: number;
}

/** What the figures' height is measured on: every digit and the colon, so
    the baseline is the same every minute. Measured on the time itself, a
    round 0's overshoot below the line moved every figure a pixel between
    1:20 and 1:21, and each turn melted figures that hadn't changed. */
const INK_REF = "0123456789:";

/** The figures drawn white on a canvas the size of their box (device px),
    tabular like the DOM ones: every digit in a cell as wide as a "0". */
function drawFigures(
  b: Figures,
  W: number,
  H: number,
  dpr: number,
): { shape: HTMLCanvasElement; A: Float32Array; cells: Cell[] } {
  const size = b.size * dpr;
  const cells: Cell[] = [];
  const shape = document.createElement("canvas");
  shape.width = W;
  shape.height = H;
  const sx = shape.getContext("2d", { willReadFrequently: true })!;
  sx.font = b.font(size);
  sx.fillStyle = "#fff";
  sx.textAlign = "center";
  sx.textBaseline = "alphabetic";
  const space = b.spacing * dpr;
  const adv = (ch: string) =>
    /\d/.test(ch) ? sx.measureText("0").width : sx.measureText(ch).width;
  const lines = b.text.split("\n");

  if (lines.length > 1) {
    const lineHeight = size * 0.85;
    const totalHeight = (lines.length - 1) * lineHeight;
    const midY = (b.cy - b.top) * dpr;
    lines.forEach((line, lineIdx) => {
      const lineTotal = [...line].reduce(
        (s, ch) => s + adv(ch) + space,
        -space,
      );
      const ink = sx.measureText(INK_REF);
      const lineCenterY = midY - totalHeight / 2 + lineIdx * lineHeight;
      const baseline =
        lineCenterY +
        (ink.actualBoundingBoxAscent - ink.actualBoundingBoxDescent) / 2;
      let pen = (b.cx - b.left) * dpr - lineTotal / 2;
      for (const ch of line) {
        const a = adv(ch);
        sx.fillText(ch, pen + a / 2, baseline);
        cells.push(cellOf(pen, a, baseline, ink, lineIdx));
        pen += a + space;
      }
    });
  } else {
    const total = [...b.text].reduce((s, ch) => s + adv(ch) + space, -space);
    const ink = sx.measureText(INK_REF);
    const baseline =
      (b.cy - b.top) * dpr +
      (ink.actualBoundingBoxAscent - ink.actualBoundingBoxDescent) / 2;
    let pen = (b.cx - b.left) * dpr - total / 2;
    for (const ch of b.text) {
      const a = adv(ch);
      sx.fillText(ch, pen + a / 2, baseline);
      cells.push(cellOf(pen, a, baseline, ink, 0));
      pen += a + space;
    }
  }
  const raw = sx.getImageData(0, 0, W, H).data;
  const A = new Float32Array(W * H);
  for (let i = 0; i < W * H; i++) A[i] = raw[i * 4 + 3]! / 255;
  return { shape, A, cells };
}

/** One figure's cell, device px: its advance across, its line's ink up
    and down. */
export interface Cell {
  x0: number;
  y0: number;
  x1: number;
  y1: number;
  /** Which line (0 the top; a stacked clock has two). */
  line: number;
}

function cellOf(
  pen: number,
  adv: number,
  baseline: number,
  ink: TextMetrics,
  line: number,
): Cell {
  return {
    x0: pen,
    x1: pen + adv,
    y0: baseline - ink.actualBoundingBoxAscent,
    y1: baseline + ink.actualBoundingBoxDescent,
    line,
  };
}

/** A glass look: the numbers shared by the CPU bake below and
    lib/glassDigits.ts's shader, so the two can't drift apart. */
export interface Look {
  /** The rim's width, as a share of the font size. */
  bevel: number;
  /** How far the rim reaches out for what it shows, × the rim's width. */
  bend: number;
  /** Red bent this much more than green, blue this much less. */
  disperse: number;
  /** How sharp the glass sees the photo: its blur, CSS px. */
  blur: number;
  /** The Glass opacity setting × this is how far it's washed to white. */
  milk: number;
  /** A tint's stain: this much at the rim, plus this much inside. */
  stain: readonly [number, number];
  /** How much the rim away from the light darkens. */
  shade: number;
  /** Rim light: on the side facing the light, the side away (its
      reflection), and all round; sharpened by the power. */
  rimLit: number;
  rimBack: number;
  rimAll: number;
  rimPow: number;
  /** How much the rim's light takes the colour of the photo it bends
      (0, all the photo's own light; 1, all the photo right there), so
      each stretch of the edge glows with what's beside it. */
  rimLocal: number;
  /** How frosted the face inside the bevel is (0, clear; FROST). */
  frost: number;
  /** The lit line where the bevel meets the face (SHOULDER). */
  shoulder: number;
  /** A fine specular line along the lit rim. */
  spec: number;
  specPow: number;
  /** The faint colour the glass throws off away from the light. */
  caustic: number;
  /** The figures' lens beyond the rim: how far the whole stroke domes
      (0, a flat middle), how much its thick middle magnifies what's behind
      (1.06× at 0.06), and the broad gloss the dome takes on its lit side. */
  dome: number;
  magnify: number;
  gloss: number;
  /** Sandblasted: matte and even to the edge, no lens and no shine; the
      photo's colours come through its blur under a white veil (MATTE). */
  matte: boolean;
  /** What the glass is made of beyond clear (lib/glassFestive.ts): red and
      green figures turn about, a candy cane's ribbons, or cracked ice.
      Drawn live only; baked on the CPU it's the plain glass. */
  festive: "none" | "holly" | "cane" | "ice";
  /** How deep the snow lies on the figures, as a share of the font size. */
  snow: number;
  /** The glass's shadows: [drop (CSS px), blur (CSS px), alpha]. */
  shadows: readonly (readonly [number, number, number])[];
}

export type LookName =
  "liquid" | "frosted" | "crystal" | "holly" | "cane" | "ice";

/** After iOS's Liquid Glass: clear in the middle, the bending and the
    light all in a rounded rim. The others vary it. */
const LIQUID: Look = {
  bevel: 0.028,
  bend: 1.3,
  disperse: 0.06,
  blur: 1.2,
  milk: 0.33,
  stain: [0.1, 0.18],
  shade: 0.16,
  rimLit: 0.7,
  rimBack: 0.25,
  rimAll: 0.18,
  rimPow: 3.8,
  rimLocal: 0.5,
  frost: 1,
  shoulder: 0.3,
  spec: 0.32,
  specPow: 80,
  caustic: 0.05,
  dome: 0.35,
  magnify: 0.04,
  gloss: 0.16,
  matte: false,
  festive: "none",
  snow: 0,
  shadows: [
    [2, 3, 0.08],
    [10, 24, 0.12],
  ],
};

export const LOOKS: Record<LookName, Look> = {
  liquid: LIQUID,
  /** Ground glass: the photo behind is only colour, the figures always
      read. */
  /** Sandblasted glass: the photo behind is only soft colour, the
      figures always read, and nothing shines. */
  frosted: {
    ...LIQUID,
    blur: 18,
    milk: 0.75,
    caustic: 0,
    dome: 0,
    magnify: 0,
    gloss: 0,
    matte: true,
  },
  /** Cut crystal: a wider, brighter rim, more bend and colour split, almost
      nothing in the middle. */
  crystal: {
    ...LIQUID,
    bevel: 0.075,
    bend: 1,
    disperse: 0.14,
    blur: 0.6,
    milk: 0.12,
    rimLit: 0.95,
    rimBack: 0.5,
    rimAll: 0.12,
    rimPow: 2,
    spec: 0.6,
    specPow: 64,
    caustic: 0.08,
    // Cut, not poured: the bending stays in the rim, and it's clear.
    frost: 0,
    shoulder: 0,
    dome: 0,
    magnify: 0,
    gloss: 0,
    shadows: [
      [2, 3, 0.08],
      [10, 24, 0.1],
    ],
  },
  /** Light red and light green figures, turn about: boiled sweets. Little
      milk, so the colour stays clear, and a brighter rim. */
  holly: {
    ...LIQUID,
    festive: "holly",
    milk: 0.1,
    bevel: 0.05,
    rimLit: 0.9,
    rimAll: 0.26,
    spec: 0.6,
    gloss: 0.3,
    dome: 0.5,
    caustic: 0.1,
  },
  /** A glass rod with red and green ribbons wound inside it. */
  cane: {
    ...LIQUID,
    festive: "cane",
    milk: 0.2,
    bevel: 0.05,
    rimLit: 0.9,
    spec: 0.6,
    gloss: 0.3,
    dome: 0.5,
  },
  /** Cracked lake ice with snow lying on it. */
  ice: {
    ...LIQUID,
    festive: "ice",
    snow: 0.046,
    milk: 0.12,
    bevel: 0.045,
    rimLit: 0.9,
    spec: 0.5,
  },
};

/** The sandblasted look's numbers, shared with glassDigits.ts's shader:
    how much colour it gives back before the veil (a veil washes it out),
    the veil over a dark photo (the frost catches the room's light), the
    grey it takes over a glaring one, its fine tooth, and how much lighter
    its cut edge is (within half the rim). */
export const MATTE = {
  saturate: 1.25,
  gloomVeil: 0.7,
  gloomMix: 0.8,
  glare: 0.1,
  grain: 0.03,
  edge: 0.06,
};

/** The glass's shape alone, with no photo in it: what lib/glassDigits.ts
    bends the photos through live. Device px, rows top first.
    `geo`: the outward normal's x and y (0–255 for -1–1), how far in from
    the outline (0–255 across the rim), and the figures' coverage.
    `aux`: the softened coverage (for the caustic), the shadows' alpha and
    how far from the strokes' spine (0–255, for the magnifying). */
export interface Shape {
  W: number;
  H: number;
  dpr: number;
  /** The rim's width, device px. */
  r: number;
  /** The strokes' half-width, device px (the rim's, for a slab). */
  half: number;
  geo: Uint8Array;
  aux: Uint8Array;
  /** The figures' signed distance (device px, inside positive) and its
      texture with the slope (lib/glassField.ts packField), for a melt
      into the next minute's; null for a slab. */
  field: MeltField | null;
  /** Each figure's cell, in the order of the text (a slab has none). */
  cells: Cell[];
  /** The figures alone, white, for casting shadows. */
  figures: HTMLCanvasElement;
}

function shapeDpr(): number {
  const maxDpr = effectiveTier() === "lite" ? 1 : 1.5;
  return Math.min(maxDpr, window.devicePixelRatio || 1);
}

export function bakeShape(b: Figures, look: Look): Shape | null {
  const dpr = shapeDpr();
  const W = Math.round(b.width * dpr);
  const H = Math.round(b.height * dpr);
  if (W < 4 || H < 4) return null;
  const { shape, A, cells } = drawFigures(b, W, H, dpr);
  return painted(
    shapeOf(shape, A, W, H, dpr, b.size * dpr, look, true, cells),
    look,
    b.text,
  );
}

/** The shape with each figure marked for its colour, for the look that has
    two (paintFigures). */
function painted(s: Shape, look: Look, text: string): Shape {
  if (look.festive === "holly")
    paintFigures(s.aux, s.W, s.H, s.cells, text.replace("\n", ""));
  return s;
}

/** bakeShape(), its costly part (the distance fields, lens and shadows,
    tens of ms on the Pi) run in lib/glassWorker.ts so a minute's bake
    never holds up a frame; only drawing the figures stays here. On the
    page as before when there's no worker. */
export async function bakeShapeOff(
  b: Figures,
  look: Look,
): Promise<Shape | null> {
  const dpr = shapeDpr();
  const W = Math.round(b.width * dpr);
  const H = Math.round(b.height * dpr);
  if (W < 4 || H < 4) return null;
  const { shape, A, cells } = drawFigures(b, W, H, dpr);
  const size = b.size * dpr;
  const off = await bakeInWorker({
    A,
    W,
    H,
    dpr,
    size,
    look: {
      bevel: look.bevel,
      dome: look.dome,
      magnify: look.magnify,
      shadows: look.shadows,
    },
  });
  if (!off)
    return painted(
      shapeOf(shape, A, W, H, dpr, size, look, true, cells),
      look,
      b.text,
    );
  let { aux } = off;
  if (!off.shadowed) {
    // No OffscreenCanvas in the worker: the shadows are cast here.
    const sh = shadowsOf(shape, W, H, dpr, look);
    aux = Uint8Array.from(aux);
    for (let i = 0; i < W * H; i++) aux[i * 4 + 1] = sh[i * 4 + 3]!;
  }
  return painted(
    {
      W,
      H,
      dpr,
      r: off.r,
      half: off.half,
      geo: off.geo,
      aux,
      field: off.field,
      cells,
      figures: shape,
    },
    look,
    b.text,
  );
}

export interface WorkerJob {
  A: Float32Array;
  W: number;
  H: number;
  dpr: number;
  size: number;
  look: Pick<Look, "bevel" | "dome" | "magnify" | "shadows">;
}

export interface WorkerResult {
  r: number;
  half: number;
  geo: Uint8Array;
  aux: Uint8Array;
  field: MeltField | null;
  /** The shadows are in aux (the worker had an OffscreenCanvas). */
  shadowed: boolean;
}

/** A melt's flow, worked out in the worker (lib/glassField.ts flowField):
    the old and new figures' distances, laid in the same box. */
export interface FlowJob {
  a: Float32Array;
  b: Float32Array;
  W: number;
  H: number;
  rects: [number, number, number, number][];
  half: number;
  cap: number;
}

let worker: Worker | null | undefined;
let jobs = 0;
const waiting = new Map<number, (r: unknown) => void>();

function glassWorker(): Worker | null {
  if (worker === undefined) {
    try {
      worker =
        typeof Worker === "function"
          ? new Worker(new URL("./glassWorker.ts", import.meta.url), {
              type: "module",
            })
          : null;
    } catch {
      worker = null;
    }
    if (worker) {
      worker.onmessage = (e: MessageEvent<{ id: number }>) => {
        waiting.get(e.data.id)?.(e.data);
        waiting.delete(e.data.id);
      };
      // A worker that won't run (blocked, failed to load): bake here from
      // now on, and answer whatever was waiting.
      worker.onerror = () => {
        worker?.terminate();
        worker = null;
        for (const done of waiting.values()) done(null);
        waiting.clear();
      };
    }
  }
  return worker;
}

function ask<T>(msg: object, moved: Transferable[]): Promise<T | null> {
  const w = glassWorker();
  if (!w) return Promise.resolve(null);
  const id = ++jobs;
  return new Promise((done) => {
    waiting.set(id, done as (r: unknown) => void);
    w.postMessage({ ...msg, id }, moved);
  });
}

function bakeInWorker(job: WorkerJob): Promise<WorkerResult | null> {
  // A copy of the coverage goes; the page keeps its own for a fallback.
  const A = Float32Array.from(job.A);
  return ask<WorkerResult>({ kind: "bake", ...job, A }, [A.buffer]);
}

/** A melt's flow as half floats (x, y per pixel), or null without a
    worker (the melt then pours without it). */
export async function flowOff(job: FlowJob): Promise<Uint16Array | null> {
  const a = Float32Array.from(job.a);
  const b = Float32Array.from(job.b);
  const r = await ask<{ flow: Uint16Array }>({ kind: "flow", ...job, a, b }, [
    a.buffer,
    b.buffer,
  ]);
  return r?.flow ?? null;
}

/** The ice's grain (lib/iceTile.ts), worked out off the page; null without
    a worker. */
export async function iceTileOff(size: number): Promise<Uint8Array | null> {
  const r = await ask<{ tile: Uint8Array }>({ kind: "ice", size }, []);
  return r?.tile ?? null;
}

/** The bevel a panel's `rim` is measured against: a look with this bevel
    gets a rim `rim` px wide, the others in proportion. Liquid's own was
    this until its rim went to a hairline (iOS 26's); pinned so Crystal's
    and Frosted's panels stay as they were. */
const PANEL_BEVEL = 0.055;

/** A rounded slab of the same glass (the music card's): `width`×`height`
    CSS px with corner `radius`, centred in a canvas `pad` larger all round
    for its shadows. Its rim is `rim` CSS px in the Liquid look, wider or
    narrower with the others as the figures' is. */
export function bakePanel(
  width: number,
  height: number,
  radius: number,
  rim: number,
  pad: number,
  look: Look,
): Shape | null {
  const tier = effectiveTier();
  const maxDpr = tier === "lite" ? 1 : 1.5;
  const dpr = Math.min(maxDpr, window.devicePixelRatio || 1);
  const W = Math.round((width + pad * 2) * dpr);
  const H = Math.round((height + pad * 2) * dpr);
  if (W < 4 || H < 4) return null;
  const shape = document.createElement("canvas");
  shape.width = W;
  shape.height = H;
  const sx = shape.getContext("2d", { willReadFrequently: true })!;
  sx.fillStyle = "#fff";
  sx.beginPath();
  sx.roundRect(pad * dpr, pad * dpr, width * dpr, height * dpr, radius * dpr);
  sx.fill();
  const raw = sx.getImageData(0, 0, W, H).data;
  const A = new Float32Array(W * H);
  for (let i = 0; i < W * H; i++) A[i] = raw[i * 4 + 3]! / 255;
  return shapeOf(shape, A, W, H, dpr, (rim * dpr) / PANEL_BEVEL, look, false);
}

/** The lens, shadows and packing every glass shape shares. */
function shapeOf(
  shape: HTMLCanvasElement,
  A: Float32Array,
  W: number,
  H: number,
  dpr: number,
  size: number,
  look: Look,
  body: boolean,
  cells: Cell[] = [],
): Shape {
  const l = lens(A, W, H, size, look, body);
  const sh = shadowsOf(shape, W, H, dpr, look);
  const { geo, aux } = packShape(A, l, sh, W, H);
  const { r, half, field } = l;
  return { W, H, dpr, r, half, geo, aux, field, cells, figures: shape };
}

function shadowsOf(
  shape: HTMLCanvasElement,
  W: number,
  H: number,
  dpr: number,
  look: Look,
): Uint8ClampedArray {
  const shadow = document.createElement("canvas");
  shadow.width = W;
  shadow.height = H;
  const shx = shadow.getContext("2d", { willReadFrequently: true })!;
  castShadows(shx, shape, W, H, dpr, look);
  return shx.getImageData(0, 0, W, H).data;
}

function smoothstep01(a: number, b: number, x: number): number {
  const k = Math.min(1, Math.max(0, (x - a) / (b - a)));
  return k * k * (3 - 2 * k);
}

/** One pixel of glass: the photo seen through it (`sample(dx, dy, ch)`
    reads channel ch, 0–255, that far away in device px), stained, washed
    and lit. The same steps as glassDigits.ts's fragment shader. */
function shadeGlass(
  nx: number,
  ny: number,
  t: number,
  m: number,
  r: number,
  half: number,
  sample: (dx: number, dy: number, ch: number) => number,
  L: [number, number],
  lc: RGB,
  tn: number[] | null,
  milk: number,
  luma: number,
  look: Look,
  out: Uint8ClampedArray,
  p: number,
  frost?: (dx: number, dy: number, ch: number) => number,
): void {
  if (look.matte) {
    let cr = sample(0, 0, 0);
    let cg = sample(0, 0, 1);
    let cb = sample(0, 0, 2);
    if (tn) {
      const s = look.stain[0] + look.stain[1];
      cr *= 1 - s + s * tn[0]!;
      cg *= 1 - s + s * tn[1]!;
      cb *= 1 - s + s * tn[2]!;
    }
    const lum = 0.2126 * cr + 0.7152 * cg + 0.0722 * cb;
    const sat = (c: number) =>
      Math.min(255, Math.max(0, lum + (c - lum) * MATTE.saturate));
    const veil =
      milk + (MATTE.gloomVeil - milk) * gloomOf(luma) * MATTE.gloomMix;
    const dim = 1 - MATTE.glare * glareOf(luma);
    // A fixed hash of the pixel for the tooth; the cut edge a hair lighter.
    const h = Math.sin(p * 12.9898) * 43758.5453;
    const lift =
      ((h - Math.floor(h) - 0.5) * MATTE.grain +
        (1 - Math.min(1, Math.max(0, t / 0.5))) * MATTE.edge) *
      255;
    out[p] = (sat(cr) + (255 - sat(cr)) * veil) * dim + lift;
    out[p + 1] = (sat(cg) + (255 - sat(cg)) * veil) * dim + lift;
    out[p + 2] = (sat(cb) + (255 - sat(cb)) * veil) * dim + lift;
    return;
  }
  const nz = Math.sqrt(Math.max(0, 1 - nx * nx - ny * ny));
  // The rim bends what's behind it by Snell's law through the glass's
  // thickness (refractAt); the thick middle magnifies, reading from
  // nearer the spine.
  const tl = Math.hypot(nx, ny);
  const shift =
    tl > 1e-3
      ? (r * look.bend * refractAt(tl, t) - look.magnify * half * m) / tl
      : 0;
  const dx = nx * shift;
  const dy = ny * shift;
  const e = look.disperse;
  let cr = sample(dx * (1 + e), dy * (1 + e), 0);
  let cg = sample(dx, dy, 1);
  let cb = sample(dx * (1 - e), dy * (1 - e), 2);
  // Inside the shoulder, the frosted face (FROST).
  const fk = frost
    ? look.frost *
      smoothstep01(
        SHOULDER.at - SHOULDER.width,
        SHOULDER.at + SHOULDER.width,
        t,
      )
    : 0;
  if (fk > 0 && frost) {
    const fr = frost(dx, dy, 0);
    const fg = frost(dx, dy, 1);
    const fb = frost(dx, dy, 2);
    const fl = 0.2126 * fr + 0.7152 * fg + 0.0722 * fb;
    const f = (c: number) =>
      Math.min(255, Math.max(0, fl + (c - fl) * FROST.sat + FROST.lift * 255));
    cr += (f(fr) - cr) * fk;
    cg += (f(fg) - cg) * fk;
    cb += (f(fb) - cb) * fk;
  }
  if (tn) {
    const s = look.stain[0] + look.stain[1] * t;
    cr *= 1 - s + s * tn[0]!;
    cg *= 1 - s + s * tn[1]!;
    cb *= 1 - s + s * tn[2]!;
  }
  // The rim's light: the photo's, mixed with what the rim bends here,
  // lifted to a light's brightness.
  const top = Math.max(cr, cg, cb, 64);
  const rl = look.rimLocal;
  const rc = [
    lc[0] * (1 - rl) + ((cr * 255) / top) * rl,
    lc[1] * (1 - rl) + ((cg * 255) / top) * rl,
    lc[2] * (1 - rl) + ((cb * 255) / top) * rl,
  ];
  const glare = glareOf(luma);
  const gloom = gloomOf(luma);
  const fres = FRESNEL.face + FRESNEL.edge * Math.pow(Math.max(0, 1 - nz), 1.5);
  const wash = Math.min(
    1,
    (milk + (GLOOM.veil - milk) * gloom * GLOOM.mix) *
      (1 - GLARE.milk * glare) *
      fres *
      (1 + (FROST.wash - 1) * fk),
  );
  const smoke = 1 - GLARE.smoke * glare;
  cr = (cr + (255 - cr) * wash) * smoke;
  cg = (cg + (255 - cg) * wash) * smoke;
  cb = (cb + (255 - cb) * wash) * smoke;
  cr = Math.min(255, cr + (255 - cr) * (GLOOM.lift * gloom));
  cg = Math.min(255, cg + (255 - cg) * (GLOOM.lift * gloom));
  cb = Math.min(255, cb + (255 - cb) * (GLOOM.lift * gloom));

  const facing = nx * L[0] + ny * L[1];
  const edge = Math.pow(1 - nz, look.rimPow);
  const shade =
    1 -
    Math.max(0, -facing) *
      (1 - nz) *
      (look.shade + GLARE.shade * glare) *
      (1 - 0.6 * gloom);
  // The highlight's half vector, light raised a little off the screen.
  const lz = 0.35;
  const ll = Math.hypot(L[0], L[1], lz);
  const hx = L[0] / ll;
  const hy = L[1] / ll;
  const hz = lz / ll + 1;
  const hl = Math.hypot(hx, hy, hz);
  const spec =
    Math.pow(Math.max(0, (nx * hx + ny * hy + nz * hz) / hl), look.specPow) *
      look.spec *
      (1 - t) +
    // The dome's broad gloss on its lit side.
    Math.pow(Math.max(0, (nx * hx + ny * hy + nz * hz) / hl), 14) *
      look.gloss *
      Math.min(1, tl / 0.25);
  const sq = (t - SHOULDER.at) / SHOULDER.width;
  const rim =
    edge *
      (look.rimLit * Math.max(0, facing) +
        look.rimBack * Math.max(0, -facing) +
        look.rimAll) +
    look.shoulder *
      Math.max(0, 1 - sq * sq) ** 2 *
      (0.25 + 0.75 * Math.max(0, tl > 1e-3 ? facing / tl : 0));
  out[p] = cr * shade + rc[0]! * rim + lc[0] * spec;
  out[p + 1] = cg * shade + rc[1]! * rim + lc[1] * spec;
  out[p + 2] = cb * shade + rc[2]! * rim + lc[2] * spec;
}

export function bake(b: Bake): boolean {
  const { look } = b;
  const shape = bakeShape(b, look);
  if (!shape) return false;
  const { W, H, dpr, r, half, geo, aux } = shape;

  // The photo behind, cropped exactly as on screen; frosted glass sees it
  // through a blur, liquid glass nearly sharp.
  const back = document.createElement("canvas");
  back.width = W;
  back.height = H;
  const bx = back.getContext("2d", { willReadFrequently: true })!;
  bx.filter = `blur(${look.blur * dpr}px)`;
  bx.setTransform(
    b.scale * dpr,
    0,
    0,
    b.scale * dpr,
    (b.x - b.left) * dpr,
    (b.y - b.top) * dpr,
  );
  bx.drawImage(b.img, 0, 0);
  let bg: Uint8ClampedArray;
  let fbg: Uint8ClampedArray | null = null;
  try {
    bg = bx.getImageData(0, 0, W, H).data;
    if (look.frost > 0 && !look.matte) {
      // The frosted face's view: the same crop through a heavy blur.
      const fz = document.createElement("canvas");
      fz.width = W;
      fz.height = H;
      const fx = fz.getContext("2d", { willReadFrequently: true })!;
      fx.drawImage(back, 0, 0);
      fx.filter = `blur(${FROST.down * FROST.blur * dpr}px)`;
      fx.drawImage(back, 0, 0);
      fbg = fx.getImageData(0, 0, W, H).data;
    }
  } catch {
    return false;
  }

  // The light, as a direction from the figures towards it.
  const lx = b.x + b.light.u * b.img.naturalWidth * b.scale - b.cx;
  const ly = b.y + b.light.v * b.img.naturalHeight * b.scale - b.cy;
  const ll = Math.hypot(lx, ly) || 1;
  const L: [number, number] = [lx / ll, ly / ll];
  const lc = b.light.rgb;
  const tint = b.tint;
  const tmax = tint ? Math.max(...tint) || 1 : 1;
  const tn = tint ? tint.map((c) => c / tmax) : null;
  // The caustic falls away from the light, a rim's width out.
  const off = Math.round(r * 1.4);
  const cdx = Math.round(L[0] * off);
  const cdy = Math.round(L[1] * off);
  const caustic = tint ?? lc;
  const milk = b.milk * look.milk;

  const out = new ImageData(W, H);
  const o = out.data;
  let x = 0;
  let y = 0;
  const reader =
    (px: Uint8ClampedArray) => (dx: number, dy: number, ch: number) => {
      const rx = (x + dx + 0.5) | 0;
      const ry = (y + dy + 0.5) | 0;
      const clX = rx < 0 ? 0 : rx >= W ? W - 1 : rx;
      const clY = ry < 0 ? 0 : ry >= H ? H - 1 : ry;
      return px[(clY * W + clX) * 4 + ch]!;
    };
  const sample = reader(bg);
  const frost = fbg ? reader(fbg) : undefined;
  for (y = 0; y < H; y++) {
    for (x = 0; x < W; x++) {
      const p = (y * W + x) * 4;
      const a = geo[p + 3]! / 255;
      if (a < 0.004) {
        // Outside: only the caustic, if the glass throws one here.
        const sx2 = x + cdx;
        const sy2 = y + cdy;
        if (sx2 < 0 || sy2 < 0 || sx2 >= W || sy2 >= H) continue;
        const c = (aux[(sy2 * W + sx2) * 4]! / 255) * look.caustic;
        if (c < 0.004) continue;
        o[p] = caustic[0];
        o[p + 1] = caustic[1];
        o[p + 2] = caustic[2];
        o[p + 3] = c * 255;
        continue;
      }
      const lumaVal = b.luma ?? b.glare ?? 0.5;
      shadeGlass(
        geo[p]! / 127.5 - 1,
        geo[p + 1]! / 127.5 - 1,
        geo[p + 2]! / 255,
        aux[p + 2]! / 255,
        r,
        half,
        sample,
        L,
        lc,
        tn,
        milk,
        lumaVal,
        look,
        o,
        p,
        frost,
      );
      o[p + 3] = a * 255;
    }
  }
  // The shadows baked in rather than a CSS filter, which would be redrawn
  // on every frame while the photos swipe; the glass goes on top.
  const glass = document.createElement("canvas");
  glass.width = W;
  glass.height = H;
  glass.getContext("2d")!.putImageData(out, 0, 0);
  b.canvas.width = W;
  b.canvas.height = H;
  const cx = b.canvas.getContext("2d")!;
  const lumaVal = b.luma ?? b.glare ?? 0.5;
  const shadowMul = Math.max(
    0.4,
    1 + GLARE.shadow * glareOf(lumaVal) - 0.4 * gloomOf(lumaVal),
  );
  castShadows(cx, shape.figures, W, H, dpr, look, shadowMul);
  cx.drawImage(glass, 0, 0);
  return true;
}

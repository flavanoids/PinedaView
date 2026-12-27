// SPDX-License-Identifier: Apache-2.0
/**
 * The Photo Clock's glass figures, drawn live with WebGL so they keep
 * bending whatever is behind them while the photos swipe, fade and drift.
 *
 * lib/glass.ts bakes the whole look on the CPU, photo and all: it's a still
 * of the glass over the photo as it sat, so a moving photo slid under glass
 * that didn't move with it, and the next photo's bake swapped in halfway. Here
 * the costly part that doesn't depend on the photo (the figures' outline,
 * bevel, normals and shadows) is baked once a minute (lib/glass.ts
 * bakeShape), and a fragment shader runs the rest of the same recipe each
 * frame against both photos where they are on screen right then: each pixel
 * of glass bends, stains and is lit by the photo actually under it, so the
 * glass's seam travels with the photos' own.
 */

import {
  DOME,
  FIELD_STRIDE,
  GLARE,
  FRESNEL,
  FROST,
  GLOOM,
  MATTE,
  REFRACT,
  REFRACT_NORM,
  SHOULDER,
  iceTileOff,
  type Look,
  type RGB,
  type FlowJob,
  type Shape,
} from "./glass";
import type { FestiveShader } from "./glassFestive";
import { releaseWhenDetached } from "./webgl";

/** The minute's melt, figure by figure: how long each one pours, how long
    after the one to its right it starts (the minutes' last figure first,
    the turn running leftward), and at most how many go separately (more,
    and the leftmost go together). */
export const MELT_MS = 900;
export const STAGGER_MS = 110;
const MAX_GATES = 4;
/** Pixels (of those looked at) a figure must differ by to count as changing. */
const MIN_HITS = 12;
/** How wide (× the strokes' half-width) the bridge of glass that pulls
    between old and new figures reaches, and how much (× the same) every
    changing stroke swells mid-pour so a thin face never breaks apart. */
const NECK = 0.8;
const SWELL = 0.1;
/** The highlight that runs across a pouring figure, at its brightest. */
const SWEEP = 0.28;
/** The sandblasted tooth's tile, device px (a power of two: it repeats). */
const GRAIN_TILE = 128;

/** A damped spring from 0 to 1 (t in its own time, 1 about settled): it
    leaves gently, overshoots by about 7% and settles back, the way a
    poured drop lands and wobbles still. */
export function spring(t: number): number {
  if (t <= 0) return 0;
  const zeta = 0.62;
  const w = 8.5;
  const wd = w * Math.sqrt(1 - zeta * zeta);
  return (
    1 -
    Math.exp(-zeta * w * t) *
      (Math.cos(wd * t) + ((zeta * w) / wd) * Math.sin(wd * t))
  );
}

const smooth = (a: number, b: number, t: number): number => {
  const k = Math.min(1, Math.max(0, (t - a) / (b - a)));
  return k * k * (3 - 2 * k);
};

/** One figure's pour at `t` (0–1 of MELT_MS): how far the new figure has
    grown in (sprung: it overshoots a little, fattening, then settles),
    how far the old has drained away, the swell and bridge between them
    (0 at both ends), how far its shadow and caustic have moved over, and
    how far along the flow (glassField.ts flowField) its strokes are.
    The new figure leads, so mid-pour the two are one body of glass. */
export function pourAt(
  t: number,
  flow = false,
): {
  grow: number;
  drain: number;
  env: number;
  shade: number;
  move: number;
} {
  if (t >= 1) return { grow: 1, drain: 1, env: 0, shade: 1, move: 1 };
  if (t <= 0) return { grow: 0, drain: 0, env: 0, shade: 0, move: 0 };
  if (flow) {
    // With a flow the old figure travels first, along it, and the pour
    // into the new one follows as they meet.
    const drain = smooth(0.3, 0.85, t);
    return {
      grow: spring(Math.max(0, t - 0.25) / 0.65),
      drain,
      env: Math.sin(Math.PI * t),
      shade: drain,
      move: spring(t / 0.7),
    };
  }
  const drain = smooth(0.05, 0.6, t);
  return {
    grow: spring(Math.max(0, t - 0.1) / 0.75),
    drain,
    env: Math.sin(Math.PI * t),
    shade: drain,
    // How far along their flow the strokes have moved (sprung too).
    move: spring(t / 0.75),
  };
}

/** How a melt ran, frame by frame, for the screen to report. */
export interface MeltStats {
  frames: number;
  ms: number;
  fps: number;
  p50: number;
  p95: number;
  worst: number;
  /** Which frame (from 0) was the slowest. */
  worstAt: number;
  gates: number;
  /** How much of the glass the changing figures' rects cover (0–1). */
  share?: number;
  /** The strokes travelled along a flow. */
  flow?: boolean;
}

export function meltStats(stamps: number[], gates: number): MeltStats | null {
  if (stamps.length < 3) return null;
  const gaps = stamps.slice(1).map((s, i) => s - stamps[i]!);
  const sorted = [...gaps].sort((a, b) => a - b);
  const ms = stamps[stamps.length - 1]! - stamps[0]!;
  const at = (q: number) =>
    sorted[Math.min(sorted.length - 1, Math.floor(q * sorted.length))]!;
  const r1 = (v: number) => Math.round(v * 10) / 10;
  return {
    frames: gaps.length,
    ms: Math.round(ms),
    fps: r1((gaps.length * 1000) / ms),
    p50: r1(at(0.5)),
    p95: r1(at(0.95)),
    worst: r1(sorted[sorted.length - 1]!),
    worstAt: gaps.indexOf(Math.max(...gaps)),
    gates,
  };
}

/** One photo slot, as it is on screen this frame. */
export interface SlotView {
  /** 0–1: the slot's opacity, 0 when it has no photo. */
  on: number;
  /** Screen (CSS px, relative to the clock) → the slot's photo texture's
      0–1 coordinates, as a column-major 3×3 affine matrix. */
  toUv: Float32Array;
  /** Unit direction from the figures towards the photo's light. */
  light: [number, number];
  lightRgb: RGB;
  tint: RGB | null;
  /** 0–1: how bright the photo is behind the glass (lib/glass.ts
      Bake.glare). */
  glare: number;
}

export interface Box {
  left: number;
  top: number;
  width: number;
  height: number;
}

const VERT = `
attribute vec2 aCorner;
varying vec2 vUv;
void main() {
  vUv = vec2(aCorner.x * 0.5 + 0.5, 0.5 - aCorner.y * 0.5);
  gl_Position = vec4(aCorner, 0.0, 1.0);
}`;

/** The glass; `festive`, the Christmas pieces, only for the program that
    needs them. */
const fragment = (festive?: FestiveShader): string => `
#define GLARE_MILK ${GLARE.milk.toFixed(3)}
#define GLARE_SMOKE ${GLARE.smoke.toFixed(3)}
#define GLARE_SHADE ${GLARE.shade.toFixed(3)}
#define GLARE_SHADOW ${GLARE.shadow.toFixed(3)}
#define GLOOM_VEIL ${GLOOM.veil.toFixed(3)}
#define GLOOM_MIX ${GLOOM.mix.toFixed(3)}
#define GLOOM_LIFT ${GLOOM.lift.toFixed(3)}
#define FRESNEL_FACE ${FRESNEL.face.toFixed(3)}
#define FRESNEL_EDGE ${FRESNEL.edge.toFixed(3)}
#define FROST_SAT ${FROST.sat.toFixed(3)}
#define FROST_LIFT ${FROST.lift.toFixed(3)}
#define FROST_WASH ${FROST.wash.toFixed(3)}
#define SHOULDER_AT ${SHOULDER.at.toFixed(3)}
#define SHOULDER_W ${SHOULDER.width.toFixed(3)}
#define DOME_POW ${DOME.pow.toFixed(3)}
#define DOME_RIM ${DOME.rimKeep.toFixed(3)}
#define REFRACT_IOR ${REFRACT.ior.toFixed(3)}
#define REFRACT_BASE ${REFRACT.base.toFixed(3)}
#define REFRACT_K ${(REFRACT.peak / REFRACT_NORM).toFixed(5)}
#define NECK ${NECK.toFixed(3)}
#define SWELL ${SWELL.toFixed(3)}
#define SWEEP ${SWEEP.toFixed(3)}
#define MATTE_SAT ${MATTE.saturate.toFixed(3)}
#define MATTE_GLOOM_VEIL ${MATTE.gloomVeil.toFixed(3)}
#define MATTE_GLOOM_MIX ${MATTE.gloomMix.toFixed(3)}
#define MATTE_GLARE ${MATTE.glare.toFixed(3)}
#define MATTE_GRAIN ${MATTE.grain.toFixed(3)}
#define MATTE_EDGE ${MATTE.edge.toFixed(3)}
#define GRAIN_TILE ${GRAIN_TILE.toFixed(1)}
#ifdef GL_FRAGMENT_PRECISION_HIGH
precision highp float;
#else
precision mediump float;
#endif
varying vec2 vUv;
uniform sampler2D uGeo;
uniform sampler2D uAux;
uniform sampler2D uPhoto0;
uniform sampler2D uPhoto1;
uniform vec2 uOrigin;
uniform vec2 uBoxSize;
uniform vec2 uTexel;
uniform float uBend;
uniform float uOff;
uniform float uMilk;
uniform mat3 uM0;
uniform mat3 uM1;
uniform float uOn0;
uniform float uOn1;
uniform vec2 uL0;
uniform vec2 uL1;
uniform vec3 uLc0;
uniform vec3 uLc1;
uniform vec3 uT0;
uniform vec3 uT1;
uniform float uH0;
uniform float uH1;
uniform vec3 uC0;
uniform vec3 uC1;
uniform float uG0;
uniform float uG1;
// The look (lib/glass.ts Look): rim lit, back, all, power; spec, power;
// stain at the rim, inside; disperse, shade, caustic.
uniform vec4 uRim;
uniform vec2 uSpec;
uniform vec2 uStain;
uniform vec3 uMisc;
// The share of the shape's width and height on screen (1: all of it).
// Less, and each half is read from the shape's own end, the middle left
// out: a slab baked once at its widest and tallest draws at any smaller
// size, its straight sides being the same all the way along.
uniform vec2 uSlice;
// The lens beyond the rim (lib/glass.ts Look dome, magnify, gloss): the
// magnifying's reach (CSS px), the dome and its gloss.
uniform float uMagPx;
uniform float uDome;
uniform float uGloss;
// glass.ts Look
uniform float uRimLocal;
uniform float uFrost;
uniform float uShoulder;
// glass.ts FROST
uniform sampler2D uFrost0;
uniform sampler2D uFrost1;
// A melt (WebGL2 only): the old and new figures' distance fields with
// their slope (device px; lib/glassField.ts packField) and the old shape's
// aux; the new box's 0–1 → the old's. Up to four changing figures pour
// each on its own clock: their rects (0–1, a rect inside out is none) and
// feather, and for each how far the new has grown in, the old drained
// away, the swell, the time (0–1) and how far the shadow has moved over;
// how deep the old must drain to be gone (device px). The rim's width and
// the strokes' half-width, device px; the contact shadow (drop, blur,
// device px, alpha).
uniform sampler2D uField;
uniform sampler2D uFieldOld;
uniform sampler2D uAuxOld;
uniform float uMelt;
uniform vec4 uOldXf;
uniform vec4 uGates[4];
uniform vec2 uFeather;
uniform vec4 uGrow;
uniform vec4 uDrain;
uniform vec4 uEnv;
uniform vec4 uTime;
uniform vec4 uShadeK;
uniform float uShadeAll;
uniform float uErase;
uniform float uRimPx;
uniform float uHalf;
uniform vec3 uContact;
// Sandblasted (lib/glass.ts Look.matte), and its tooth: a tiling grain (r)
// and which way each grain scatters (g, b).
uniform float uMatte;
uniform sampler2D uGrain;
// Mid-melt, the glass as it stands with the new figures, drawn once
// (lib/glassDigits.ts draw): beyond the changing figures it's read back
// as it is rather than worked out again every frame.
uniform sampler2D uCache;
uniform float uCacheOn;
// And where shading every pixel is too dear (the lite tier), the pouring
// figures shaded at a lower resolution first (pass 1, into uLow), then
// laid over the cache (pass 2). 0: one pass.
uniform sampler2D uLow;
uniform float uPass;
// The melt's flow (lib/glassField.ts flowField; device px, in the new
// shape), when there is one, and how far along it each figure is: the old
// strokes move forward along it and the new ones come from it back, so the
// two meet mid-turn and the strokes travel rather than only pour.
uniform sampler2D uFlow;
uniform float uFlowOn;
uniform vec4 uMove;

float slice(float t, float s) {
  t *= s;
  return t > s * 0.5 ? t + 1.0 - s : t;
}

vec2 at(vec2 uv) {
  return vec2(slice(uv.x, uSlice.x), slice(uv.y, uSlice.y));
}

float inside(vec2 uv) {
  return step(0.0, uv.x) * step(uv.x, 1.0) * step(0.0, uv.y) * step(uv.y, 1.0);
}

// How much of each slot shows at p (slot 1 is drawn over slot 0).
vec2 weights(vec2 p, out vec2 a, out vec2 b) {
  a = (uM0 * vec3(p, 1.0)).xy;
  b = (uM1 * vec3(p, 1.0)).xy;
  float w1 = inside(b) * uOn1;
  return vec2(inside(a) * uOn0 * (1.0 - w1), w1);
}

vec2 oldUv(vec2 uv) {
  return uv * uOldXf.xy + uOldXf.zw;
}

// How much of a changing figure's rect this pixel is in.
float gateW(vec4 g) {
  vec2 gi = smoothstep(g.xy - uFeather, g.xy, vUv)
          * (1.0 - smoothstep(g.zw, g.zw + uFeather, vUv));
  return gi.x * gi.y;
}

${festive?.head ?? ""}

// glassField.ts rimSlope()
float rimSlope(float u) {
  float q = 1.0 - clamp(u, 0.0, 1.0);
  float q4 = q * q * q * q;
  float s = q * q * q / pow(max(1e-6, 1.0 - q4), 0.75);
  return s / sqrt(1.0 + s * s);
}

// glassField.ts refractAt()
float refractAt(float tl, float t) {
  float s = clamp(tl, 0.0, 1.0);
  float c = sqrt(1.0 - s * s);
  float st = s / REFRACT_IOR;
  float ct = sqrt(1.0 - st * st);
  float turn = (s * ct - c * st) / max(1e-4, c * ct + s * st);
  float q = 1.0 - clamp(t, 0.0, 1.0);
  float h = pow(max(0.0, 1.0 - q * q * q * q), 0.25);
  return turn * (REFRACT_BASE + h) * REFRACT_K;
}

// lib/glass.ts tiltAt(), for strokes hd deep at their spine.
float tiltAt(float sd, float hd) {
  float rim = rimSlope(sd / uRimPx);
  if (uDome <= 0.0) return rim;
  float body = pow(1.0 - clamp(sd / hd, 0.0, 1.0), DOME_POW) * uDome;
  return 1.0 - (1.0 - rim * DOME_RIM) * (1.0 - body);
}

void main() {
  if (uCacheOn > 0.5) {
    float wq = max(max(gateW(uGates[0]), gateW(uGates[1])),
                   max(gateW(uGates[2]), gateW(uGates[3])));
    if (uPass > 1.5) {
      // Well inside a rect, the low pass (its every neighbour shaded);
      // towards the edge, where the two agree, the cache.
      gl_FragColor = wq < 0.02
        ? texture2D(uCache, gl_FragCoord.xy * uTexel)
        : texture2D(uLow, gl_FragCoord.xy * uTexel);
      return;
    }
    if (uPass > 0.5 ? wq <= 0.0 : wq < 0.001) {
      gl_FragColor = uPass > 0.5
        ? vec4(0.0)
        : texture2D(uCache, gl_FragCoord.xy * uTexel);
      return;
    }
  }
  vec2 p = uOrigin + vUv * uBoxSize;
  vec2 uv = at(vUv);
  vec4 g = texture2D(uGeo, uv);
  vec4 x = texture2D(uAux, uv);
  float a = g.a;

  // The light, stain and caustic of the photo under this pixel.
  vec2 pa;
  vec2 pb;
  vec2 w = weights(p, pa, pb);
  float k = w.x + w.y > 0.001 ? w.y / (w.x + w.y) : uOn1;
  vec2 L = normalize(mix(uL0, uL1, k) + vec2(1e-5, 0.0));
  vec3 lc = mix(uLc0, uLc1, k);
  vec3 tn = mix(uT0, uT1, k);
  float has = mix(uH0, uH1, k);
  float luma = mix(uG0, uG1, k);
  float glare = clamp((luma - 0.45) / 0.35, 0.0, 1.0);
  glare = glare * glare * (3.0 - 2.0 * glare);
  float gloom = clamp((0.45 - luma) / 0.35, 0.0, 1.0);
  gloom = gloom * gloom * (3.0 - 2.0 * gloom);

  // The glass here: coverage, the outward slope, how far in across the
  // rim, how far from the spine, and its shadow and caustic. Baked, or
  // mid-melt, built from the two fields.
  vec2 n = g.xy * 2.0 - 1.0;
  float t = g.z;
  float m = x.b;
  float shadow = x.g;
  vec2 co = L * uOff * uTexel;
  float caus = texture2D(uAux, uv + co).r;
  float swell = 0.0;
  float sweep = 0.0;
  // Lens strength: thickens in / thins out mid-pour.
  float lensK = 1.0;
  if (uMelt > 0.5) {
    // Which changing figure this is (only they move; the rest stay put),
    // and how far its own pour has got.
    vec4 wv = vec4(gateW(uGates[0]), gateW(uGates[1]),
                   gateW(uGates[2]), gateW(uGates[3]));
    float wmax = max(max(wv.x, wv.y), max(wv.z, wv.w));
    float ws = dot(wv, vec4(1.0));
    vec4 wn = ws > 1e-4 ? wv / ws : vec4(0.0);
    float grow = dot(wn, uGrow);
    float drain = dot(wn, uDrain);
    float env = dot(wn, uEnv);
    vec2 fl = uFlowOn > 0.5 ? texture2D(uFlow, vUv).rg * uTexel * wmax : vec2(0.0);
    float mv = dot(wn, uMove);
    vec2 ou = oldUv(vUv + fl * mv);
    vec4 fa = texture2D(uFieldOld, ou);
    vec4 fb = texture2D(uField, vUv - fl * (1.0 - mv));
    // The old figure drains (its distance lowered until none of it is
    // left above the outline) while the new one pours in from its spines
    // (raised from below), and where they meet the two join as one drop
    // does another: a smooth union whose bridge reaches NECK × the
    // strokes' half-width mid-pour. Its slope is the two slopes in the
    // same proportion, so the lens never needs the blend sampled again.
    float ga = fa.r - uErase * drain;
    float gb = fb.r - uErase * (1.0 - grow);
    float rb = max(1.0, NECK * uHalf) * env + 1e-3;
    float h = clamp(0.5 + 0.5 * (ga - gb) / rb, 0.0, 1.0);
    float up = SWELL * uHalf * env;
    float sdm = mix(gb, ga, h) + rb * h * (1.0 - h) + up;
    // How deep the spine is now, for the dome to top out on it.
    float hm = max(uHalf * 0.35,
                   uHalf - uErase * mix(1.0 - grow, drain, h) + up);
    float sd = mix(fb.r, sdm, wmax);
    vec2 gr = mix(fb.gb, mix(fb.gb, fa.gb, h), wmax);
    float hf = mix(uHalf, hm, wmax);
    vec2 gn = gr / max(length(gr), 1e-5);
    a = clamp(sd + 0.5, 0.0, 1.0);
    n = -gn * tiltAt(sd, hf);
    t = clamp(sd / uRimPx, 0.0, 1.0);
    m = sd > -0.5 ? clamp((hf - sd) / hf, 0.0, 1.0) : 0.0;
    swell = env * wmax;
    lensK = mix(1.0, mix(0.35 + 0.65 * grow, 1.0 - 0.65 * drain, h), wmax);
    // Shadows and caustic: the soft shadow moves over with each figure's
    // own pour; the contact shadow and the caustic are read off the live
    // surface itself (its distance a step away, from its slope), so they
    // hug the glass as it flows.
    // (Beyond the figures' rects, where a soft shadow reaches further than
    // they do, it moves over with the turn as a whole.)
    float shk = mix(uShadeAll, dot(wn, uShadeK), wmax);
    float soft = mix(texture2D(uAuxOld, ou).g, x.g, shk);
    float contact = uContact.z
                  * smoothstep(-uContact.y, uContact.y, sd - gn.y * uContact.x);
    shadow = max(soft, contact * wmax);
    float cb = max(2.0, floor(uRimPx * 0.6 + 0.5)) * 1.3;
    float live = smoothstep(-cb, cb, sd + dot(gn, L * uOff));
    caus = mix(mix(texture2D(uAuxOld, ou + co).r, caus, shk), live, wmax);
    // A highlight runs across the figure as it pours, the light catching
    // the moving surface.
    vec4 gq = wn.x * uGates[0] + wn.y * uGates[1] + wn.z * uGates[2] + wn.w * uGates[3];
    vec2 q = (vUv - gq.xy) / max(gq.zw - gq.xy, vec2(1e-3));
    float c = mix(-0.25, 1.25, dot(wn, uTime));
    float dg = (q.x * 0.75 + q.y * 0.25 - c) / 0.14;
    sweep = SWEEP * env * wmax * exp(-dg * dg);
  }

  vec4 col;
  if (a < 0.004) {
    // Outside: only the caustic the glass throws away from the light.
    float c = caus * uMisc.z;
    col = vec4(mix(uC0, uC1, k) * c, c);
  } else if (uMatte > 0.5) {
    // Sandblasted, the same steps as lib/glass.ts shadeGlass(): matte and
    // even to the edge, no lens and no shine. Each grain sees the blurred
    // photo a pixel to one side; the colour comes back a little before a
    // white veil, lighter over a dark photo; a fine tooth, and the cut
    // edge a hair lighter.
    vec4 gr = texture2D(uGrain, gl_FragCoord.xy / GRAIN_TILE);
    vec2 qa;
    vec2 qb;
    vec2 wq = weights(p + gr.gb * 2.0 - 1.0, qa, qb);
    vec3 c = vec3(0.0);
    if (wq.x > 0.0) c += texture2D(uPhoto0, qa).rgb * wq.x;
    if (wq.y > 0.0) c += texture2D(uPhoto1, qb).rgb * wq.y;
    float s = has * (uStain.x + uStain.y);
    c *= 1.0 - s + s * tn;
    float lum = dot(c, vec3(0.2126, 0.7152, 0.0722));
    c = clamp(mix(vec3(lum), c, MATTE_SAT), 0.0, 1.0);
    float veil = uMilk + (MATTE_GLOOM_VEIL - uMilk) * gloom * MATTE_GLOOM_MIX;
    c = mix(c, vec3(1.0), veil) * (1.0 - MATTE_GLARE * glare);
    c += (gr.r - 0.5) * MATTE_GRAIN + (1.0 - smoothstep(0.0, 0.5, t)) * MATTE_EDGE;
    col = vec4(clamp(c, 0.0, 1.0) * a, a);
  } else {
    // The same steps as lib/glass.ts shadeGlass().
    float nz = sqrt(max(0.0, 1.0 - dot(n, n)));
    // The rim reaches outward for what it shows, red a touch further and
    // blue a touch short; the thick middle magnifies, reading from nearer
    // the spine. One lookup of where that lands in each photo (the
    // matrices are affine, so the spread maps through their linear part),
    // and a photo is only read where it shows.
    float tl = length(n);
    vec2 d = tl > 0.001
      ? n / tl * (uBend * refractAt(tl, t) * (1.0 + 0.6 * swell) * lensK
                  - uMagPx * m)
      : vec2(0.0);
${festive?.bend ?? ""}
    // Moving glass splits the colours a little more.
    float split = uMisc.x * (1.0 + 1.5 * swell);
    vec2 qa;
    vec2 qb;
    vec2 wq = weights(p + d, qa, qb);
    // The pour's half-res pass (uPass 1) moves too fast for the colour
    // split to show: one read, not three.
    vec3 c = vec3(0.0);
    if (uPass > 0.5) {
      if (wq.x > 0.0) c += texture2D(uPhoto0, qa).rgb * wq.x;
      if (wq.y > 0.0) c += texture2D(uPhoto1, qb).rgb * wq.y;
    } else {
      if (wq.x > 0.0) {
        vec2 e = mat2(uM0[0].xy, uM0[1].xy) * d * split;
        c += vec3(texture2D(uPhoto0, qa + e).r, texture2D(uPhoto0, qa).g,
                  texture2D(uPhoto0, qa - e).b) * wq.x;
      }
      if (wq.y > 0.0) {
        vec2 e = mat2(uM1[0].xy, uM1[1].xy) * d * split;
        c += vec3(texture2D(uPhoto1, qb + e).r, texture2D(uPhoto1, qb).g,
                  texture2D(uPhoto1, qb - e).b) * wq.y;
      }
    }
    // Frosted face inside the shoulder (FROST).
    float fk = uFrost * smoothstep(SHOULDER_AT - SHOULDER_W,
                                   SHOULDER_AT + SHOULDER_W, t);
    if (fk > 0.0) {
      vec3 f = vec3(0.0);
      if (wq.x > 0.0) f += texture2D(uFrost0, qa).rgb * wq.x;
      if (wq.y > 0.0) f += texture2D(uFrost1, qb).rgb * wq.y;
      float fl = dot(f, vec3(0.2126, 0.7152, 0.0722));
      f = clamp(mix(vec3(fl), f, FROST_SAT) + FROST_LIFT, 0.0, 1.0);
      c = mix(c, f, fk);
    }
    float s = has * (uStain.x + uStain.y * t);
    c *= 1.0 - s + s * tn;
${festive?.stain ?? ""}
    // Rim light, partly the photo's colour here.
    vec3 rc = mix(lc, c / max(max(c.r, c.g), max(c.b, 0.25)), uRimLocal);
    // Over a bright photo, white glass vanishes: less milk, and smoke.
    // Over a dark photo, white glass is luminous and visible: milk boost & ambient lift.
    // More of it as the face turns from the eye (Fresnel).
    float fe = max(0.0, 1.0 - nz);
    float fres = FRESNEL_FACE + FRESNEL_EDGE * fe * sqrt(fe);
    float wash = min(1.0, (uMilk + (GLOOM_VEIL - uMilk) * gloom * GLOOM_MIX)
                          * (1.0 - GLARE_MILK * glare) * fres
                          * mix(1.0, FROST_WASH, fk));
    float smoke = 1.0 - GLARE_SMOKE * glare;
    c = (c + (1.0 - c) * wash) * smoke;
    c = min(vec3(1.0), c + (1.0 - c) * (GLOOM_LIFT * gloom));

    float facing = dot(n, L);
    float edge = pow(1.0 - nz, uRim.w);
    float shade = 1.0 - max(0.0, -facing) * (1.0 - nz)
                      * (uMisc.y + GLARE_SHADE * glare) * (1.0 - 0.6 * gloom);
    vec3 H3 = normalize(normalize(vec3(L, 0.35)) + vec3(0.0, 0.0, 1.0));
    float ndh = max(0.0, dot(vec3(n, nz), H3));
    float spec = pow(ndh, uSpec.y) * uSpec.x * (1.0 - t)
               + pow(ndh, 14.0) * uGloss * min(1.0, tl / 0.25);
    float rim = edge * (uRim.x * max(0.0, facing)
                      + uRim.y * max(0.0, -facing)
                      + uRim.z);
    // The shoulder: a lit line where the bevel meets the face.
    float sq = (t - SHOULDER_AT) / SHOULDER_W;
    float side = tl > 0.001 ? dot(n / tl, L) : 0.0;
    float sb = max(0.0, 1.0 - sq * sq);
    rim += uShoulder * sb * sb * (0.25 + 0.75 * max(0.0, side));
    float glow = spec + sweep * (0.25 + 0.75 * min(1.0, tl / 0.3));
    c = min(c * shade + rc * rim + lc * glow, 1.0);
${festive?.mirror ?? ""}
    col = vec4(c * a, a);
  }
${festive?.snow ?? ""}
  // The shadows lie under it all.
  float sh = min(1.0, shadow * (1.0 + GLARE_SHADOW * glare) * (1.0 - 0.4 * gloom));
  gl_FragColor = col + vec4(0.0, 0.0, 0.0, sh) * (1.0 - col.a);
}`;

const UNIFORMS = [
  "uGeo",
  "uAux",
  "uRimLocal",
  "uFrost",
  "uShoulder",
  "uFrost0",
  "uFrost1",
  "uPhoto0",
  "uPhoto1",
  "uOrigin",
  "uBoxSize",
  "uTexel",
  "uBend",
  "uOff",
  "uMilk",
  "uM0",
  "uM1",
  "uOn0",
  "uOn1",
  "uL0",
  "uL1",
  "uLc0",
  "uLc1",
  "uT0",
  "uT1",
  "uH0",
  "uH1",
  "uC0",
  "uC1",
  "uG0",
  "uG1",
  "uRim",
  "uSpec",
  "uStain",
  "uMisc",
  "uSlice",
  "uMagPx",
  "uDome",
  "uGloss",
  "uField",
  "uFieldOld",
  "uAuxOld",
  "uMelt",
  "uOldXf",
  "uGates",
  "uFeather",
  "uGrow",
  "uDrain",
  "uEnv",
  "uTime",
  "uShadeK",
  "uShadeAll",
  "uErase",
  "uRimPx",
  "uHalf",
  "uContact",
  "uMatte",
  "uGrain",
  "uCache",
  "uCacheOn",
  "uLow",
  "uPass",
  "uFlow",
  "uFlowOn",
  "uMove",
  "uDpr",
  "uFestive",
  "uSnow",
  "uIce",
  "uMirror",
  "uMirrorOn",
  "uStage",
] as const;

/** Texture units: the shape's geo and aux, the two photos, then for a
    melt the new and old figures' fields and the old shape's aux. */
const FIELD = 4;
const FIELD_OLD = 5;
const AUX_OLD = 6;
const GRAIN = 7;
/** WebGL2 only (a melt): the glass as it stands, for the melt's frames to
    read back beyond the changing figures; and a unit to upload the next
    minute's shape on ahead of time. */
const CACHE = 8;
const STAGE = 9;
const LOW = 10;
const FLOW = 11;
/** The photos' frosted copies (FROST), where the GPU has the units. */
const FROST0 = 12;
/** The festive program's: the ice's grain (lib/iceTile.ts), and the string
    lights the glass mirrors. */
const ICE = 14;
const MIRROR = 15;
const ICE_TILE = 512;

type Locations = Record<string, WebGLUniformLocation | null>;
interface Program {
  prog: WebGLProgram;
  loc: Locations;
}

/** The tooth: fine grain, and a smoother bump whose slope says which way
    each grain scatters. Seeded, so every screen and minute has the same. */
function grainTile(): Uint8Array {
  const N = GRAIN_TILE;
  let seed = 0x9e3779b9;
  const rnd = (): number => {
    seed = (seed + 0x6d2b79f5) | 0;
    let t = Math.imul(seed ^ (seed >>> 15), 1 | seed);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
  const white = Float32Array.from({ length: N * N }, rnd);
  const at = (x: number, y: number): number =>
    white[((y + N) % N) * N + ((x + N) % N)]!;
  const blur =
    (r: number) =>
    (x: number, y: number): number => {
      let s = 0;
      for (let dy = -r; dy <= r; dy++)
        for (let dx = -r; dx <= r; dx++) s += at(x + dx, y + dy);
      return s / (2 * r + 1) ** 2;
    };
  const fine = blur(1);
  const bump = blur(2);
  const out = new Uint8Array(N * N * 4);
  const clamp = (v: number): number => Math.min(255, Math.max(0, v));
  for (let y = 0; y < N; y++) {
    for (let x = 0; x < N; x++) {
      const i = (y * N + x) * 4;
      // A 3×3 mean of uniform noise spans about ±0.29 round 0.5.
      out[i] = clamp(128 + (fine(x, y) - 0.5) * 440);
      out[i + 1] = clamp(128 + (bump(x + 1, y) - bump(x - 1, y)) * 1500);
      out[i + 2] = clamp(128 + (bump(x, y + 1) - bump(x, y - 1)) * 1500);
      out[i + 3] = 255;
    }
  }
  return out;
}

/** The photo as slot `i` shows it (object-fit cover at `pos`, in a
    `width`×`height` box), blurred like the glass sees it, as a canvas
    `res` times the box's size. */
export function coverCrop(
  img: HTMLImageElement,
  width: number,
  height: number,
  pos: [number, number],
  blur: number,
  res: number,
): HTMLCanvasElement {
  const c = document.createElement("canvas");
  c.width = Math.max(1, Math.round(width * res));
  c.height = Math.max(1, Math.round(height * res));
  const ctx = c.getContext("2d");
  if (!ctx) return c;
  const scale = Math.max(width / img.naturalWidth, height / img.naturalHeight);
  const x = (width - img.naturalWidth * scale) * pos[0];
  const y = (height - img.naturalHeight * scale) * pos[1];
  ctx.filter = `blur(${blur * res}px)`;
  ctx.setTransform(scale * res, 0, 0, scale * res, x * res, y * res);
  ctx.drawImage(img, 0, 0);
  return c;
}

/** A photo as the frosted face sees it (lib/glass.ts FROST): 1/down the
    size, blurred; its colour, not its alpha, is what's read. Null for a
    source a canvas can't draw. */
function frostOf(source: TexImageSource): HTMLCanvasElement | null {
  const w = (source as { width?: number }).width ?? 0;
  const h = (source as { height?: number }).height ?? 0;
  if (!w || !h) return null;
  const c = document.createElement("canvas");
  c.width = Math.max(4, Math.round(w / FROST.down));
  c.height = Math.max(4, Math.round(h / FROST.down));
  const x = c.getContext("2d");
  if (!x) return null;
  try {
    // Blurred twice over: first as it is, then with its own edges drawn
    // in under the blur, so the edges don't fade to clear.
    x.drawImage(source as CanvasImageSource, 0, 0, c.width, c.height);
    x.filter = `blur(${FROST.blur}px)`;
    x.drawImage(c, 0, 0);
  } catch {
    return null;
  }
  return c;
}

export class GlassDigits {
  private gl: WebGLRenderingContext;
  /** WebGL2, which can sample a float field smoothly: the figures melt
      from one minute into the next. Without it they crossfade. */
  private gl2: WebGL2RenderingContext | null;
  private prog: WebGLProgram;
  private loc: Locations = {};
  /** The plain glass, and the one with lib/glassFestive.ts compiled in,
      made the first time it's asked for; null if this GPU can't. */
  private plain: Program;
  private festive: Program | null | undefined;
  private disposed = false;
  private iceTex: WebGLTexture | null = null;
  private mirrorTex: WebGLTexture | null = null;
  /** The clock's size, CSS px, while there are lights to mirror. */
  private stageSize: [number, number] | null = null;
  /** Called when something it was waiting for (the ice) has come. */
  onChanged: (() => void) | null = null;
  /** One per texture unit (see FIELD), each bound to its unit; a melt
      swaps the old shape's into the old units. */
  private tex: WebGLTexture[];
  private shape: Shape | null = null;
  private melt: {
    start: number;
    xf: [number, number, number, number];
    /** The changing figures' rects (0–1), in the order they pour. */
    gates: [number, number, number, number][];
    feather: [number, number];
    erase: number;
    /** When each frame of it was drawn. */
    stamps: number[];
    /** It has a flow (FLOW holds it). */
    flow: boolean;
  } | null = null;
  /** Told how each melt ran, once it has. */
  onMelted: ((s: MeltStats) => void) | null = null;
  /** The next minute's shape, uploaded ahead (stage()): its geo, aux and
      field textures, swapped in when it's set rather than uploaded then,
      which on the Pi held up the turn's first frame. And the textures the
      next one will be uploaded to. */
  private staged: {
    shape: Shape;
    tex: [WebGLTexture, WebGLTexture, WebGLTexture];
    /** Which figures change from `from` (the shape on screen when staged)
        when laid in the same box, worked out then rather than at the turn. */
    from: Shape | null;
    found: ReturnType<typeof changedFigures>;
    /** Its flow from `from`, once the worker has it (setFlow). */
    flow: WebGLTexture | null;
  } | null = null;
  /** The melt's flow texture (FLOW). */
  private flowTex: WebGLTexture | null = null;
  /** The photos' frosted copies (FROST0, FROST0 + 1); null where the
      GPU has too few texture units, and the face is then clear. */
  private frostTex: [WebGLTexture, WebGLTexture] | null = null;
  private spare: [WebGLTexture, WebGLTexture, WebGLTexture] | null = null;
  /** The share of full resolution the pouring figures are shaded at
      mid-melt (1, all of it; the Pi's lite tier sets 0.5). */
  meltScale = 1;
  /** The low pass's target (LOW). */
  private low: {
    fbo: WebGLFramebuffer;
    tex: WebGLTexture;
    W: number;
    H: number;
  } | null = null;
  /** The melt's cache of the still glass (CACHE), what it was drawn for. */
  private cache: {
    fbo: WebGLFramebuffer;
    tex: WebGLTexture;
    W: number;
    H: number;
    key: string;
    /** The shape it was drawn for. */
    for: Shape | null;
  } | null = null;

  /** null when the browser has no WebGL; the caller bakes on the CPU. */
  static create(canvas: HTMLCanvasElement): GlassDigits | null {
    const opts: WebGLContextAttributes = {
      premultipliedAlpha: true,
      antialias: false,
      alpha: true,
      depth: false,
      stencil: false,
    };
    const gl =
      canvas.getContext("webgl2", opts) ?? canvas.getContext("webgl", opts);
    if (!gl) return null;
    try {
      return new GlassDigits(gl);
    } catch {
      return null;
    }
  }

  private constructor(gl: WebGLRenderingContext | WebGL2RenderingContext) {
    this.gl = gl;
    this.gl2 =
      typeof WebGL2RenderingContext !== "undefined" &&
      gl instanceof WebGL2RenderingContext
        ? gl
        : null;
    this.plain = this.link(fragment());
    this.prog = this.plain.prog;
    this.loc = this.plain.loc;
    gl.useProgram(this.prog);

    const buf = gl.createBuffer();
    gl.bindBuffer(gl.ARRAY_BUFFER, buf);
    gl.bufferData(
      gl.ARRAY_BUFFER,
      new Float32Array([-1, -1, 1, -1, -1, 1, 1, 1]),
      gl.STATIC_DRAW,
    );
    gl.enableVertexAttribArray(0);
    gl.vertexAttribPointer(0, 2, gl.FLOAT, false, 0, 0);

    this.tex = [0, 1, 2, 3, FIELD, FIELD_OLD, AUX_OLD, GRAIN].map((unit) => {
      const t = gl.createTexture();
      gl.activeTexture(gl.TEXTURE0 + unit);
      gl.bindTexture(gl.TEXTURE_2D, t);
      // The shape is sampled texel for texel; the photos and the fields
      // smoothly.
      const smooth =
        unit === 2 || unit === 3 || unit === FIELD || unit === FIELD_OLD;
      const filter = smooth ? gl.LINEAR : gl.NEAREST;
      gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, filter);
      gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MAG_FILTER, filter);
      const wrap = unit === GRAIN ? gl.REPEAT : gl.CLAMP_TO_EDGE;
      gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_S, wrap);
      gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_T, wrap);
      const gl2 = this.gl2;
      if (gl2 && (unit === FIELD || unit === FIELD_OLD))
        gl2.texImage2D(
          gl2.TEXTURE_2D,
          0,
          gl2.RGBA16F,
          1,
          1,
          0,
          gl2.RGBA,
          gl2.HALF_FLOAT,
          new Uint16Array(FIELD_STRIDE),
        );
      else
        gl.texImage2D(
          gl.TEXTURE_2D,
          0,
          gl.RGBA,
          1,
          1,
          0,
          gl.RGBA,
          gl.UNSIGNED_BYTE,
          new Uint8Array([0, 0, 0, 0]),
        );
      return t;
    });
    gl.activeTexture(gl.TEXTURE0 + GRAIN);
    gl.texImage2D(
      gl.TEXTURE_2D,
      0,
      gl.RGBA,
      GRAIN_TILE,
      GRAIN_TILE,
      0,
      gl.RGBA,
      gl.UNSIGNED_BYTE,
      grainTile(),
    );
    if ((gl.getParameter(gl.MAX_TEXTURE_IMAGE_UNITS) as number) >= FROST0 + 2) {
      this.frostTex = [0, 1].map((i) => {
        const t = gl.createTexture();
        gl.activeTexture(gl.TEXTURE0 + FROST0 + i);
        gl.bindTexture(gl.TEXTURE_2D, t);
        gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.LINEAR);
        gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MAG_FILTER, gl.LINEAR);
        gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE);
        gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE);
        gl.texImage2D(
          gl.TEXTURE_2D,
          0,
          gl.RGBA,
          1,
          1,
          0,
          gl.RGBA,
          gl.UNSIGNED_BYTE,
          new Uint8Array([0, 0, 0, 0]),
        );
        return t;
      }) as [WebGLTexture, WebGLTexture];
    }
    this.plug();
    gl.disable(gl.BLEND);
  }

  private link(frag: string): Program {
    const gl = this.gl;
    const compile = (type: number, src: string): WebGLShader => {
      const s = gl.createShader(type)!;
      gl.shaderSource(s, src);
      gl.compileShader(s);
      if (!gl.getShaderParameter(s, gl.COMPILE_STATUS))
        throw new Error(gl.getShaderInfoLog(s) ?? "shader");
      return s;
    };
    const prog = gl.createProgram();
    gl.attachShader(prog, compile(gl.VERTEX_SHADER, VERT));
    gl.attachShader(prog, compile(gl.FRAGMENT_SHADER, frag));
    // One buffer of corners serves both programs.
    gl.bindAttribLocation(prog, 0, "aCorner");
    gl.linkProgram(prog);
    if (!gl.getProgramParameter(prog, gl.LINK_STATUS))
      throw new Error(gl.getProgramInfoLog(prog) ?? "link");
    const loc: Locations = {};
    for (const name of UNIFORMS) loc[name] = gl.getUniformLocation(prog, name);
    return { prog, loc };
  }

  /** Tell the program in use which unit each texture is on. */
  private plug(): void {
    const gl = this.gl;
    // Too few units: the face reads the photos themselves (uFrost is 0).
    const frost = this.frostTex ? FROST0 : 2;
    for (const [name, unit] of [
      ["uGeo", 0],
      ["uAux", 1],
      ["uPhoto0", 2],
      ["uPhoto1", 3],
      ["uField", FIELD],
      ["uFieldOld", FIELD_OLD],
      ["uAuxOld", AUX_OLD],
      ["uGrain", GRAIN],
      ["uFrost0", frost],
      ["uFrost1", frost + 1],
    ] as const)
      gl.uniform1i(this.loc[name] ?? null, unit);
    if (!this.gl2) return;
    gl.uniform1i(this.loc.uCache ?? null, CACHE);
    gl.uniform1i(this.loc.uLow ?? null, LOW);
    gl.uniform1i(this.loc.uFlow ?? null, FLOW);
  }

  /** Put on the program `look` needs: the festive one for Christmas glass
      or lights to mirror, else the plain one. */
  private wear(look: Look): void {
    const wanted = look.festive !== "none" || this.stageSize !== null;
    if (wanted && this.festive === undefined) this.loadFestive();
    const next = (wanted ? this.festive : null) ?? this.plain;
    if (next.prog === this.prog) return;
    this.prog = next.prog;
    this.loc = next.loc;
    if (this.cache) this.cache.key = "";
  }

  /** Fetch and build the festive program; the plain one serves until then,
      and for good on a GPU that can't. */
  private loadFestive(): void {
    this.festive = null;
    const gl = this.gl;
    if (
      !this.gl2 ||
      (gl.getParameter(gl.MAX_TEXTURE_IMAGE_UNITS) as number) <= MIRROR
    )
      return;
    void import("./glassFestive").then(
      ({ FESTIVE }) => {
        if (this.disposed) return;
        this.festive = this.makeFestive(FESTIVE);
        if (this.festive) this.onChanged?.();
      },
      () => {
        // Not fetched (the server's away): asked for again next time.
        this.festive = undefined;
      },
    );
  }

  private makeFestive(shader: FestiveShader): Program | null {
    const gl = this.gl;
    try {
      const made = this.link(fragment(shader));
      const was = { prog: this.prog, loc: this.loc };
      this.loc = made.loc;
      gl.useProgram(made.prog);
      this.plug();
      gl.uniform1i(made.loc.uIce ?? null, ICE);
      gl.uniform1i(made.loc.uMirror ?? null, MIRROR);
      this.loc = was.loc;
      gl.useProgram(was.prog);
      this.iceTex = this.extra(ICE, gl.REPEAT, [128, 128, 0, 0]);
      this.mirrorTex ??= this.extra(MIRROR, gl.CLAMP_TO_EDGE, [0, 0, 0, 255]);
      return made;
    } catch {
      return null;
    }
  }

  /** A one-pixel texture of `rgba` on `unit`, to fill in later. */
  private extra(unit: number, wrap: number, rgba: number[]): WebGLTexture {
    const gl = this.gl;
    const t = gl.createTexture();
    gl.activeTexture(gl.TEXTURE0 + unit);
    gl.bindTexture(gl.TEXTURE_2D, t);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.LINEAR);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MAG_FILTER, gl.LINEAR);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_S, wrap);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_T, wrap);
    gl.texImage2D(
      gl.TEXTURE_2D,
      0,
      gl.RGBA,
      1,
      1,
      0,
      gl.RGBA,
      gl.UNSIGNED_BYTE,
      new Uint8Array(rgba),
    );
    return t;
  }

  /** The ice's grain, asked for once, the first time ice is drawn. */
  private iceAsked = false;
  private wantIce(): void {
    if (this.iceAsked) return;
    this.iceAsked = true;
    void iceTileOff(ICE_TILE).then((tile) => {
      const gl = this.gl;
      if (!tile || !this.iceTex || !this.shape) return;
      gl.activeTexture(gl.TEXTURE0 + ICE);
      gl.bindTexture(gl.TEXTURE_2D, this.iceTex);
      gl.texImage2D(
        gl.TEXTURE_2D,
        0,
        gl.RGBA,
        ICE_TILE,
        ICE_TILE,
        0,
        gl.RGBA,
        gl.UNSIGNED_BYTE,
        tile,
      );
      if (this.cache) this.cache.key = "";
      this.onChanged?.();
    });
  }

  /** The string lights round a clock `size` (CSS px), for the glass to
      mirror; null for none. */
  setMirror(lights: TexImageSource | null, size: [number, number]): void {
    this.stageSize = lights ? size : null;
    if (this.cache) this.cache.key = "";
    if (!lights) return;
    const gl = this.gl;
    this.mirrorTex ??= this.extra(MIRROR, gl.CLAMP_TO_EDGE, [0, 0, 0, 255]);
    gl.activeTexture(gl.TEXTURE0 + MIRROR);
    gl.bindTexture(gl.TEXTURE_2D, this.mirrorTex);
    gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, gl.RGBA, gl.UNSIGNED_BYTE, lights);
  }

  /** The festive uniforms, when that program is on. */
  private setFestive(shape: Shape, look: Look): void {
    const gl = this.gl;
    const u = this.loc;
    gl.uniform1f(u.uDpr ?? null, shape.dpr);
    if (this.prog !== this.festive?.prog) return;
    const is = (f: Look["festive"]): number => (look.festive === f ? 1 : 0);
    gl.uniform3f(u.uFestive ?? null, is("holly"), is("cane"), is("ice"));
    if (look.festive === "ice") this.wantIce();
    // Snow needs the figures' field: none on a slab.
    const size = shape.field && shape.cells[0];
    const tall = size ? size.y1 - size.y0 : 0;
    gl.uniform1f(u.uSnow ?? null, look.snow * tall * 1.4);
    gl.uniform1f(u.uMirrorOn ?? null, this.stageSize ? 1 : 0);
    gl.uniform2f(u.uStage ?? null, ...(this.stageSize ?? [1, 1]));
  }

  get ready(): boolean {
    return this.shape !== null;
  }

  /** The figures' shape (a minute's worth); sizes the canvas to it. Given
      `melt` (the old and new figures' boxes, CSS px), the old figures
      melt into these over MELT_MS, as draw() is called each frame; true if
      they will. They can only where the new box holds the old one. */
  setShape(
    canvas: HTMLCanvasElement,
    shape: Shape,
    melt?: { from: Box; to: Box },
  ): boolean {
    const gl = this.gl;
    const was = this.shape;
    this.melt = null;
    const melting =
      !!melt &&
      !!this.gl2 &&
      !!was?.field &&
      !!shape.field &&
      this.beginMelt(was, shape, melt.from, melt.to);
    const st = this.staged?.shape === shape ? this.staged : null;
    this.staged = null;
    // (beginMelt set it; read afresh, not as the null set above.)
    const mt = this.melt as GlassDigits["melt"];
    // Only in the same box it was worked out in (a prebaked minute's).
    const same =
      !!mt &&
      mt.xf[0] === 1 &&
      mt.xf[1] === 1 &&
      mt.xf[2] === 0 &&
      mt.xf[3] === 0;
    if (st?.flow && mt && same && st.from === was) {
      // The flow was worked out from the shape that's melting: it goes in.
      const old = this.flowTex;
      this.flowTex = st.flow;
      this.gl.activeTexture(this.gl.TEXTURE0 + FLOW);
      this.gl.bindTexture(this.gl.TEXTURE_2D, st.flow);
      if (old) this.gl.deleteTexture(old);
      mt.flow = true;
    } else if (st?.flow) this.gl.deleteTexture(st.flow);
    if (st) {
      // Uploaded ahead: the new textures go in, and what they put out
      // (the old shape's, or what melting retired) is the next spare.
      const freed: WebGLTexture[] = [];
      if (melting) {
        freed.push(this.put(FIELD_OLD, this.tex[FIELD]!));
        freed.push(this.put(AUX_OLD, this.tex[1]!));
        freed.unshift(this.put(0, st.tex[0]));
        this.put(1, st.tex[1]);
        this.put(FIELD, st.tex[2]);
        this.spare = [freed[0]!, freed[2]!, freed[1]!];
      } else {
        this.spare = [
          this.put(0, st.tex[0]),
          this.put(1, st.tex[1]),
          this.put(FIELD, st.tex[2]),
        ];
      }
    } else if (melting) {
      // The old shape's field and aux move to the old units as they are.
      this.swap(FIELD, FIELD_OLD);
      this.swap(1, AUX_OLD);
    }
    this.shape = shape;
    if (canvas.width !== shape.W || canvas.height !== shape.H) {
      canvas.width = shape.W;
      canvas.height = shape.H;
    }
    gl.viewport(0, 0, shape.W, shape.H);
    if (st) return melting;
    for (const [unit, data] of [
      [0, shape.geo],
      [1, shape.aux],
    ] as const) {
      gl.activeTexture(gl.TEXTURE0 + unit);
      gl.bindTexture(gl.TEXTURE_2D, this.tex[unit]!);
      gl.texImage2D(
        gl.TEXTURE_2D,
        0,
        gl.RGBA,
        shape.W,
        shape.H,
        0,
        gl.RGBA,
        gl.UNSIGNED_BYTE,
        data,
      );
    }
    const gl2 = this.gl2;
    if (gl2 && shape.field) {
      gl2.activeTexture(gl2.TEXTURE0 + FIELD);
      gl2.bindTexture(gl2.TEXTURE_2D, this.tex[FIELD]!);
      this.uploadField(shape);
    }
    return melting;
  }

  private uploadField(shape: Shape): void {
    const gl2 = this.gl2!;
    gl2.texImage2D(
      gl2.TEXTURE_2D,
      0,
      gl2.RGBA16F,
      shape.W,
      shape.H,
      0,
      gl2.RGBA,
      gl2.HALF_FLOAT,
      shape.field!.tex,
    );
  }

  /** Upload the next minute's shape now, while nothing moves, so setting
      it at the turn only swaps textures. WebGL2 and figures only. */
  stage(shape: Shape): void {
    const gl2 = this.gl2;
    if (!gl2 || !shape.field || this.staged?.shape === shape) return;
    // A staged shape that never got set gives its textures to this one.
    if (this.staged) {
      this.spare = this.staged.tex;
      this.staged = null;
    }
    if (!this.spare) {
      const make = (filter: number): WebGLTexture => {
        const t = gl2.createTexture();
        gl2.activeTexture(gl2.TEXTURE0 + STAGE);
        gl2.bindTexture(gl2.TEXTURE_2D, t);
        gl2.texParameteri(gl2.TEXTURE_2D, gl2.TEXTURE_MIN_FILTER, filter);
        gl2.texParameteri(gl2.TEXTURE_2D, gl2.TEXTURE_MAG_FILTER, filter);
        gl2.texParameteri(
          gl2.TEXTURE_2D,
          gl2.TEXTURE_WRAP_S,
          gl2.CLAMP_TO_EDGE,
        );
        gl2.texParameteri(
          gl2.TEXTURE_2D,
          gl2.TEXTURE_WRAP_T,
          gl2.CLAMP_TO_EDGE,
        );
        return t;
      };
      this.spare = [make(gl2.NEAREST), make(gl2.NEAREST), make(gl2.LINEAR)];
    }
    const tex = this.spare;
    this.spare = null;
    gl2.activeTexture(gl2.TEXTURE0 + STAGE);
    for (const [t, data] of [
      [tex[0], shape.geo],
      [tex[1], shape.aux],
    ] as const) {
      gl2.bindTexture(gl2.TEXTURE_2D, t);
      gl2.texImage2D(
        gl2.TEXTURE_2D,
        0,
        gl2.RGBA,
        shape.W,
        shape.H,
        0,
        gl2.RGBA,
        gl2.UNSIGNED_BYTE,
        data,
      );
    }
    gl2.bindTexture(gl2.TEXTURE_2D, tex[2]);
    this.uploadField(shape);
    gl2.bindTexture(gl2.TEXTURE_2D, null);
    const from = this.shape?.field ? this.shape : null;
    this.staged = {
      shape,
      tex,
      from,
      found: from ? changedFigures(from, shape, [1, 1, 0, 0]) : null,
      flow: null,
    };
  }

  /** Bind `t` to `unit` in its place; returns what was there. */
  private put(unit: number, t: WebGLTexture): WebGLTexture {
    const gl = this.gl;
    const was = this.tex[unit]!;
    this.tex[unit] = t;
    gl.activeTexture(gl.TEXTURE0 + unit);
    gl.bindTexture(gl.TEXTURE_2D, t);
    return was;
  }

  /** A melt from `a` in box `from` to `b` in box `to`: where the old
      figures sit in the new box, which figures change, in what order they
      pour (the minutes' last figure first, leftward, the bottom line of a
      stacked clock before the top), and how deep the old must drain. */
  private beginMelt(a: Shape, b: Shape, from: Box, to: Box): boolean {
    if (!this.canMelt(from, to)) return false;
    const xf: [number, number, number, number] = [
      to.width / from.width,
      to.height / from.height,
      (to.left - from.left) / from.width,
      (to.top - from.top) / from.height,
    ];
    const st = this.staged;
    const same = xf[0] === 1 && xf[1] === 1 && xf[2] === 0 && xf[3] === 0;
    const found =
      st && st.shape === b && st.from === a && same
        ? st.found
        : changedFigures(a, b, xf);
    if (!found) return false;
    // Wide enough round each figure for its soft shadow to move over with
    // it: beyond the rects the melt shows the still glass (the cache).
    const pad = Math.max(b.half * 2, 36 * b.dpr);
    this.melt = {
      start: performance.now(),
      xf,
      gates: found.rects.map(([x0, y0, x1, y1]) => [
        (x0 - pad) / b.W,
        (y0 - pad) / b.H,
        (x1 + pad) / b.W,
        (y1 + pad) / b.H,
      ]),
      feather: [pad / b.W, pad / b.H],
      erase: found.deepest + 1.5,
      stamps: [],
      flow: false,
    };
    return true;
  }

  private swap(i: number, j: number): void {
    const gl = this.gl;
    [this.tex[i], this.tex[j]] = [this.tex[j]!, this.tex[i]!];
    for (const unit of [i, j]) {
      gl.activeTexture(gl.TEXTURE0 + unit);
      gl.bindTexture(gl.TEXTURE_2D, this.tex[unit]!);
    }
  }

  /** The figures in box `from` could melt into new ones in `to`: WebGL2,
      a field for them, and the new box holding the old. */
  canMelt(from: Box, to: Box): boolean {
    return (
      !!this.gl2 &&
      !!this.shape?.field &&
      from.left >= to.left - 1 &&
      from.top >= to.top - 1 &&
      from.left + from.width <= to.left + to.width + 1 &&
      from.top + from.height <= to.top + to.height + 1
    );
  }

  /** The figures are melting: keep drawing every frame. */
  get melting(): boolean {
    return this.melt !== null;
  }

  /** What slot 0 or 1's glass bends: its photo as coverCrop() made it. */
  setPhoto(slot: 0 | 1, source: TexImageSource): void {
    const gl = this.gl;
    gl.activeTexture(gl.TEXTURE2 + slot);
    gl.bindTexture(gl.TEXTURE_2D, this.tex[2 + slot]!);
    gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, gl.RGBA, gl.UNSIGNED_BYTE, source);
    const frost = this.frostTex && frostOf(source);
    if (frost) {
      gl.activeTexture(gl.TEXTURE0 + FROST0 + slot);
      gl.bindTexture(gl.TEXTURE_2D, this.frostTex![slot]);
      gl.texImage2D(
        gl.TEXTURE_2D,
        0,
        gl.RGBA,
        gl.RGBA,
        gl.UNSIGNED_BYTE,
        frost,
      );
    }
  }

  /** One frame: the glass in `box` (CSS px) over the slots as they are.
      A `box` smaller than the shape (a slab mid-resize) is drawn sliced,
      into the canvas's bottom left; the rest is cleared. */
  /** The uniforms of the glass at rest for `shape` in `box`, and the
      viewport; a box smaller than the shape (a slab mid-resize) is drawn
      sliced, into the canvas's bottom left, the rest cleared. */
  private setStill(
    shape: Shape,
    box: Box,
    look: Look,
    milk: number,
  ): { wide: number; shown: number } {
    const gl = this.gl;
    const u = this.loc;
    gl.useProgram(this.prog);
    const shown = Math.min(shape.H, Math.round(box.height * shape.dpr));
    const wide = Math.min(shape.W, Math.round(box.width * shape.dpr));
    if (shown < shape.H || wide < shape.W) {
      gl.viewport(0, 0, shape.W, shape.H);
      gl.clearColor(0, 0, 0, 0);
      gl.clear(gl.COLOR_BUFFER_BIT);
    }
    gl.viewport(0, 0, wide, shown);
    gl.uniform2f(u.uSlice!, wide / shape.W, shown / shape.H);
    gl.uniform2f(u.uOrigin!, box.left, box.top);
    gl.uniform2f(u.uBoxSize!, box.width, box.height);
    gl.uniform2f(u.uTexel!, 1 / shape.W, 1 / shape.H);
    gl.uniform1f(u.uBend!, (shape.r * look.bend) / shape.dpr);
    gl.uniform1f(u.uOff!, Math.round(shape.r * 1.4));
    gl.uniform1f(u.uMilk!, milk * look.milk);
    gl.uniform4f(u.uRim!, look.rimLit, look.rimBack, look.rimAll, look.rimPow);
    gl.uniform2f(u.uSpec!, look.spec, look.specPow);
    gl.uniform2f(u.uStain!, look.stain[0], look.stain[1]);
    gl.uniform3f(u.uMisc!, look.disperse, look.shade, look.caustic);
    // The lens beyond the rim is the figures' (a slab has no field).
    const figures = shape.field !== null;
    gl.uniform1f(
      u.uMagPx!,
      figures ? (look.magnify * shape.half) / shape.dpr : 0,
    );
    gl.uniform1f(u.uDome!, figures ? look.dome : 0);
    gl.uniform1f(u.uGloss!, figures ? look.gloss : 0);
    gl.uniform1f(u.uRimLocal!, look.rimLocal);
    gl.uniform1f(u.uFrost!, this.frostTex ? look.frost : 0);
    gl.uniform1f(u.uShoulder!, look.shoulder);
    gl.uniform1f(u.uMatte!, look.matte ? 1 : 0);
    gl.uniform1f(u.uRimPx!, shape.r);
    gl.uniform1f(u.uHalf!, shape.half);
    this.setFestive(shape, look);
    const [drop, blur, alpha] = look.shadows[0] ?? [0, 1, 0];
    gl.uniform3f(
      u.uContact!,
      drop * shape.dpr,
      Math.max(1, blur * shape.dpr),
      alpha,
    );
    return { wide, shown };
  }

  private setSlots(slots: [SlotView, SlotView]): void {
    const gl = this.gl;
    const u = this.loc;
    slots.forEach((s, i) => {
      gl.uniformMatrix3fv(u[`uM${i}`]!, false, s.toUv);
      gl.uniform1f(u[`uOn${i}`]!, s.on);
      gl.uniform2f(u[`uL${i}`]!, s.light[0], s.light[1]);
      gl.uniform3f(
        u[`uLc${i}`]!,
        s.lightRgb[0] / 255,
        s.lightRgb[1] / 255,
        s.lightRgb[2] / 255,
      );
      const t = s.tint;
      const top = t ? Math.max(...t) || 1 : 1;
      gl.uniform3f(
        u[`uT${i}`]!,
        t ? t[0] / top : 1,
        t ? t[1] / top : 1,
        t ? t[2] / top : 1,
      );
      gl.uniform1f(u[`uH${i}`]!, t ? 1 : 0);
      // The caustic is the stain's colour, or the light's through clear glass.
      const c = t ?? s.lightRgb;
      gl.uniform3f(u[`uC${i}`]!, c[0] / 255, c[1] / 255, c[2] / 255);
      gl.uniform1f(u[`uG${i}`]!, s.glare);
    });
  }

  draw(box: Box, look: Look, milk: number, slots: [SlotView, SlotView]): void {
    const shape = this.shape;
    if (!shape) return;
    this.wear(look);
    const gl = this.gl;
    const u = this.loc;
    const { wide, shown } = this.setStill(shape, box, look, milk);
    this.setSlots(slots);
    const mt = this.melt;
    const now = performance.now();
    const ts = mt
      ? mt.gates.map((_, i) =>
          Math.min(1, Math.max(0, (now - mt.start - i * STAGGER_MS) / MELT_MS)),
        )
      : [];
    if (mt && ts.some((t) => t < 1)) {
      mt.stamps.push(now);
      const pours = ts.map((t) => pourAt(t, mt.flow));
      const four = (f: (i: number) => number) =>
        [0, 1, 2, 3].map((i) => (i < pours.length ? f(i) : 0));
      const none = [2, 2, -1, -1];
      gl.uniform1f(u.uMelt!, 1);
      gl.uniform4f(u.uOldXf!, ...mt.xf);
      gl.uniform4fv(
        u.uGates!,
        [0, 1, 2, 3].flatMap((i) => mt.gates[i] ?? none),
      );
      gl.uniform2f(u.uFeather!, ...mt.feather);
      gl.uniform4fv(
        u.uGrow!,
        four((i) => pours[i]!.grow),
      );
      gl.uniform4fv(
        u.uDrain!,
        four((i) => pours[i]!.drain),
      );
      gl.uniform4fv(
        u.uEnv!,
        four((i) => pours[i]!.env),
      );
      gl.uniform4fv(
        u.uTime!,
        four((i) => ts[i]!),
      );
      gl.uniform4fv(
        u.uShadeK!,
        four((i) => pours[i]!.shade),
      );
      gl.uniform1f(
        u.uShadeAll!,
        pours.reduce((a, p) => a + p.shade, 0) / pours.length,
      );
      gl.uniform1f(u.uErase!, mt.erase);
      gl.uniform1f(u.uFlowOn!, mt.flow ? 1 : 0);
      gl.uniform4fv(
        u.uMove!,
        four((i) => pours[i]!.move),
      );
    } else {
      if (mt) {
        mt.stamps.push(now);
        const st = meltStats(mt.stamps, mt.gates.length);
        if (st) {
          // The rects may overlap: their sum, at most all of it.
          const area = mt.gates.reduce(
            (a, [x0, y0, x1, y1]) =>
              a +
              Math.max(0, Math.min(1, x1) - Math.max(0, x0)) *
                Math.max(0, Math.min(1, y1) - Math.max(0, y0)),
            0,
          );
          st.share = Math.round(Math.min(1, area) * 100) / 100;
          st.flow = mt.flow;
        }
        if (st) this.onMelted?.(st);
      }
      this.melt = null;
      gl.uniform1f(u.uMelt!, 0);
    }
    gl.uniform1f(u.uCacheOn!, 0);
    if (this.melt && this.gl2 && wide === shape.W && shown === shape.H) {
      // The still glass with the new figures, drawn once a melt (again
      // only if the photos under it move): the melt's frames read it back
      // beyond the changing figures, so only they cost a full shading.
      if (this.ensureCache(shape, cacheKey(look, milk, slots))) {
        gl.uniform1f(u.uCacheOn!, 1);
        if (this.meltScale < 1 && this.drawLow(shape)) {
          gl.uniform1f(u.uPass!, 2);
          gl.drawArrays(gl.TRIANGLE_STRIP, 0, 4);
          gl.uniform1f(u.uPass!, 0);
          return;
        }
      }
    }
    gl.drawArrays(gl.TRIANGLE_STRIP, 0, 4);
  }

  /** What the worker needs to work out the staged turn's flow, if it has
      changing figures: their rects padded by the strokes' width, and a cap
      of about a figure's width on how far a stroke may travel. */
  flowJob(): FlowJob | null {
    const st = this.staged;
    if (!this.gl2 || !st?.from?.field || !st.shape.field || !st.found)
      return null;
    const b = st.shape;
    const pad = b.half * 2;
    const cells = b.cells.length ? b.cells : [{ x0: 0, x1: b.W }];
    const cellW =
      cells.reduce((s, c) => s + (c.x1 - c.x0), 0) / Math.max(1, cells.length);
    return {
      a: st.from.field.sd,
      b: b.field!.sd,
      W: b.W,
      H: b.H,
      rects: st.found.rects.map(([x0, y0, x1, y1]) => [
        x0 - pad,
        y0 - pad,
        x1 + pad,
        y1 + pad,
      ]),
      half: b.half,
      cap: cellW * 0.8,
    };
  }

  /** The staged turn's flow (half floats, x and y per pixel), uploaded now
      for the turn to use. Ignored if `shape` is no longer the staged one. */
  setFlow(shape: Shape, flow: Uint16Array): void {
    const gl2 = this.gl2;
    const st = this.staged;
    if (!gl2 || st?.shape !== shape || flow.length !== shape.W * shape.H * 2)
      return;
    const t = st.flow ?? gl2.createTexture();
    gl2.activeTexture(gl2.TEXTURE0 + STAGE);
    gl2.bindTexture(gl2.TEXTURE_2D, t);
    gl2.texParameteri(gl2.TEXTURE_2D, gl2.TEXTURE_MIN_FILTER, gl2.LINEAR);
    gl2.texParameteri(gl2.TEXTURE_2D, gl2.TEXTURE_MAG_FILTER, gl2.LINEAR);
    gl2.texParameteri(gl2.TEXTURE_2D, gl2.TEXTURE_WRAP_S, gl2.CLAMP_TO_EDGE);
    gl2.texParameteri(gl2.TEXTURE_2D, gl2.TEXTURE_WRAP_T, gl2.CLAMP_TO_EDGE);
    gl2.texImage2D(
      gl2.TEXTURE_2D,
      0,
      gl2.RG16F,
      shape.W,
      shape.H,
      0,
      gl2.RG,
      gl2.HALF_FLOAT,
      flow,
    );
    gl2.bindTexture(gl2.TEXTURE_2D, null);
    st.flow = t;
  }

  /** Draw the staged shape's still glass into the melt's cache now, over
      the photos as they are, so the turn's first frame doesn't draw it as
      well as the melt (on the Pi that frame took 50–80 ms). If the photos
      move before the turn, the turn draws it again. */
  prime(box: Box, look: Look, milk: number, slots: [SlotView, SlotView]): void {
    const st = this.staged;
    if (!this.gl2 || !st || !this.shape) return;
    this.wear(look);
    const key = cacheKey(look, milk, slots);
    if (this.cache?.for === st.shape && this.cache.key === key) return;
    const was = [this.tex[0]!, this.tex[1]!, this.tex[FIELD]!] as const;
    this.put(0, st.tex[0]);
    this.put(1, st.tex[1]);
    this.put(FIELD, st.tex[2]);
    const { wide, shown } = this.setStill(st.shape, box, look, milk);
    this.setSlots(slots);
    this.gl.uniform1f(this.loc.uMelt!, 0);
    this.gl.uniform1f(this.loc.uCacheOn!, 0);
    if (wide === st.shape.W && shown === st.shape.H)
      this.ensureCache(st.shape, key);
    this.put(0, was[0]);
    this.put(1, was[1]);
    this.put(FIELD, was[2]);
  }

  /** Pass 1: the pouring figures at meltScale into the low target. Leaves
      the canvas bound at full size. */
  private drawLow(shape: Shape): boolean {
    const gl2 = this.gl2!;
    const W = Math.max(1, Math.ceil(shape.W * this.meltScale));
    const H = Math.max(1, Math.ceil(shape.H * this.meltScale));
    let lo = this.low;
    if (!lo || lo.W !== W || lo.H !== H) {
      if (lo) {
        gl2.deleteFramebuffer(lo.fbo);
        gl2.deleteTexture(lo.tex);
      }
      const made = this.target(LOW, W, H, gl2.LINEAR);
      if (!made) {
        this.low = null;
        return false;
      }
      lo = this.low = { ...made, W, H };
    }
    const u = this.loc;
    gl2.activeTexture(gl2.TEXTURE0 + LOW);
    gl2.bindTexture(gl2.TEXTURE_2D, null);
    gl2.bindFramebuffer(gl2.FRAMEBUFFER, lo.fbo);
    gl2.viewport(0, 0, W, H);
    gl2.uniform1f(u.uPass!, 1);
    gl2.drawArrays(gl2.TRIANGLE_STRIP, 0, 4);
    gl2.bindFramebuffer(gl2.FRAMEBUFFER, null);
    gl2.viewport(0, 0, shape.W, shape.H);
    gl2.bindTexture(gl2.TEXTURE_2D, lo.tex);
    return true;
  }

  /** A W×H RGBA8 texture on `unit` and a framebuffer drawing into it;
      null if the framebuffer won't complete. */
  private target(
    unit: number,
    W: number,
    H: number,
    filter: number,
  ): { fbo: WebGLFramebuffer; tex: WebGLTexture } | null {
    const gl2 = this.gl2!;
    const tex = gl2.createTexture();
    gl2.activeTexture(gl2.TEXTURE0 + unit);
    gl2.bindTexture(gl2.TEXTURE_2D, tex);
    gl2.texParameteri(gl2.TEXTURE_2D, gl2.TEXTURE_MIN_FILTER, filter);
    gl2.texParameteri(gl2.TEXTURE_2D, gl2.TEXTURE_MAG_FILTER, filter);
    gl2.texParameteri(gl2.TEXTURE_2D, gl2.TEXTURE_WRAP_S, gl2.CLAMP_TO_EDGE);
    gl2.texParameteri(gl2.TEXTURE_2D, gl2.TEXTURE_WRAP_T, gl2.CLAMP_TO_EDGE);
    gl2.texImage2D(
      gl2.TEXTURE_2D,
      0,
      gl2.RGBA8,
      W,
      H,
      0,
      gl2.RGBA,
      gl2.UNSIGNED_BYTE,
      null,
    );
    const fbo = gl2.createFramebuffer();
    gl2.bindFramebuffer(gl2.FRAMEBUFFER, fbo);
    gl2.framebufferTexture2D(
      gl2.FRAMEBUFFER,
      gl2.COLOR_ATTACHMENT0,
      gl2.TEXTURE_2D,
      tex,
      0,
    );
    const ok =
      gl2.checkFramebufferStatus(gl2.FRAMEBUFFER) === gl2.FRAMEBUFFER_COMPLETE;
    gl2.bindFramebuffer(gl2.FRAMEBUFFER, null);
    if (ok) return { fbo, tex };
    gl2.deleteFramebuffer(fbo);
    gl2.deleteTexture(tex);
    return null;
  }

  /** The cache drawn for this melt and `key` (drawing it now if not);
      false if it can't be (no framebuffer). Leaves the canvas bound. */
  private ensureCache(shape: Shape, key: string): boolean {
    const gl2 = this.gl2!;
    let c = this.cache;
    if (!c || c.W !== shape.W || c.H !== shape.H) {
      if (c) {
        gl2.deleteFramebuffer(c.fbo);
        gl2.deleteTexture(c.tex);
      }
      const made = this.target(CACHE, shape.W, shape.H, gl2.NEAREST);
      if (!made) {
        this.cache = null;
        return false;
      }
      const { fbo, tex } = made;
      c = this.cache = {
        fbo,
        tex,
        W: shape.W,
        H: shape.H,
        key: "",
        for: null,
      };
    }
    if (c.key === key && c.for === shape) return true;
    // The still glass: the same uniforms with the melt off.
    // (Unbound from its sampler meanwhile: a texture drawn into while a
    // sampler holds it is a feedback loop WebGL refuses.)
    const u = this.loc;
    gl2.activeTexture(gl2.TEXTURE0 + CACHE);
    gl2.bindTexture(gl2.TEXTURE_2D, null);
    gl2.bindFramebuffer(gl2.FRAMEBUFFER, c.fbo);
    gl2.uniform1f(u.uMelt!, 0);
    gl2.drawArrays(gl2.TRIANGLE_STRIP, 0, 4);
    gl2.uniform1f(u.uMelt!, 1);
    gl2.bindFramebuffer(gl2.FRAMEBUFFER, null);
    gl2.bindTexture(gl2.TEXTURE_2D, c.tex);
    c.key = key;
    c.for = shape;
    return true;
  }

  dispose(): void {
    this.disposed = true;
    const gl = this.gl;
    for (const t of this.tex) gl.deleteTexture(t);
    for (const t of this.frostTex ?? []) gl.deleteTexture(t);
    for (const t of [...(this.spare ?? []), ...(this.staged?.tex ?? [])])
      gl.deleteTexture(t);
    if (this.cache && this.gl2) {
      this.gl2.deleteFramebuffer(this.cache.fbo);
      this.gl2.deleteTexture(this.cache.tex);
    }
    this.cache = null;
    if (this.low && this.gl2) {
      this.gl2.deleteFramebuffer(this.low.fbo);
      this.gl2.deleteTexture(this.low.tex);
    }
    this.low = null;
    gl.deleteProgram(this.plain.prog);
    if (this.festive) gl.deleteProgram(this.festive.prog);
    if (this.iceTex) gl.deleteTexture(this.iceTex);
    if (this.mirrorTex) gl.deleteTexture(this.mirrorTex);
    this.iceTex = null;
    this.shape = null;
    releaseWhenDetached(gl);
  }
}

/** What the still glass's cache depends on besides the shape. */
function cacheKey(
  look: Look,
  milk: number,
  slots: [SlotView, SlotView],
): string {
  return [
    look.bevel,
    look.milk,
    look.blur,
    look.matte,
    look.festive,
    milk,
    ...slots.flatMap((v) => [
      v.on,
      ...v.toUv,
      ...v.light,
      ...(v.tint ?? []),
      v.glare,
    ]),
  ].join();
}

/** Which of `b`'s figures differ from `a`'s (seen through `xf`, the new
    box's 0–1 → the old's): each one's rect (device px in `b`), in the
    order they pour, and how deep (device px) either field reaches where
    they differ. Every other pixel is looked at; one that differs belongs
    to the nearest figure on the nearest line. null if nothing changes. */
export function changedFigures(
  a: Shape,
  b: Shape,
  xf: [number, number, number, number],
): { rects: [number, number, number, number][]; deepest: number } | null {
  const fa = a.field!.sd;
  const fb = b.field!.sd;
  const cells = b.cells.length
    ? b.cells
    : [{ x0: 0, y0: 0, x1: b.W, y1: b.H, line: 0 }];
  const box = cells.map(() => [Infinity, Infinity, -Infinity, -Infinity]);
  const hits = cells.map(() => 0);
  let deepest = 0;
  const lines = [...new Set(cells.map((c) => c.line))];
  const lineMid = lines.map((l) => {
    const cs = cells.filter((c) => c.line === l);
    return (
      cs.reduce((s, c) => s + (c.y0 + c.y1) / 2, 0) / Math.max(1, cs.length)
    );
  });
  for (let y = 0; y < b.H; y += 2) {
    const v = ((y + 0.5) / b.H) * xf[1] + xf[3];
    const ay = Math.min(a.H - 1, Math.max(0, Math.floor(v * a.H)));
    let line = lines[0]!;
    let best = Infinity;
    lines.forEach((l, i) => {
      const d = Math.abs(lineMid[i]! - y);
      if (d < best) {
        best = d;
        line = l;
      }
    });
    for (let x = 0; x < b.W; x += 2) {
      const u = ((x + 0.5) / b.W) * xf[0] + xf[2];
      const ax = Math.min(a.W - 1, Math.max(0, Math.floor(u * a.W)));
      const va = fa[ay * a.W + ax]!;
      const vb = fb[y * b.W + x]!;
      // Off the glass in both, the distance changes with any stroke that
      // moved nearby; only what's on or in the glass is a change.
      if (Math.abs(va - vb) < 1 || Math.max(va, vb) < -1) continue;
      deepest = Math.max(deepest, va, vb);
      let ci = -1;
      let near = Infinity;
      cells.forEach((c, i) => {
        if (c.line !== line) return;
        const d =
          x < c.x0 ? c.x0 - x : x > c.x1 ? x - c.x1 : -1 / (1 + c.x1 - c.x0);
        if (d < near) {
          near = d;
          ci = i;
        }
      });
      hits[ci]!++;
      const r = box[ci]!;
      if (x < r[0]!) r[0] = x;
      if (y < r[1]!) r[1] = y;
      if (x > r[2]!) r[2] = x;
      if (y > r[3]!) r[3] = y;
    }
  }
  const top = Math.max(...hits);
  // Last figure first: the bottom line's rightmost, leftward, then the
  // line above.
  const order = cells
    .map((c, i) => ({ c, r: box[i]! }))
    // A figure with only a few stray pixels (a neighbour's edge reaching
    // into its cell: anti-aliasing, or a face wider than its advance)
    // isn't changing; its neighbour's rect, padded, covers them.
    .filter((_, i) => hits[i]! >= Math.max(MIN_HITS, top * 0.08))
    .sort((p, q) => q.c.line - p.c.line || q.c.x0 - p.c.x0);
  if (!order.length) return null;
  const rects = order.map(({ r }) => r as [number, number, number, number]);
  // More figures than gates: the leftmost go together, as one.
  while (rects.length > MAX_GATES) {
    const last = rects.pop()!;
    const prev = rects[rects.length - 1]!;
    rects[rects.length - 1] = [
      Math.min(prev[0], last[0]),
      Math.min(prev[1], last[1]),
      Math.max(prev[2], last[2]),
      Math.max(prev[3], last[3]),
    ];
  }
  return { rects, deepest };
}

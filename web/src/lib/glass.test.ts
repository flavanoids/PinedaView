// SPDX-License-Identifier: Apache-2.0
import { describe, expect, it } from "vitest";

import {
  glareOf,
  gloomOf,
  FROST,
  LOOKS,
  REFRACT,
  SHOULDER,
  refractAt,
  rimSlope,
  tiltAt,
} from "./glass";

describe("glass contrast response (glare and gloom)", () => {
  it("computes glare for bright backgrounds above mid-luma", () => {
    expect(glareOf(0.45)).toBe(0);
    expect(glareOf(0.3)).toBe(0);
    expect(glareOf(0.8)).toBe(1);
    expect(glareOf(1.0)).toBe(1);

    // Smoothstep curve between 0.45 and 0.80
    const mid = glareOf(0.625);
    expect(mid).toBeGreaterThan(0.4);
    expect(mid).toBeLessThan(0.6);
  });

  it("computes gloom for dark backgrounds below mid-luma", () => {
    expect(gloomOf(0.45)).toBe(0);
    expect(gloomOf(0.7)).toBe(0);
    expect(gloomOf(0.1)).toBe(1);
    expect(gloomOf(0.0)).toBe(1);

    // Smoothstep curve between 0.45 and 0.10
    const mid = gloomOf(0.275);
    expect(mid).toBeGreaterThan(0.4);
    expect(mid).toBeLessThan(0.6);
  });

  it("has complementary glare and gloom transitions", () => {
    // Exactly at threshold 0.45, both glare and gloom are zero
    expect(glareOf(0.45)).toBe(0);
    expect(gloomOf(0.45)).toBe(0);

    // When glare > 0, gloom must be 0
    expect(glareOf(0.6)).toBeGreaterThan(0);
    expect(gloomOf(0.6)).toBe(0);

    // When gloom > 0, glare must be 0
    expect(gloomOf(0.2)).toBeGreaterThan(0);
    expect(glareOf(0.2)).toBe(0);
  });
});

describe("LOOKS liquid parameters", () => {
  it("has tight specular and chamfered rim exponent for crisp optical look", () => {
    expect(LOOKS.liquid.specPow).toBeGreaterThanOrEqual(64);
    expect(LOOKS.liquid.rimPow).toBeGreaterThanOrEqual(3.5);
  });
});

describe("the figures' lens", () => {
  it("rises from upright at the outline to level at the spine", () => {
    const r = 10;
    const half = 30;
    expect(tiltAt(0, r, half, LOOKS.liquid.dome)).toBeGreaterThan(0.94);
    expect(tiltAt(half, r, half, LOOKS.liquid.dome)).toBe(0);
    // Past the rim the dome still slopes: the middle isn't a flat window.
    expect(tiltAt(r * 1.5, r, half, LOOKS.liquid.dome)).toBeGreaterThan(0);
  });

  it("keeps crystal's bending in its rim", () => {
    expect(LOOKS.crystal.dome).toBe(0);
    expect(tiltAt(15, 10, 30, LOOKS.crystal.dome)).toBe(0);
  });
});

describe("the rim's refraction", () => {
  it("has a squircle rim: upright at the outline, level sooner than a circle", () => {
    expect(rimSlope(0)).toBeCloseTo(1, 3);
    expect(rimSlope(1)).toBe(0);
    // A circle's slope a third of the way in is 2/3; the squircle's is
    // well under it, so the face inside is clear.
    expect(rimSlope(1 / 3)).toBeLessThan(0.45);
    for (let u = 0; u < 1; u += 0.05)
      expect(rimSlope(u + 0.05)).toBeLessThanOrEqual(rimSlope(u) + 1e-9);
  });

  it("bends by Snell's law, strongest just inside the outline", () => {
    let peak = 0;
    let at = 0;
    for (let i = 0; i <= 100; i++) {
      const u = i / 100;
      const v = refractAt(rimSlope(u), u);
      if (v > peak) [peak, at] = [v, u];
    }
    expect(peak).toBeCloseTo(REFRACT.peak, 2);
    expect(at).toBeLessThan(0.25);
    // A level face shifts nothing; halfway across, little.
    expect(refractAt(0, 1)).toBe(0);
    expect(refractAt(rimSlope(0.5), 0.5)).toBeLessThan(peak * 0.3);
  });
});

describe("liquid glass's frosted face", () => {
  it("frosts the face inside a clear bevel, as iOS 26 does", () => {
    expect(LOOKS.liquid.frost).toBeGreaterThan(0.5);
    expect(LOOKS.liquid.shoulder).toBeGreaterThan(0);
    // The shoulder (and the frost beyond it) sits inside the rim, so a
    // clear bevel shows outside it.
    expect(SHOULDER.at - SHOULDER.width).toBeGreaterThan(0.3);
    expect(SHOULDER.at + SHOULDER.width).toBeLessThan(1);
    // The frost keeps colour (more of it), not a white veil.
    expect(FROST.sat).toBeGreaterThanOrEqual(1);
    expect(FROST.wash).toBeLessThan(1);
  });

  it("leaves crystal clear", () => {
    expect(LOOKS.crystal.frost).toBe(0);
    expect(LOOKS.crystal.shoulder).toBe(0);
  });
});

describe("frosted glass", () => {
  it("is sandblasted: matte, with no lens, gloss or caustic", () => {
    const f = LOOKS.frosted;
    expect(f.matte).toBe(true);
    expect([f.dome, f.magnify, f.gloss, f.caustic]).toEqual([0, 0, 0, 0]);
    expect(LOOKS.liquid.matte).toBe(false);
    expect(LOOKS.crystal.matte).toBe(false);
  });
});

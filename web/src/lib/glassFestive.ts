// SPDX-License-Identifier: Apache-2.0
/**
 * The Christmas glass (lib/glass.ts Look.festive and snow) and the string
 * lights caught in it, as pieces of lib/glassDigits.ts's fragment shader.
 * They're fetched and compiled only when a look or the lights ask for
 * them, so the everyday glass costs exactly what it did.
 *
 * Holly's figures are red and green turn about (paintFigures marks them in
 * aux's alpha), the cane has ribbons wound inside a clear rod, and ice
 * cracks into facets that each see the photo at their own angle. Snow lies
 * on whatever faces up: a point has snow if there's glass just below it
 * and air just above, read off the figures' distance field.
 */

/** Holly's two colours, and the cane's ribbons'. */
export const HOLLY = { red: [1, 0.3, 0.3], green: [0.34, 0.95, 0.47] } as const;
export const CANE = { red: [1, 0.13, 0.15], green: [0.12, 0.72, 0.3] } as const;

/** CSS px across one repeat of the ice (lib/iceTile.ts), as a multiple of
    the strokes' half-width, so its facets stay in scale with the figures. */
const ICE_SPAN = 17;

const vec3 = (c: readonly number[]): string =>
  `vec3(${c.map((v) => v.toFixed(3)).join(", ")})`;

export interface FestiveShader {
  head: string;
  bend: string;
  stain: string;
  mirror: string;
  snow: string;
}

export const FESTIVE: FestiveShader = {
  head: `
uniform float uDpr;
uniform vec3 uFestive; // 1 for the look in use: holly, cane, ice
uniform float uSnow; // how deep, device px
uniform sampler2D uIce;
uniform sampler2D uMirror; // the string lights, small and soft
uniform float uMirrorOn;
uniform vec2 uStage; // the clock's size, CSS px

// The figures' distance here, whichever minute's are standing: mid-melt
// the old ones' until half way.
vec4 snowField(vec2 at, float old) {
  return old > 0.5 ? texture2D(uFieldOld, oldUv(at)) : texture2D(uField, at);
}
`,
  /** Ice: each facet looks through at its own angle. */
  bend: `
    vec4 ice = vec4(0.0);
    float feather = 0.0;
    if (uFestive.z > 0.5) {
      ice = texture2D(uIce, p * uDpr / (uHalf * ${ICE_SPAN.toFixed(1)}));
      ice.xy = (ice.xy - 0.502) * 2.0;
      feather = smoothstep(0.35, 0.95, ice.a * 0.72 + (1.0 - t) * 0.5);
      d += ice.xy * uHalf / uDpr * 1.5;
    }
`,
  stain: `
    if (uFestive.x > 0.5 && x.a > 0.25) {
      vec3 dye = x.a > 0.75 ? ${vec3(HOLLY.green)} : ${vec3(HOLLY.red)};
      // Sweet glass: deep in the thick middle, clearer and lighter at the
      // rim, and bright enough to read as colour over a dark photo.
      float lum = dot(c, vec3(0.2126, 0.7152, 0.0722));
      c = mix(c, dye * (0.20 + 0.95 * lum), 0.52 + 0.16 * m);
    }
    if (uFestive.y > 0.5) {
      // Ribbons run round the rod: straight across the middle, swept back
      // where it turns away. (uHalf is device px, p CSS px.)
      float ph = (p.x * 0.8 + p.y) * uDpr / (uHalf * 2.9)
               + dot(n, vec2(0.8, 1.0)) * 0.22;
      float f = fract(ph);
      float e1 = 0.035;
      float red = smoothstep(0.0, e1, f) * (1.0 - smoothstep(0.34, 0.34 + e1, f));
      float green = smoothstep(0.55, 0.55 + e1, f)
                  * (1.0 - smoothstep(0.68, 0.68 + e1, f));
      vec3 dye = ${vec3(CANE.red)} * red + ${vec3(CANE.green)} * green;
      float lum = dot(c, vec3(0.2126, 0.7152, 0.0722));
      c = mix(c, vec3(0.55 + 0.5 * lum), 0.5 * (1.0 - red - green));
      c = mix(c, dye * (0.62 + 0.55 * lum), (red + green) * 0.84);
    }
    if (uFestive.z > 0.5) {
      c *= vec3(0.56, 0.82, 1.0);
      c = mix(c, vec3(0.62, 0.85, 1.0), 0.26 + 0.24 * (ice.x + ice.y));
      c += vec3(0.75, 0.92, 1.0) * ice.b * 0.34;
      c = mix(c, vec3(0.93, 0.975, 1.0), feather * 0.6);
    }
`,
  /** The string lights: each stretch of rim mirrors the side it faces. */
  mirror: `
    if (uMirrorOn > 0.5 && uPass < 0.5) {
      vec2 far = (p + (n + ice.xy * 0.5) * uStage * vec2(0.52, 0.48)) / uStage;
      vec3 bulb = texture2D(uMirror, clamp(far, 0.01, 0.99)).rgb;
      c = min(c + bulb * (tl * tl * 0.85 + ice.b * 0.25 + 0.05), 1.0);
    }
`,
  snow: `
  if (uSnow > 0.0) {
    float old = 0.0;
    float settle = 1.0;
    if (uMelt > 0.5) {
      // It slides off the old figures and settles on the new ones.
      vec4 sv = vec4(gateW(uGates[0]), gateW(uGates[1]),
                     gateW(uGates[2]), gateW(uGates[3]));
      float in1 = min(1.0, dot(sv, vec4(1.0)));
      float at1 = dot(sv, uTime) / max(1e-4, dot(sv, vec4(1.0)));
      old = in1 > 0.0 && at1 < 0.5 ? 1.0 : 0.0;
      settle = mix(1.0, smoothstep(0.15, 0.9, abs(2.0 * at1 - 1.0)), in1);
    }
    // Drifts: a slow swell along the line, and a finer lumpiness.
    float wx = p.x * uDpr / uHalf;
    float swell1 = 0.5 + 0.3 * sin(wx * 1.1 + p.y * 0.013) + 0.2 * sin(wx * 2.7 + 1.3);
    float lump = 0.5 + 0.3 * sin(wx * 5.3 + 0.7) + 0.2 * sin(wx * 8.9 + 2.1);
    float up = uSnow * settle * (0.62 + 0.62 * swell1);
    float dn = uSnow * settle * (0.16 + 0.42 * swell1 + 0.34 * lump);
    vec4 below = snowField(vUv + vec2(0.0, up * uTexel.y), old);
    float above = -snowField(vUv - vec2(0.0, dn * uTexel.y), old).r;
    // Only where the outline underneath faces up (its distance grows
    // downward); it thins out as that turns to the side.
    float body = min(min(below.r, above), (below.b - 0.12) * uSnow);
    float cov = smoothstep(-0.7, 0.9, body);
    float deep = clamp(below.r / max(1.0, up + dn), 0.0, 1.0);
    vec3 white = mix(vec3(1.0), vec3(0.70, 0.81, 0.94),
                     smoothstep(0.42, 1.0, deep + (lump - 0.5) * 0.2));
    white *= 0.92 + 0.08 * smoothstep(0.0, uSnow * 0.3, body);
    if (uMirrorOn > 0.5 && uPass < 0.5)
      white += texture2D(uMirror, clamp(vec2(p.x / uStage.x, 0.05), 0.01, 0.99)).rgb * 0.16;
    // Its shadow on the glass just under it.
    col.rgb *= 1.0 - 0.3 * a * settle * (1.0 - cov)
             * (1.0 - smoothstep(0.0, uSnow * 0.5, -above))
             * step(0.12, below.b);
    col = mix(col, vec4(min(white, 1.0), 1.0), cov * step(0.01, settle));
  }
`,
};

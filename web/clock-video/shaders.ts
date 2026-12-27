// SPDX-License-Identifier: Apache-2.0
// The rendered Photo Clock's shaders: a photo's layers moved apart by how
// far away they are, the glass between them, and the packing of a finished
// frame for the video encoder.

export const QUAD = `#version 300 es
in vec2 p; out vec2 s; out vec2 at; uniform vec2 size;
void main() {
  s = vec2(p.x * .5 + .5, .5 - p.y * .5) * size;
  at = p * .5 + .5;
  gl_Position = vec4(p, 0, 1);
}`;

/** One photo's camera and layers, shared by the passes below. `org`/`ext`:
    where the photo lies on screen; `cam`: x, y in -1..1; `amt`: how far
    this photo may move (prep.py judge). */
const PHOTO = `#version 300 es
precision highp float;
in vec2 s; out vec4 o;
uniform sampler2D plate, subj, depth, bulb, halo;
uniform vec2 size, org, ext, cam; uniform vec4 clip;
uniform float e, amt, slide, hasSubj;
uniform vec3 tw;
const float DF = .62;
float zoom(float d) {
  return (1. + .09 * amt) * (1. + .13 * mix(.55, 1., amt) * e * (.25 + d));
}
vec2 inv(vec2 x, float d) {
  vec2 c = size * .5;
  return (x - vec2(slide, 0) - c - cam * 135. * amt * (d - DF)) / zoom(d) + c;
}
vec2 uvOf(vec2 q) { return (q - org) / ext; }
bool outside() { return s.x < clip.x || s.x >= clip.z; }
vec2 subjAt() {
  vec2 q = inv(s, .75);
  for (int i = 0; i < 7; i++)
    q = inv(s, mix(.75, texture(depth, uvOf(q)).g, .55));
  return uvOf(q);
}
`;

export const BACK =
  PHOTO +
  `void main() {
  if (outside()) discard;
  vec2 q = inv(s, .3);
  for (int i = 0; i < 8; i++) q = inv(s, texture(depth, uvOf(q)).r);
  vec2 u = uvOf(q);
  vec3 c = texture(plate, u).rgb;
  vec3 b = texture(bulb, u).rgb, h = texture(halo, u).rgb;
  c *= 1. - .34 * dot(b, 1. - tw);
  c += vec3(1., .74, .42) * dot(h, tw) * .20;
  o = vec4(c, 1);
}`;

export const FRONT =
  PHOTO +
  `void main() {
  if (outside() || hasSubj < .5) discard;
  o = texture(subj, subjAt());
}`;

/** The subject's soft shade on the glass behind it, multiplied in. */
export const SHADE =
  PHOTO +
  `uniform float deep;
void main() {
  if (outside() || hasSubj < .5) discard;
  vec2 u = subjAt(); float sh = 0.;
  for (int i = 0; i < 12; i++) {
    float a = float(i) * 2.39996;
    vec2 d = vec2(cos(a), sin(a)) * sqrt((float(i) + .5) / 12.) * 26.;
    sh += textureLod(subj, u + (d - vec2(5., 12.)) / ext, 4.).a;
  }
  o = vec4(1. - deep * sh / 12.);
}`;

/** A picture laid on the screen in a box (px), moved with the camera. */
export const GLASS = `#version 300 es
precision highp float;
in vec2 s; out vec4 o;
in vec2 at; uniform sampler2D tex, shade; uniform vec4 box; uniform vec3 xf;
void main() {
  vec2 u = ((s - xf.xy) / xf.z - box.xy) / box.zw;
  if (any(lessThan(u, vec2(0))) || any(greaterThan(u, vec2(1)))) discard;
  o = texture(tex, u);
  o.rgb *= texture(shade, at).r;
}`;

export const MOTE_V = `#version 300 es
in vec4 m; in vec4 n; out float al;
uniform float t, e, slide; uniform vec2 cam, size;
void main() {
  float d = m.z;
  vec2 q = m.xy + vec2(sin(t * n.x + n.y) * 26. + t * n.z,
                       cos(t * n.x * .8 + n.y * 2.) * 18. - t * 5. * n.w);
  q = mod(q + 60., size + 120.) - 60.;
  vec2 c = size * .5;
  vec2 s = (q - c) * 1.09 * (1. + .13 * e * (.25 + d)) + c
         + cam * 135. * (d - .62) + vec2(slide, 0);
  gl_Position = vec4(s.x / c.x - 1., 1. - s.y / c.y, 0, 1);
  gl_PointSize = m.w;
  al = (.5 + .5 * sin(t * (.5 + n.x) + n.y * 5.)) * (.35 + .65 * n.w);
}`;
export const MOTE_F = `#version 300 es
precision highp float;
in float al; out vec4 o; uniform float k;
void main() {
  float r = length(gl_PointCoord * 2. - 1.);
  float a = smoothstep(1., .55, r) * (.7 + .3 * smoothstep(.4, .95, r));
  o = vec4(vec3(1., .78, .5) * a * al * k, 0);
}`;

/** The finished frame as NV12 (BT.709, video range), four bytes a texel: a
    third of the bytes to read back, and what the encoder wants. A trace of
    noise keeps dark gradients from banding. */
export const PACK = `#version 300 es
precision highp float;
out vec4 o; uniform sampler2D tex; uniform vec2 size; uniform float t;
float h1(vec2 p) {
  vec3 q = fract(vec3(p.xyx) * .1031); q += dot(q, q.yzx + 33.33);
  return fract((q.x + q.y) * q.z);
}
vec3 px(vec2 p) {  // p: screen px, y down
  vec3 c = texelFetch(tex, ivec2(p.x, size.y - 1. - p.y), 0).rgb;
  vec2 v = (p - size * .5) / (size * .5);
  c *= 1. - .10 * smoothstep(.5, 1.7, dot(v, v));
  return c + (h1(p + fract(t * 7.13) * 517.) + h1(p + 91. + fract(t * 3.77) * 311.) - 1.) * 1.3 / 255.;
}
float Y(vec3 c) { return (16. + 219. * dot(clamp(c, 0., 1.), vec3(.2126, .7152, .0722))) / 255.; }
vec2 UV(vec3 c) {
  c = clamp(c, 0., 1.); float y = dot(c, vec3(.2126, .7152, .0722));
  return (128. + 224. * vec2((c.b - y) / 1.8556, (c.r - y) / 1.5748)) / 255.;
}
vec2 quad(vec2 p) {
  return UV((px(p) + px(p + vec2(1, 0)) + px(p + vec2(0, 1)) + px(p + 1.)) * .25);
}
void main() {
  vec2 g = floor(gl_FragCoord.xy); float x = g.x * 4.;
  if (g.y < size.y)
    o = vec4(Y(px(vec2(x, g.y))), Y(px(vec2(x + 1., g.y))),
             Y(px(vec2(x + 2., g.y))), Y(px(vec2(x + 3., g.y))));
  else {
    float y = (g.y - size.y) * 2.;
    o = vec4(quad(vec2(x, y)), quad(vec2(x + 2., y)));
  }
}`;

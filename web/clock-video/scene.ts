// SPDX-License-Identifier: Apache-2.0
// Draws the Photo Clock as it is at any moment, for tools that turn it into
// video (render.py): photos whose layers move apart as the camera drifts,
// with the live clock's own glass (web lib/glassDigits) bending them.
// Everything is worked out from the time alone, so a minute comes out the
// same however and wherever it's drawn. See docs/CLOCK_VIDEO.md.
import { must } from "./must";
import { GlassDigits, type SlotView } from "../src/lib/glassDigits";
import {
  bakeShapeOff,
  findLight,
  flowOff,
  LOOKS,
  type Figures,
  type Look,
  type LookName,
  type RGB,
  type Shape,
} from "../src/lib/glass";
import {
  bestSpot,
  clearOfFaces,
  coverPenalty,
  figuresCovered,
  fit,
  lumaFrom,
  lumaIn,
  maskFrom,
  MAX_HIDDEN,
  MAX_HIDDEN_DIGIT,
  spotOffset,
  tooTightToMove,
  type FigureBox,
  type Face,
  type Luma,
  type Mask,
  type Spot,
} from "../src/lib/photoClockGeometry";
import { SWIPE_MS, swipeProgress } from "../src/lib/swipeCurve";
import {
  BACK,
  FRONT,
  GLASS,
  MOTE_F,
  MOTE_V,
  PACK,
  QUAD,
  SHADE,
} from "./shaders";

/** The clock as the display laid it out (its own px), sent by it. */
export interface Spec {
  width: number;
  height: number;
  /** Figures: font-family, weight, size and tracking, px. */
  family: string;
  weight: number;
  size: number;
  spacing: number;
  /** The figures' line box: its height, and its top on screen. */
  line_height: number;
  top: number;
  /** What a picture frame (and string lights) hide each side. */
  fx: number;
  fy: number;
  glass: LookName;
  opacity: number;
  /** #rrggbb, "auto", or null for clear glass. */
  tint: string | null;
  depth: boolean;
  transition: "swipe" | "fade";
}

export interface Meta {
  key: string;
  w: number;
  h: number;
  depth: [number, number];
  move: number;
  subject: boolean;
  bulbs: number;
  tint: string | null;
  faces: Face[];
}

/** A photo's turn: when it's fully on (s), for how long, and which way the
    camera goes. */
export interface Turn {
  meta: Meta;
  at: number;
  dir: 1 | -1;
}

interface Loaded {
  meta: Meta;
  tex: Record<"plate" | "subj" | "depth" | "bulb" | "halo", WebGLTexture>;
  org: [number, number];
  ext: [number, number];
  shift: [number, number];
  tucked: boolean;
  glare: number;
  light: { x: number; y: number; rgb: RGB };
  tint: RGB | null;
}

const W = 1920;
const H = 1200;
/** The glass's depth when it stands behind the subject, and before it. */
const BEHIND = 0.56;
const BEFORE = 0.95;
const FADE_MS = 1200;
const OFF: SlotView = {
  on: 0,
  toUv: new Float32Array([1, 0, 0, 0, 1, 0, 0, 0, 1]),
  light: [0, -1],
  lightRgb: [255, 255, 255],
  tint: null,
  glare: 0,
};
const mix = (a: number, b: number, k: number) => a + (b - a) * k;
const smooth = (x: number) => x * x * (3 - 2 * x);
const hexRgb = (h: string | null): RGB | null =>
  h && /^#[0-9a-f]{6}$/i.test(h)
    ? ([1, 3, 5].map((i) => parseInt(h.slice(i, i + 2), 16)) as RGB)
    : null;

async function image(url: string): Promise<HTMLImageElement> {
  const i = new Image();
  i.src = url;
  await i.decode();
  return i;
}

/** How far the camera has gone through a photo's `hold`: steady, eased
    only a little at each end. */
export function travel(x: number): number {
  const c = Math.min(1, Math.max(0, x));
  return 0.75 * c + 0.25 * (0.5 - 0.5 * Math.cos(Math.PI * c));
}

export class Scene {
  private gl: WebGL2RenderingContext;
  private canvas: HTMLCanvasElement;
  private glassEl: HTMLCanvasElement;
  private glass: GlassDigits;
  private progs: Record<string, WebGLProgram> = {};
  private locs = new Map<string, WebGLUniformLocation | null>();
  private quad!: WebGLVertexArrayObject;
  private motes!: WebGLVertexArrayObject;
  private glassTex: WebGLTexture;
  private frame: { fbo: WebGLFramebuffer; tex: WebGLTexture };
  private packed: { fbo: WebGLFramebuffer; tex: WebGLTexture };
  private shade: { fbo: WebGLFramebuffer; tex: WebGLTexture };
  private look: Look;
  private spec: Spec;
  private fig: Figures | null = null;
  private box = { left: 0, top: 0, width: 0, height: 0 };
  private loaded = new Map<string, Promise<Loaded>>();
  private blank: WebGLTexture;
  readonly renderer: string;

  constructor(spec: Spec) {
    // Drawn at 1920 across whatever the display's own size.
    const k = W / spec.width;
    this.spec = { ...spec, width: W, height: H };
    for (const f of [
      "size",
      "spacing",
      "line_height",
      "top",
      "fx",
      "fy",
    ] as const)
      this.spec[f] = spec[f] * k;
    this.look = LOOKS[spec.glass];
    this.canvas = document.createElement("canvas");
    this.canvas.width = W;
    this.canvas.height = H;
    this.glassEl = document.createElement("canvas");
    document.body.append(this.canvas, this.glassEl);
    const gl = this.canvas.getContext("webgl2", {
      alpha: false,
      antialias: false,
      preserveDrawingBuffer: true,
    });
    const glass = GlassDigits.create(this.glassEl);
    if (!gl || !glass) throw new Error("no WebGL2");
    this.gl = gl;
    this.glass = glass;
    const info = gl.getExtension("WEBGL_debug_renderer_info");
    this.renderer = String(
      gl.getParameter(info ? info.UNMASKED_RENDERER_WEBGL : gl.RENDERER),
    );
    for (const [n, v, f] of [
      ["back", QUAD, BACK],
      ["front", QUAD, FRONT],
      ["shade", QUAD, SHADE],
      ["glass", QUAD, GLASS],
      ["pack", QUAD, PACK],
      ["mote", MOTE_V, MOTE_F],
    ] as const)
      this.progs[n] = this.program(v, f);
    this.buffers();
    this.blank = this.texture(null, 1, 1);
    this.glassTex = this.texture(null, 1, 1);
    this.frame = this.target(W, H);
    this.packed = this.target(W / 4, (H * 3) / 2);
    this.shade = this.target(W / 4, H / 4);
  }

  // ── WebGL plumbing ──────────────────────────────────────────────────────

  private program(v: string, f: string): WebGLProgram {
    const gl = this.gl;
    const p = gl.createProgram();
    for (const [t, src] of [
      [gl.VERTEX_SHADER, v],
      [gl.FRAGMENT_SHADER, f],
    ] as const) {
      const s = must(gl.createShader(t));
      gl.shaderSource(s, src);
      gl.compileShader(s);
      if (!gl.getShaderParameter(s, gl.COMPILE_STATUS))
        throw new Error(gl.getShaderInfoLog(s) ?? "shader");
      gl.attachShader(p, s);
    }
    ["p", "m", "n"].forEach((a, i) => {
      gl.bindAttribLocation(p, i, a);
    });
    gl.linkProgram(p);
    if (!gl.getProgramParameter(p, gl.LINK_STATUS))
      throw new Error(gl.getProgramInfoLog(p) ?? "link");
    return p;
  }

  private buffers(): void {
    const gl = this.gl;
    const vao = (
      data: Float32Array,
      at: [number, number, number, number][],
    ) => {
      const a = gl.createVertexArray();
      gl.bindVertexArray(a);
      gl.bindBuffer(gl.ARRAY_BUFFER, gl.createBuffer());
      gl.bufferData(gl.ARRAY_BUFFER, data, gl.STATIC_DRAW);
      for (const [loc, n, stride, off] of at) {
        gl.enableVertexAttribArray(loc);
        gl.vertexAttribPointer(loc, n, gl.FLOAT, false, stride, off);
      }
      return a;
    };
    this.quad = vao(new Float32Array([-1, -1, 1, -1, -1, 1, 1, 1]), [
      [0, 2, 0, 0],
    ]);
    let seed = 7;
    const rnd = () => (seed = (seed * 16807) % 2147483647) / 2147483647;
    const d = new Float32Array(70 * 8);
    for (let i = 0; i < 70; i++) {
      const near = i >= 58;
      d.set(
        [
          rnd() * W,
          rnd() * H,
          near ? 0.95 : 0.2 + rnd() * 0.3,
          near ? 9 + rnd() * 12 : 3 + rnd() * 7,
          0.15 + rnd() * 0.35,
          rnd() * 6.28,
          (rnd() - 0.5) * 8,
          rnd(),
        ],
        i * 8,
      );
    }
    this.motes = vao(d, [
      [1, 4, 32, 0],
      [2, 4, 32, 16],
    ]);
  }

  private texture(
    src: TexImageSource | null,
    w = 0,
    h = 0,
    mip = false,
  ): WebGLTexture {
    const gl = this.gl;
    const t = gl.createTexture();
    gl.activeTexture(gl.TEXTURE0);
    gl.bindTexture(gl.TEXTURE_2D, t);
    if (src)
      gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, gl.RGBA, gl.UNSIGNED_BYTE, src);
    else
      gl.texImage2D(
        gl.TEXTURE_2D,
        0,
        gl.RGBA8,
        w,
        h,
        0,
        gl.RGBA,
        gl.UNSIGNED_BYTE,
        null,
      );
    this.params(mip);
    return t;
  }

  private params(mip: boolean): void {
    const gl = this.gl;
    const T = gl.TEXTURE_2D;
    gl.texParameteri(T, gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE);
    gl.texParameteri(T, gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE);
    gl.texParameteri(T, gl.TEXTURE_MAG_FILTER, gl.LINEAR);
    gl.texParameteri(
      T,
      gl.TEXTURE_MIN_FILTER,
      mip ? gl.LINEAR_MIPMAP_LINEAR : gl.LINEAR,
    );
    if (mip) gl.generateMipmap(T);
  }

  private target(w: number, h: number) {
    const gl = this.gl;
    const tex = this.texture(null, w, h);
    const fbo = gl.createFramebuffer();
    gl.bindFramebuffer(gl.FRAMEBUFFER, fbo);
    gl.framebufferTexture2D(
      gl.FRAMEBUFFER,
      gl.COLOR_ATTACHMENT0,
      gl.TEXTURE_2D,
      tex,
      0,
    );
    gl.bindFramebuffer(gl.FRAMEBUFFER, null);
    return { fbo, tex };
  }

  /** Start a pass: its program, and its uniforms by name (a texture goes to
      the next free unit). */
  private use(
    name: string,
    u: Record<string, number | readonly number[] | WebGLTexture>,
  ): void {
    const gl = this.gl;
    const p = must(this.progs[name]);
    gl.useProgram(p);
    let unit = 0;
    for (const [k, v] of Object.entries(u)) {
      const id = `${name}.${k}`;
      if (!this.locs.has(id)) this.locs.set(id, gl.getUniformLocation(p, k));
      const l = this.locs.get(id) ?? null; // unused by the shader: null, a no-op
      if (typeof v === "number") gl.uniform1f(l, v);
      else if (Array.isArray(v)) {
        if (v.length === 1) gl.uniform1fv(l, v);
        else if (v.length === 2) gl.uniform2fv(l, v);
        else if (v.length === 3) gl.uniform3fv(l, v);
        else gl.uniform4fv(l, v);
      } else {
        gl.activeTexture(gl.TEXTURE0 + unit);
        gl.bindTexture(gl.TEXTURE_2D, v);
        gl.uniform1i(l, unit++);
      }
    }
  }

  private fill(): void {
    this.gl.bindVertexArray(this.quad);
    this.gl.drawArrays(this.gl.TRIANGLE_STRIP, 0, 4);
  }

  // ── The time ────────────────────────────────────────────────────────────

  private figures(text: string, wide: string): Figures {
    const s = this.spec;
    const c = must(document.createElement("canvas").getContext("2d"));
    const font = (n: number) => `${s.weight} ${n}px ${s.family}`;
    c.font = font(s.size);
    const span = (t: string) =>
      Array.from(t).reduce(
        (a, ch) =>
          a + c.measureText(/\d/.test(ch) ? "0" : ch).width + s.spacing,
        0,
      );
    // Wide faces shrink to 92% of what the frame leaves, as on the display.
    const k = Math.min(1, ((W - 2 * s.fx) * 0.92) / span(wide));
    const pad = s.size * k * 0.3;
    const w = span(wide) * k;
    const h = s.line_height * k;
    const top = s.top + (s.line_height - h) / 2;
    return {
      left: W / 2 - w / 2 - pad,
      top: top - pad,
      width: w + 2 * pad,
      height: h + 2 * pad,
      cx: W / 2,
      cy: top + h / 2,
      text,
      font,
      size: s.size * k,
      spacing: s.spacing * k,
    };
  }

  private boxOf(f: Figures): FigureBox {
    const pad = f.size * 0.3;
    return { w: f.width - 2 * pad, h: f.height - 2 * pad, top: f.top + pad };
  }

  private next: { shape: Shape; box: Scene["box"] } | null = null;

  /** Get a minute ready: the figures `was`, about to pour into `now` when
      turn() is called. Both are laid in the wider one's box. */
  async minute(was: string, now: string): Promise<void> {
    await document.fonts.load(
      `${this.spec.weight} 100px ${this.spec.family}`,
      was,
    );
    const wide = was.length > now.length ? was : now;
    const [a, b] = [this.figures(was, wide), this.figures(now, wide)];
    // The glass is one canvas over the figures; where they stand comes from
    // the photo (Loaded.shift), so it's always drawn at the centre spot.
    const box = { left: a.left, top: a.top, width: a.width, height: a.height };
    const [sa, sb] = await Promise.all([
      bakeShapeOff(a, this.look),
      bakeShapeOff(b, this.look),
    ]);
    if (!sa || !sb) throw new Error("no figures");
    this.glass.setShape(this.glassEl, sa);
    this.glass.stage(sb);
    const job = this.glass.flowJob();
    const flow = job && (await flowOff(job));
    if (flow) this.glass.setFlow(sb, flow);
    this.fig = b;
    this.box = box;
    this.next = { shape: sb, box };
  }

  turn(): void {
    if (!this.next) return;
    const { shape, box } = this.next;
    this.glass.setShape(this.glassEl, shape, { from: box, to: box });
    this.next = null;
  }

  // ── The photos ──────────────────────────────────────────────────────────

  /** Let go of every photo but these, and start loading what's missing. */
  keep(metas: Meta[]): void {
    const want = new Set(metas.map((m) => m.key));
    for (const [k, p] of this.loaded)
      if (!want.has(k)) {
        this.loaded.delete(k);
        void p.then(
          (l) => {
            for (const t of Object.values(l.tex))
              if (t !== this.blank) this.gl.deleteTexture(t);
          },
          () => undefined,
        );
      }
    for (const m of metas)
      if (!this.loaded.has(m.key)) {
        const p = this.load(m);
        p.catch(() => undefined); // told by ready()
        this.loaded.set(m.key, p);
      }
  }

  /** Wait for photos keep() is loading. */
  async ready(metas: Meta[]): Promise<void> {
    await Promise.all(metas.map((m) => must(this.loaded.get(m.key))));
  }

  private async load(meta: Meta): Promise<Loaded> {
    const gl = this.gl;
    const at = (f: string) => `/layers/${meta.key}/${f}`;
    const [plate, subj, bulb, halo, depth] = await Promise.all([
      image(at("plate.jpg")),
      meta.subject ? image(at("subject.webp")) : null,
      meta.bulbs ? image(at("bulb.png")) : null,
      meta.bulbs ? image(at("halo.png")) : null,
      fetch(at("depth.bin")).then((r) => r.arrayBuffer()),
    ]);
    const small = (src: CanvasImageSource, w: number, h: number) => {
      const c = document.createElement("canvas");
      c.width = w;
      c.height = h;
      const x = must(c.getContext("2d", { willReadFrequently: true }));
      x.imageSmoothingQuality = "high";
      x.drawImage(src, 0, 0, w, h);
      return x.getImageData(0, 0, w, h).data;
    };
    const mh = Math.round((96 * meta.h) / meta.w);
    const mask: Mask | null = subj
      ? maskFrom(small(subj, 96, mh), 96, mh)
      : null;
    // Where the photo lies: the live clock's own crop.
    const lay = () =>
      fit(
        mask ?? { w: 96, h: mh, alpha: new Uint8Array(0), top: 0.5, mid: 0.5 },
        W,
        H,
      );
    let lie = lay();
    const ext: [number, number] = [96 * lie.scale, mh * lie.scale];
    let org: [number, number] = mask
      ? [lie.x, lie.y]
      : [(W - ext[0]) / 2, (H - ext[1]) / 2];
    // How bright it is, and where it's calm, as the screen shows it.
    const lh = Math.round((96 * H) / W);
    let lum = this.lumaOf(plate, subj, org, ext, lh);
    const whole = this.lumaOf(plate, subj, [0, 0], [W, (W * mh) / 96], mh);
    const { shift, tucked, crop } = this.stand(meta, mask, lum, whole);
    if (mask && crop) {
      mask.crop = crop;
      lie = lay();
      org = [lie.x, lie.y];
      lum = this.lumaOf(plate, subj, org, ext, lh);
    }
    // Only the part the camera can see goes to the GPU: a tall photo is
    // mostly cropped away.
    const keep = 0.1 * H;
    const y0 = Math.max(0, (-org[1] - keep) / ext[1]);
    const y1 = Math.min(1, (H - org[1] + keep) / ext[1]);
    const part = (i: HTMLImageElement): Promise<ImageBitmap> => {
      const top = Math.round(y0 * i.naturalHeight);
      return createImageBitmap(
        i,
        0,
        top,
        i.naturalWidth,
        Math.round(y1 * i.naturalHeight) - top,
        { premultiplyAlpha: "premultiply" },
      );
    };
    const up = async (i: HTMLImageElement | null, mip: boolean) => {
      if (!i) return this.blank;
      const b = await part(i);
      const t = this.texture(b, 0, 0, mip);
      b.close();
      return t;
    };
    const [dw, dh] = meta.depth;
    const r0 = Math.round(y0 * dh);
    const rows = Math.round(y1 * dh) - r0;
    const dt = gl.createTexture();
    gl.activeTexture(gl.TEXTURE0);
    gl.bindTexture(gl.TEXTURE_2D, dt);
    gl.texImage2D(
      gl.TEXTURE_2D,
      0,
      gl.RG16F,
      dw,
      rows,
      0,
      gl.RG,
      gl.HALF_FLOAT,
      new Uint16Array(depth, r0 * dw * 4, rows * dw * 2),
    );
    this.params(false);
    const tex = {
      plate: await up(plate, true),
      subj: await up(subj, true),
      bulb: await up(bulb, false),
      halo: await up(halo, false),
      depth: dt,
    };
    const f = this.boxOf(must(this.fig));
    const light = findLight(plate, meta.key);
    const tint = this.spec.tint === "auto" ? meta.tint : this.spec.tint;
    return {
      meta,
      tex,
      org: [org[0], org[1] + y0 * ext[1]],
      ext: [ext[0], (y1 - y0) * ext[1]],
      shift,
      tucked,
      glare: lumaIn(lum, W, H, {
        left: W / 2 - f.w / 2 + shift[0],
        top: f.top + shift[1],
        width: f.w,
        height: f.h,
      }).luma,
      light: {
        x: org[0] + light.u * ext[0],
        y: org[1] + light.v * ext[1],
        rgb: light.rgb,
      },
      tint: hexRgb(tint),
    };
  }

  private lumaOf(
    plate: HTMLImageElement,
    subj: HTMLImageElement | null,
    org: [number, number],
    ext: [number, number],
    lh: number,
  ): Luma {
    const c = document.createElement("canvas");
    c.width = 96;
    c.height = lh;
    const x = must(c.getContext("2d", { willReadFrequently: true }));
    const k = 96 / W;
    for (const i of [plate, subj])
      if (i) x.drawImage(i, org[0] * k, org[1] * k, ext[0] * k, ext[1] * k);
    return lumaFrom(x.getImageData(0, 0, 96, lh).data, 96, lh);
  }

  /** Where the time stands over a photo, whether it goes behind its subject,
      and the crop that takes, if not the photo's own: the live clock's
      rules, at the camera's half-way zoom. */
  private stand(
    meta: Meta,
    mask: Mask | null,
    lum: Luma,
    whole: Luma,
  ): {
    shift: [number, number];
    tucked: boolean;
    crop: [number, number] | null;
  } {
    const f = this.boxOf(must(this.fig));
    const screen = { width: W, height: H, fx: this.spec.fx, fy: this.spec.fy };
    const text = must(this.fig).text;
    let m = this.spec.depth ? mask : null;
    const z =
      ((1 + 0.09 * meta.move) * (1 + 0.065)) / (1 + 0.065 * (0.25 + BEHIND));
    const at = (s: Spot) => {
      const [dx, dy] = spotOffset(s, f, screen);
      return {
        left: W / 2 + dx - f.w / 2,
        top: f.top + dy,
        width: f.w,
        height: f.h,
      };
    };
    const hidden = (s: Spot) => {
      // The figures' box as it falls on the unzoomed photo.
      const b = at(s);
      return figuresCovered(
        must(m),
        W,
        H,
        {
          left: (b.left - W / 2) / z + W / 2,
          top: (b.top - H / 2) / z + H / 2,
          width: b.width / z,
          height: b.height / z,
        },
        text,
      );
    };
    const calm = tooTightToMove(screen, f, false)
      ? "centre"
      : bestSpot(
          false,
          (s) =>
            lumaIn(lum, W, H, at(s)).busy + (m ? coverPenalty(hidden(s)) : 0),
        );
    const clear = clearOfFaces(
      { mask: m, luma: whole, faces: meta.faces, zoom: z },
      screen,
      f,
      text,
      calm,
    );
    const spot = clear?.spot ?? calm;
    if (m && clear) m = { ...m, crop: clear.crop };
    const hid = m ? hidden(spot) : { all: 1, worst: 1 };
    return {
      shift: spotOffset(spot, f, screen),
      tucked: hid.all < MAX_HIDDEN && hid.worst < MAX_HIDDEN_DIGIT,
      crop: clear?.crop ?? null,
    };
  }

  // ── A frame ─────────────────────────────────────────────────────────────

  /** The clock at `t` (s) with these photos on: one, or mid-change two (the
      later one second), each up for `hold` s. Left in the frame target. */
  async draw(t: number, on: Turn[], hold: number): Promise<void> {
    const gl = this.gl;
    const shown = await Promise.all(
      on.map(async (turn) => ({
        turn,
        l: must(await this.loaded.get(turn.meta.key)),
      })),
    );
    const last = must(shown.at(-1));
    const fade = this.spec.transition === "fade";
    const span = (fade ? FADE_MS : SWIPE_MS) / 1000;
    // Mid-change: how much of the screen the new photo has.
    const p =
      shown.length < 2
        ? 1
        : fade
          ? smooth(Math.min(1, Math.max(0, (t - last.turn.at) / span)))
          : swipeProgress((t - last.turn.at) / span);
    const views = shown.map(({ turn, l }, i) => {
      const e = travel((t - turn.at) / (hold + span));
      const amt = l.meta.move;
      const slide = fade ? 0 : i === shown.length - 1 ? W * (1 - p) : -W * p;
      return {
        l,
        e,
        amt,
        slide,
        alpha: fade && i > 0 ? p : 1,
        cam: [turn.dir * (-1 + 2 * e), 0.32 * Math.sin(Math.PI * e) - 0.16] as [
          number,
          number,
        ],
      };
    });
    const tw = [0, 1, 2].map(
      (i) =>
        0.5 +
        0.5 *
          Math.sin((t % 86400) * (0.9 + 0.23 * i) + i * 2.1) *
          (0.7 + 0.3 * Math.sin((t % 86400) * 0.37 + i)),
    );
    const layer = (v: (typeof views)[number], name: string, more = {}) => {
      this.use(name, {
        plate: v.l.tex.plate,
        subj: v.l.tex.subj,
        depth: v.l.tex.depth,
        bulb: v.l.tex.bulb,
        halo: v.l.tex.halo,
        size: [W, H],
        org: v.l.org,
        ext: v.l.ext,
        cam: v.cam,
        clip: [v.slide, 0, v.slide + W, H],
        e: v.e,
        amt: v.amt,
        slide: v.slide,
        hasSubj: v.l.meta.subject ? 1 : 0,
        tw,
        ...more,
      });
      this.fill();
    };
    const over = (a: number) => {
      gl.enable(gl.BLEND);
      if (a < 1) {
        gl.blendColor(a, a, a, a);
        gl.blendFunc(gl.CONSTANT_ALPHA, gl.ONE_MINUS_CONSTANT_ALPHA);
      } else gl.blendFunc(gl.ONE, gl.ONE_MINUS_SRC_ALPHA);
    };
    // What's behind the glass (a subject the time stands before included),
    // on the canvas, for the glass to bend.
    gl.viewport(0, 0, W, H);
    gl.bindFramebuffer(gl.FRAMEBUFFER, null);
    gl.disable(gl.BLEND);
    const behind = () => {
      for (const v of views) {
        gl.disable(gl.BLEND);
        if (v.alpha < 1) over(v.alpha);
        layer(v, "back");
        if (!v.l.tucked && v.alpha === 1) {
          over(1);
          layer(v, "front");
        }
      }
    };
    behind();
    this.glass.setPhoto(0, this.canvas);
    // The glass rides the camera at its own depth; between two photos it
    // glides from one's place to the other's.
    const places = views.map((v) => {
      const d = v.l.tucked ? BEHIND : BEFORE;
      const z = 1 + 0.13 * mix(0.55, 1, v.amt) * v.e * (0.25 + BEHIND);
      return {
        z,
        x: v.cam[0] * 135 * v.amt * (Math.min(d, 0.8) - 0.62) + v.l.shift[0],
        y: v.cam[1] * 135 * v.amt * (Math.min(d, 0.8) - 0.62) + v.l.shift[1],
        v,
      };
    });
    const a = must(places[0]);
    const b = must(places.at(-1));
    const k = places.length > 1 ? smooth(p) : 1;
    const z = mix(a.z, b.z, k);
    const tx = W / 2 + mix(a.x, b.x, k) - (W / 2) * z;
    // Zoomed in, the figures keep clear of the top of the screen.
    const ink = this.boxOf(must(this.fig)).top;
    const ty = Math.max(
      H / 2 + mix(a.y, b.y, k) - (H / 2) * z,
      Math.min(ink, H * 0.045) - ink * z,
    );
    const lamp = (s: typeof a) => {
      const f = must(this.fig);
      const x =
        s.v.l.light.x + (-900 + 1800 * s.v.e) * s.v.amt - f.cx - s.v.l.shift[0];
      const y = Math.min(s.v.l.light.y, -260) - f.cy;
      const n = Math.hypot(x, y) || 1;
      return [x / n, y / n] as const;
    };
    const [la, lb] = [lamp(a), lamp(b)];
    const lx = mix(la[0], lb[0], k);
    const ly = mix(la[1], lb[1], k);
    const ln = Math.hypot(lx, ly) || 1;
    const rgb = (x: RGB, y: RGB) =>
      x.map((c, i) => mix(c, must(y[i]), k)) as RGB;
    const [ta, tb] = [a.v.l.tint, b.v.l.tint];
    this.glass.draw(this.box, this.look, this.spec.opacity, [
      {
        on: 1,
        toUv: new Float32Array([z / W, 0, 0, 0, z / H, 0, tx / W, ty / H, 1]),
        light: [lx / ln, ly / ln],
        lightRgb: rgb(a.v.l.light.rgb, b.v.l.light.rgb),
        tint: ta && tb ? rgb(ta, tb) : k > 0.5 ? tb : ta,
        glare: mix(a.v.l.glare, b.v.l.glare, k),
      },
      OFF,
    ]);
    gl.activeTexture(gl.TEXTURE0);
    gl.bindTexture(gl.TEXTURE_2D, this.glassTex);
    gl.pixelStorei(gl.UNPACK_PREMULTIPLY_ALPHA_WEBGL, true);
    gl.texImage2D(
      gl.TEXTURE_2D,
      0,
      gl.RGBA,
      gl.RGBA,
      gl.UNSIGNED_BYTE,
      this.glassEl,
    );
    gl.pixelStorei(gl.UNPACK_PREMULTIPLY_ALPHA_WEBGL, false);
    // The picture: the same again, the glass, and whoever stands before it.
    gl.bindFramebuffer(gl.FRAMEBUFFER, this.frame.fbo);
    gl.disable(gl.BLEND);
    behind();
    // The shade those before it cast on the glass alone, not on the photo.
    const casting = views.filter((v) => v.l.tucked && v.alpha === 1);
    gl.bindFramebuffer(gl.FRAMEBUFFER, this.shade.fbo);
    gl.viewport(0, 0, W / 4, H / 4);
    gl.clearColor(1, 1, 1, 1);
    gl.clear(gl.COLOR_BUFFER_BIT);
    gl.enable(gl.BLEND);
    gl.blendFunc(gl.DST_COLOR, gl.ZERO);
    for (const v of casting) layer(v, "shade", { deep: 0.38 });
    gl.bindFramebuffer(gl.FRAMEBUFFER, this.frame.fbo);
    gl.viewport(0, 0, W, H);
    over(1);
    this.use("glass", {
      tex: this.glassTex,
      shade: this.shade.tex,
      box: [this.box.left, this.box.top, this.box.width, this.box.height],
      xf: [tx, ty, z],
      size: [W, H],
    });
    this.fill();
    for (const v of casting) layer(v, "front");
    for (const v of views) {
      if (!v.l.meta.bulbs) continue;
      gl.blendFunc(gl.ONE, gl.ONE);
      this.use("mote", {
        t: t % 3600,
        e: v.e,
        cam: v.cam,
        size: [W, H],
        slide: v.slide,
        k: 0.1 * v.alpha,
      });
      gl.bindVertexArray(this.motes);
      gl.drawArrays(gl.POINTS, 58, 12);
    }
    gl.disable(gl.BLEND);
    gl.bindFramebuffer(gl.FRAMEBUFFER, null);
  }

  /** Frames on their way back from the GPU, oldest first. Asking for one
      and waiting for it holds the page until the GPU is done, and it's also
      encoding: so ask, draw on, and collect it a few frames later. */
  private coming: { pbo: WebGLBuffer; done: WebGLSync; frame: number }[] = [];
  private pbos: WebGLBuffer[] = [];

  /** Ask for the drawn frame as NV12. */
  ask(t: number, frame: number): void {
    const gl = this.gl;
    gl.bindFramebuffer(gl.FRAMEBUFFER, this.packed.fbo);
    gl.viewport(0, 0, W / 4, (H * 3) / 2);
    this.use("pack", { tex: this.frame.tex, size: [W, H], t: t % 1000 });
    this.fill();
    let pbo = this.pbos.pop();
    if (pbo) gl.bindBuffer(gl.PIXEL_PACK_BUFFER, pbo);
    else {
      pbo = gl.createBuffer();
      gl.bindBuffer(gl.PIXEL_PACK_BUFFER, pbo);
      gl.bufferData(gl.PIXEL_PACK_BUFFER, FRAME_BYTES, gl.STREAM_READ);
    }
    gl.readPixels(0, 0, W / 4, (H * 3) / 2, gl.RGBA, gl.UNSIGNED_BYTE, 0);
    gl.bindBuffer(gl.PIXEL_PACK_BUFFER, null);
    gl.bindFramebuffer(gl.FRAMEBUFFER, null);
    const done = must(gl.fenceSync(gl.SYNC_GPU_COMMANDS_COMPLETE, 0));
    gl.flush();
    this.coming.push({ pbo, done, frame });
  }

  get asked(): number {
    return this.coming.length;
  }

  /** The oldest frame asked for, into `into`; its number. */
  async collect(into: Uint8Array): Promise<number> {
    const gl = this.gl;
    const { pbo, done, frame } = must(this.coming.shift());
    while (gl.clientWaitSync(done, 0, 0) === gl.TIMEOUT_EXPIRED)
      await new Promise<void>((r) => {
        const c = new MessageChannel();
        c.port1.onmessage = () => {
          c.port1.close();
          r();
        };
        c.port2.postMessage(0);
      });
    gl.deleteSync(done);
    gl.bindBuffer(gl.PIXEL_PACK_BUFFER, pbo);
    gl.getBufferSubData(gl.PIXEL_PACK_BUFFER, 0, into);
    gl.bindBuffer(gl.PIXEL_PACK_BUFFER, null);
    this.pbos.push(pbo);
    return frame;
  }

  /** The drawn frame as a picture, for looking at. */
  still(): string {
    const gl = this.gl;
    const px = new Uint8Array(W * H * 4);
    gl.bindFramebuffer(gl.FRAMEBUFFER, this.frame.fbo);
    gl.readPixels(0, 0, W, H, gl.RGBA, gl.UNSIGNED_BYTE, px);
    gl.bindFramebuffer(gl.FRAMEBUFFER, null);
    const c = document.createElement("canvas");
    c.width = W;
    c.height = H;
    const d = new ImageData(W, H);
    for (let y = 0; y < H; y++)
      d.data.set(px.subarray((H - 1 - y) * W * 4, (H - y) * W * 4), y * W * 4);
    for (let i = 3; i < d.data.length; i += 4) d.data[i] = 255;
    must(c.getContext("2d")).putImageData(d, 0, 0);
    return c.toDataURL("image/jpeg", 0.92);
  }

  /** What was decided about a photo, for the log and the tests. */
  async about(key: string) {
    const l = await this.loaded.get(key);
    return l && { tucked: l.tucked, shift: l.shift, glare: l.glare };
  }
}

export const FRAME_BYTES = (W * H * 3) / 2;
export const CHANGE_S = { swipe: SWIPE_MS / 1000, fade: FADE_MS / 1000 };

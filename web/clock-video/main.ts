// SPDX-License-Identifier: Apache-2.0
// The page render.py drives: one Scene, and a minute of it at a time sent
// back as raw frames over a WebSocket.
import { must } from "./must";
import "../src/styles/fonts.css";
import { formatClock } from "../src/lib/format";
import { pickNext } from "../src/lib/photoPick";
import type { Photo } from "@pineda-web/protocol";
import { Post } from "./post";
import {
  CHANGE_S,
  FRAME_BYTES,
  Scene,
  type Meta,
  type Spec,
  type Turn,
} from "./scene";

interface Minute {
  /** Seconds since 1970 at its first frame. */
  start: number;
  seconds: number;
  fps: number;
  was: string;
  now: string;
  hold: number;
  turns: { meta: Meta; at: number; dir: 1 | -1 }[];
}

/** Frames drawn before the first of them is collected. */
const AHEAD = 4;

let scene: Scene | null = null;
let ice: Promise<unknown> | null = null;
const real = performance.now.bind(performance);
let fake: number | null = null;
performance.now = () => fake ?? real();
Object.defineProperty(window, "devicePixelRatio", { get: () => 1.5 });

/** The photos on at `t`: the last turn begun, and the one before it while
    that's still on its way out. */
function onAt(turns: Turn[], t: number, change: number): Turn[] {
  let i = turns.length - 1;
  while (i > 0 && must(turns[i]).at > t) i--;
  return i > 0 && t - must(turns[i]).at < change
    ? [must(turns[i - 1]), must(turns[i])]
    : [must(turns[i])];
}

const api = {
  open(spec: Spec): string {
    scene = new Scene(spec);
    // Christmas glass fetches its shader the first time it's drawn.
    ice = new Promise((r) => setTimeout(r, spec.glass === "liquid" ? 0 : 1500));
    fades = spec.transition;
    return scene.renderer;
  },

  /** The figures at a moment (ms), as the display writes them. */
  figures(at: number, hour24: boolean): string {
    const { hh, mm } = formatClock(new Date(at), hour24);
    return `${hh}:${mm}`;
  },

  /** The live clock's own choice of the photo after `was`; its name. */
  pick(photos: Photo[], was: string, recent: string[], at: number) {
    const i = photos.findIndex((p) => p.name === was);
    const n = pickNext(photos, i, recent, new Date(at), null, null);
    return photos[n]?.name ?? null;
  },

  /** Draw a minute; `url`, where its frames go, or null to only draw
      `stills` (seconds into it), returned as data URLs. */
  async minute(m: Minute, url: string | null, stills: number[] = []) {
    const s = must(scene);
    const change = CHANGE_S[fades];
    fake = null;
    await s.minute(m.was, m.now);
    const t0 = real();
    const post = url ? new Post(FRAME_BYTES) : null;
    if (post) await post.open(must(url));
    const shots: string[] = [];
    const wanted = new Set(stills.map((x) => Math.round(x * m.fps)));
    const n = Math.round(m.seconds * m.fps);
    const turned = m.was !== m.now;
    let waited = 0;
    let began = false;
    for (let f = 0; f < n; f++) {
      if (!url && f > 0 && !wanted.has(f) && f > 1.3 * m.fps) continue;
      const t = m.start + f / m.fps;
      const on = onAt(m.turns, t, change);
      // The next one loads while these are drawn, well before its turn.
      const next = m.turns.find((x) => x.at > t && x.at < t + 9);
      s.keep([...on, ...(next ? [next] : [])].map((x) => x.meta));
      await s.ready(on.map((x) => x.meta));
      // The glass times its pour by the page's clock: give it the video's.
      fake = 1e6 + (f * 1000) / m.fps;
      if (!began) {
        await s.draw(t, on, m.hold);
        fake = null;
        await ice;
        fake = 1e6;
        if (turned) s.turn();
        began = true;
      }
      await s.draw(t, on, m.hold);
      if (post) {
        s.ask(t, f);
        while (s.asked > (f < n - 1 ? AHEAD : 0)) {
          const w0 = real();
          const b = await post.buffer();
          waited += real() - w0;
          const got = await s.collect(new Uint8Array(b, 4));
          post.send(b, got);
        }
      }
      if (wanted.has(f)) shots.push(s.still());
    }
    await post?.close();
    fake = null;
    const about = await Promise.all(m.turns.map((x) => s.about(x.meta.key)));
    return { ms: real() - t0, waited, frames: n, shots, about };
  },
};
let fades: "swipe" | "fade" = "swipe";

// Told what to do over a socket of its own rather than by a debugger: one
// attached would copy every frame sent, and take as long as drawing it.
const orders = new WebSocket(`ws://${location.host}/orders`);
orders.onmessage = async (e: MessageEvent<string>) => {
  const { id, call, args } = JSON.parse(e.data) as {
    id: number;
    call: keyof typeof api;
    args: unknown[];
  };
  try {
    const said = await (api[call] as (...a: unknown[]) => unknown)(...args);
    orders.send(JSON.stringify({ id, said }));
  } catch (err) {
    orders.send(JSON.stringify({ id, error: String(err) }));
  }
};
const tell = (error: string) => {
  if (orders.readyState === WebSocket.OPEN)
    orders.send(JSON.stringify({ error }));
};
addEventListener("error", (e) => {
  tell(e.message);
});
addEventListener("unhandledrejection", (e) => {
  tell(String(e.reason));
});

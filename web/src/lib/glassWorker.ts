// SPDX-License-Identifier: Apache-2.0
/**
 * The costly part of a minute's glass bake (lib/glass.ts bakeShapeOff),
 * off the main thread: the distance fields, the lens, the melt field and,
 * where the worker has an OffscreenCanvas, the shadows. The page draws the
 * figures (it has the fonts) and sends their coverage; this sends back the
 * packed textures. And a melt's flow (lib/glassField.ts flowField).
 */

import type { FlowJob, WorkerJob, WorkerResult } from "./glass";
import { castShadows, flowField, lens, packShape, toHalf } from "./glassField";
import { iceTile } from "./iceTile";

type Job =
  | ({ kind: "bake"; id: number } & WorkerJob)
  | ({ kind: "flow"; id: number } & FlowJob)
  | { kind: "ice"; id: number; size: number };

self.onmessage = (e: MessageEvent<Job>) => {
  if (e.data.kind === "ice") {
    const tile = iceTile(e.data.size);
    (self as unknown as Worker).postMessage({ id: e.data.id, tile }, [
      tile.buffer,
    ]);
    return;
  }
  if (e.data.kind === "flow") {
    const { id, a, b, W, H, rects, half, cap } = e.data;
    const u = flowField(a, b, W, H, rects, half, cap);
    const flow = new Uint16Array(u.length);
    for (let i = 0; i < u.length; i++) flow[i] = toHalf(u[i]!);
    (self as unknown as Worker).postMessage({ id, flow }, [flow.buffer]);
    return;
  }
  const { id, A, W, H, dpr, size, look } = e.data;
  const l = lens(A, W, H, size, look, true);
  let sh: Uint8ClampedArray | null = null;
  if (typeof OffscreenCanvas === "function") {
    try {
      const figs = new OffscreenCanvas(W, H);
      const fx = figs.getContext("2d");
      const shadow = new OffscreenCanvas(W, H);
      const shx = shadow.getContext("2d", { willReadFrequently: true });
      if (fx && shx) {
        const img = new ImageData(W, H);
        const d = img.data;
        for (let i = 0; i < W * H; i++) {
          d[i * 4] = d[i * 4 + 1] = d[i * 4 + 2] = 255;
          d[i * 4 + 3] = Math.round(A[i]! * 255);
        }
        fx.putImageData(img, 0, 0);
        castShadows(shx, figs, W, H, dpr, look);
        sh = shx.getImageData(0, 0, W, H).data;
      }
    } catch {
      sh = null;
    }
  }
  const { geo, aux } = packShape(
    A,
    l,
    sh ?? new Uint8ClampedArray(W * H * 4),
    W,
    H,
  );
  const out: WorkerResult & { id: number } = {
    id,
    r: l.r,
    half: l.half,
    geo,
    aux,
    field: l.field,
    shadowed: sh !== null,
  };
  const moved: Transferable[] = [geo.buffer, aux.buffer];
  if (l.field) moved.push(l.field.sd.buffer, l.field.tex.buffer);
  (self as unknown as Worker).postMessage(out, moved);
};

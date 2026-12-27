// SPDX-License-Identifier: Apache-2.0
// Frames on their way out of the page. Sending one (3.4 MB) holds a thread
// for about 20 ms, five times what drawing it takes, so a few workers do it,
// each on its own socket; the frame's number goes first (studio.py puts
// them back in order). Buffers come back to be used again.

export class Post {
  private workers: Worker[] = [];
  private free: ArrayBuffer[] = [];
  private made = 0;
  private wake: (() => void) | null = null;
  private out = 0;
  private broken = false;

  constructor(
    private readonly bytes: number,
    private readonly most = 9,
  ) {}

  async open(url: string, lanes = 3): Promise<void> {
    await Promise.all(
      Array.from({ length: lanes }, async () => {
        const w = new Worker(new URL("./postWorker.ts", import.meta.url), {
          type: "module",
        });
        this.workers.push(w);
        await new Promise<void>((ok, no) => {
          w.onmessage = (e: MessageEvent<string>) => {
            if (e.data === "open") ok();
            else no(new Error("socket"));
          };
          w.postMessage(url);
        });
        w.onmessage = (e: MessageEvent<ArrayBuffer | string>) => {
          if (typeof e.data === "string") this.broken = true;
          else {
            this.free.push(e.data);
            this.out--;
          }
          this.wake?.();
        };
      }),
    );
  }

  private async wait(): Promise<void> {
    if (this.broken) throw new Error("socket closed");
    await new Promise<void>((r) => (this.wake = r));
  }

  /** An empty buffer: its frame's number, then its pixels. */
  async buffer(): Promise<ArrayBuffer> {
    while (!this.free.length && this.made >= this.most) await this.wait();
    if (this.broken) throw new Error("socket closed");
    return this.free.pop() ?? (this.made++, new ArrayBuffer(4 + this.bytes));
  }

  send(b: ArrayBuffer, frame: number): void {
    new DataView(b).setUint32(0, frame);
    this.out++;
    must(this.workers[frame % this.workers.length]).postMessage(b, [b]);
  }

  async close(): Promise<void> {
    while (this.out > 0) await this.wait();
    for (const w of this.workers) w.terminate();
  }
}
import { must } from "./must";

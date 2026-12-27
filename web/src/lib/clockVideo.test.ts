// SPDX-License-Identifier: Apache-2.0
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { ClockVideoStatus } from "@pineda-web/protocol";
import { ClockVideoPlayer, paceFor, photoAt, pieceAt } from "./clockVideo";

const M = 30_000_000;
const minute = (m: number, name = "a") => ({
  minute: m,
  pieces: Array.from({ length: 31 }, (_, i) => 100 + i * 10),
  turns: [
    { at: m * 60 - 6, name: `${name}0` },
    { at: m * 60 + 6, name: `${name}1` },
  ],
});
const status = (...ms: number[]): ClockVideoStatus => ({
  enabled: true,
  job: "0123456789abcdef",
  piece_s: 2,
  minutes: ms.map((m) => minute(m)),
});

describe("pieceAt", () => {
  it("finds the bytes for a moment", () => {
    const p = pieceAt([minute(M)], 2, M * 60 + 5.5);
    expect(p).toMatchObject({ index: 2, from: 120, to: 130 });
    expect(p?.ends).toBe(M * 60 + 6);
    expect(pieceAt([minute(M)], 2, M * 60 + 59.99)?.index).toBe(29);
  });
  it("has nothing for a minute not drawn", () => {
    expect(pieceAt([minute(M)], 2, M * 60 + 60)).toBeNull();
    expect(pieceAt([minute(M)], 2, M * 60 - 0.01)).toBeNull();
  });
});

describe("paceFor", () => {
  it("leaves it alone in step, and never runs far off", () => {
    expect(paceFor(0.02)).toBe(1);
    expect(paceFor(0.1)).toBeGreaterThan(1);
    expect(paceFor(-0.1)).toBeLessThan(1);
    expect(paceFor(99)).toBe(1.05);
  });
});

it("says which photo is on", () => {
  expect(photoAt([minute(M)], M * 60)).toBe("a0");
  expect(photoAt([minute(M)], M * 60 + 7)).toBe("a1");
  expect(photoAt([], M * 60)).toBeNull();
});

/** A video element and buffer that do as they're told. */
class FakeBuffer extends EventTarget {
  timestampOffset = 0;
  got: number[] = [];
  buffered = { length: 0, start: () => 0, end: () => 0 };
  appendBuffer(b: ArrayBuffer): void {
    this.got.push(b.byteLength);
    queueMicrotask(() => this.dispatchEvent(new Event("updateend")));
  }
  remove(): void {
    queueMicrotask(() => this.dispatchEvent(new Event("updateend")));
  }
}
let buffer: FakeBuffer;
class FakeSource extends EventTarget {
  static isTypeSupported = () => true;
  constructor() {
    super();
    queueMicrotask(() => this.dispatchEvent(new Event("sourceopen")));
  }
  addSourceBuffer = () => (buffer = new FakeBuffer());
}

describe("ClockVideoPlayer", () => {
  let now = 0;
  let el: Record<string, unknown> & { currentTime: number; paused: boolean };
  let shows: boolean[];
  let troubles: string[];
  let said: ClockVideoStatus;
  let fetched: [number, number, number][];
  let failing = false;
  let moving = true;
  let player: ClockVideoPlayer;

  const run = async (s: number): Promise<void> => {
    for (let i = 0; i < s * 4; i++) {
      now += 0.25;
      if (!el.paused && moving) el.currentTime += 0.25;
      await vi.advanceTimersByTimeAsync(250);
    }
  };

  beforeEach(() => {
    vi.useFakeTimers();
    vi.stubGlobal("MediaSource", FakeSource);
    vi.stubGlobal(
      "URL",
      Object.assign(URL, {
        createObjectURL: () => "blob:x",
        revokeObjectURL: () => undefined,
      }),
    );
    now = M * 60 + 10;
    failing = false;
    moving = true;
    shows = [];
    troubles = [];
    fetched = [];
    said = status(M, M + 1);
    el = {
      currentTime: 0,
      paused: true,
      readyState: 4,
      seeking: false,
      playbackRate: 1,
      error: null,
      play: () => {
        el.paused = false;
        return Promise.resolve();
      },
      pause: () => (el.paused = true),
      load: () => undefined,
      removeAttribute: () => undefined,
    };
    player = new ClockVideoPlayer(el as unknown as HTMLVideoElement, {
      ask: () => Promise.resolve(said),
      fetch: (_job, m, from, to) => {
        if (failing) return Promise.reject(new Error("HTTP 404"));
        fetched.push([m, from, to]);
        return Promise.resolve(new ArrayBuffer(to - from));
      },
      onShow: (on) => shows.push(on),
      onPhoto: () => undefined,
      onTrouble: (what) => troubles.push(what),
      now: () => now * 1000,
    });
    player.start();
  });
  afterEach(() => {
    player.stop();
    vi.useRealTimers();
    vi.unstubAllGlobals();
  });

  it("joins mid-minute, at the piece that's on, header first", async () => {
    await run(4);
    expect(fetched[0]).toEqual([M, 0, 100]);
    expect(fetched[1]).toEqual([M, 150, 160]);
    expect(shows).toEqual([true]);
    expect(Math.abs(el.currentTime - (now - M * 60))).toBeLessThan(0.3);
  });

  it("carries on over the minute, each piece once", async () => {
    await run(65);
    expect(shows).toEqual([true]);
    const next = fetched.filter(([m]) => m === M + 1);
    expect(next[0]).toEqual([M + 1, 0, 100]);
    expect(next[1]).toEqual([M + 1, 100, 110]);
    expect(buffer.timestampOffset).toBe(60);
    const keys = fetched.map((f) => f.join());
    expect(new Set(keys).size).toBe(keys.length);
  });

  it("gives way to the live clock when the next minute never came", async () => {
    said = status(M);
    await run(60);
    expect(shows).toEqual([true, false]);
    expect(troubles).toEqual(["ran dry"]);
  });

  it("waits longer for the decoder's first picture than for later ones", async () => {
    el.readyState = 1;
    await run(6);
    expect(troubles).toEqual([]);
    el.readyState = 4;
    await run(3);
    expect(shows).toEqual([true]);
    el.readyState = 1;
    await run(3);
    expect(troubles).toEqual(["stalled"]);
  });

  it("comes back once there's more", async () => {
    await run(5);
    failing = true;
    await run(12);
    expect(shows).toEqual([true, false]);
    failing = false;
    await run(20);
    expect(shows).toEqual([true, false, true]);
  });

  it("notices a picture that has stopped", async () => {
    await run(5);
    moving = false;
    await run(4);
    expect(shows.at(-1)).toBe(false);
  });

  it("stays away while the live clock has the screen", async () => {
    await run(5);
    player.rest(10_000);
    await run(8);
    expect(shows).toEqual([true, false]);
    await run(8);
    expect(shows).toEqual([true, false, true]);
  });

  it("never starts with nothing drawn, or it off", async () => {
    player.stop();
    said = { ...status(), enabled: false };
    player.start();
    await run(30);
    expect(shows).toEqual([]);
    expect(fetched).toEqual([]);
  });
});

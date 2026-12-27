// SPDX-License-Identifier: Apache-2.0
import { describe, expect, it } from "vitest";
import { ClipPicker, nextClip, struggling } from "./musicVideos";

describe("music videos", () => {
  it("never plays the same clip twice running", () => {
    const clips = ["a", "b", "c"];
    let last: string | null = null;
    for (let i = 0; i < 200; i++) {
      const next = nextClip(clips, last);
      expect(next).not.toBe(last);
      last = next;
    }
    expect(nextClip(["only"], "only")).toBe("only");
    expect(nextClip([], null)).toBeNull();
  });

  it("plays every clip once before any comes round again", () => {
    const picker = new ClipPicker();
    const data = {
      artist: "A",
      slug: "a",
      state: "ready" as const,
      clips: [] as string[],
    };
    data.clips = ["a", "b", "c", "d", "e"];
    let last: string | null = null;
    for (let round = 0; round < 20; round++) {
      const seen = new Set<string>();
      for (let i = 0; i < 5; i++) {
        const next = picker.next(data, last);
        expect(next).not.toBe(last);
        seen.add(next!);
        last = next;
      }
      expect(seen.size).toBe(5);
    }
  });

  it("keeps two clips of one video apart", () => {
    const picker = new ClipPicker();
    const data = {
      artist: "A",
      slug: "a",
      state: "ready" as const,
      clips: ["1a", "1b", "1c", "2a", "2b", "2c"],
      videos: ["v1", "v1", "v1", "v2", "v2", "v2"],
    };
    let last: string | null = null;
    for (let i = 0; i < 300; i++) {
      const next: string = picker.next(data, last)!;
      if (last) expect(next[0]).not.toBe(last[0]);
      last = next;
    }
    // Only one video: it still plays, just not the same clip twice.
    const solo = { ...data, clips: ["1a", "1b"], videos: ["v1", "v1"] };
    expect(picker.next(solo, "1a")).toBe("1b");
  });

  it("brings the playing song's own clips round more often", () => {
    const picker = new ClipPicker();
    const clips = Array.from({ length: 20 }, (_, i) => `c${i}`);
    const data = {
      artist: "A",
      slug: "a",
      state: "ready" as const,
      clips,
      song: ["c0", "c1"],
    };
    let last: string | null = null;
    let hits = 0;
    for (let i = 0; i < 1000; i++) {
      last = picker.next(data, last);
      if (last === "c0" || last === "c1") hits += 1;
    }
    expect(hits).toBeGreaterThan(350); // about half, against 10% by chance
    expect(hits).toBeLessThan(650);
  });

  it("leaves out a clip that wouldn't load, until a new artist", () => {
    const picker = new ClipPicker();
    const data = {
      artist: "A",
      slug: "a",
      state: "ready" as const,
      clips: ["a", "b"],
    };
    picker.drop("b");
    for (let i = 0; i < 20; i++) expect(picker.next(data, "a")).toBe("a");
    picker.drop("a");
    expect(picker.next(data, null)).toBeNull();
    picker.reset();
    expect(picker.next(data, "a")).toBe("b");
  });

  it("calls the Pi struggling past 15% dropped frames", () => {
    const start = { total: 1000, dropped: 10 };
    expect(struggling(start, { total: 1900, dropped: 60 })).toBe(false);
    expect(struggling(start, { total: 1900, dropped: 200 })).toBe(true);
    expect(struggling(start, { total: 1050, dropped: 50 })).toBe(false);
  });
});

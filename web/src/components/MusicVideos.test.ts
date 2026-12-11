// SPDX-License-Identifier: Apache-2.0
import { cleanup, render } from "@testing-library/svelte";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import type { MusicVideosData } from "../lib/musicVideos";
import MusicVideos from "./MusicVideos.svelte";

const data = (clips: string[], extra: Partial<MusicVideosData> = {}) => ({
  artist: "Band",
  slug: "band",
  state: "ready" as const,
  clips,
  ...extra,
});

/** The clip each player holds, and which one is showing: the one on top
    (mid-dissolve the one before it is still up beneath). */
function players(container: HTMLElement) {
  const els = [...container.querySelectorAll("video")];
  return {
    els,
    srcs: els.map((v) => v.getAttribute("src")),
    showing: els
      .find((v) => v.style.opacity === "1" && v.style.zIndex === "1")
      ?.getAttribute("src"),
  };
}

describe("MusicVideos", () => {
  beforeEach(() => {
    vi.useFakeTimers();
    Element.prototype.animate ??= (() => ({
      cancel: () => {},
      finish: () => {},
      onfinish: null,
      addEventListener: () => {},
      removeEventListener: () => {},
    })) as unknown as typeof Element.prototype.animate;
    // jsdom has no media: every clip "loads" at once and plays.
    vi.spyOn(HTMLMediaElement.prototype, "load").mockImplementation(() => {});
    vi.spyOn(HTMLMediaElement.prototype, "pause").mockImplementation(() => {});
    vi.spyOn(HTMLMediaElement.prototype, "play").mockImplementation(() =>
      Promise.resolve(),
    );
    vi.spyOn(HTMLMediaElement.prototype, "readyState", "get").mockReturnValue(
      4,
    );
  });
  afterEach(() => {
    cleanup();
    vi.useRealTimers();
    vi.restoreAllMocks();
  });

  // The schedule: a clip starts in, 1.5 s before the next is due it loads on
  // the other player (once the dissolve before is done), and the next starts
  // in 5.6 s after the last (4 s dissolve in, 1.6 s clear; its own 4 s out
  // ends before the 10 s clip would loop).
  it("loads the next clip early and dissolves to it every 5.6 s", async () => {
    const { container } = render(MusicVideos, {
      mode: "video",
      data: data(["/a", "/b", "/c"]),
    });
    await vi.advanceTimersByTimeAsync(0);
    const first = players(container).showing;
    expect(first).toBeTruthy();

    await vi.advanceTimersByTimeAsync(4_200); // preload: loaded, not shown
    const loaded = players(container);
    expect(loaded.showing).toBe(first);
    expect(loaded.srcs.filter(Boolean)).toHaveLength(2);

    await vi.advanceTimersByTimeAsync(1_500);
    const second = players(container).showing;
    expect(second).toBeTruthy();
    expect(second).not.toBe(first);
    // Mid-dissolve the first is still fully up beneath the second.
    const under = players(container).els.find(
      (v) => v.getAttribute("src")?.endsWith(first!) && v.style.zIndex === "0",
    );
    expect(under?.style.opacity).toBe("1");

    await vi.advanceTimersByTimeAsync(5_600);
    expect(players(container).showing).not.toBe(second);
  });

  it("skips a clip that won't load", async () => {
    const { container } = render(MusicVideos, {
      mode: "video",
      data: data(["/a", "/b"]),
    });
    await vi.advanceTimersByTimeAsync(0);
    const first = players(container).showing!;
    await vi.advanceTimersByTimeAsync(4_200);
    const broken = players(container).els.find((v) => v.style.opacity !== "1")!;
    broken.dispatchEvent(new Event("error"));
    // Only the one good clip is left: it stays on screen, no blank frame.
    await vi.advanceTimersByTimeAsync(20_000);
    expect(players(container).showing).toBe(first);
  });

  it("cuts to the new song's own clip when the track changes", async () => {
    const clips = ["/a", "/b", "/c", "/d", "/e", "/f"];
    const track = { title: "One", artist: "Band" };
    vi.spyOn(Math, "random").mockReturnValue(0); // the song's share comes up
    const view = render(MusicVideos, {
      mode: "video",
      data: data(clips),
      track,
    });
    await vi.advanceTimersByTimeAsync(1_000);
    const before = players(view.container).showing;
    // Song two, whose own video is "/f" (or "/e", if "/f" is showing).
    const own = before === "/f" ? "/e" : "/f";
    await view.rerender({
      mode: "video",
      data: data(clips, { song: [own] }),
      track: { title: "Two", artist: "Band" },
    });
    // Not into the player still dissolving out (the first clip's 4 s fade
    // in ends at 4 s): right after it, long before the next is due.
    await vi.advanceTimersByTimeAsync(3_400);
    expect(players(view.container).showing).toBe(own);
  });

  it("cuts mid-song when the playing song's clips land later", async () => {
    const clips = ["/a", "/b", "/c"];
    const track = { title: "One", artist: "Band" };
    vi.spyOn(Math, "random").mockReturnValue(0);
    const view = render(MusicVideos, {
      mode: "video",
      data: data(clips),
      track,
    });
    await vi.advanceTimersByTimeAsync(1_000);
    const own = "/d";
    await view.rerender({
      mode: "video",
      data: data([...clips, own], { song: [own], focus: true }),
      track,
    });
    await vi.advanceTimersByTimeAsync(3_300); // once the first dissolve is in
    expect(players(view.container).showing).toBe(own);
  });

  it("keeps the cover up until a clip is actually playing", async () => {
    // an archived artist: the clip list is there, the first clip still loading
    vi.spyOn(HTMLMediaElement.prototype, "readyState", "get").mockReturnValue(
      0,
    );
    const { container } = render(MusicVideos, {
      mode: "album_art",
      data: data(["/a", "/b"]),
      track: { title: "Song", artist: "Band", coverRev: 3 },
    });
    await vi.advanceTimersByTimeAsync(0);
    expect(container.querySelector("img.still")).not.toBeNull();
    // it lands: the cover gives way to the clip
    container
      .querySelectorAll("video")
      .forEach((v) => v.dispatchEvent(new Event("canplay")));
    await vi.advanceTimersByTimeAsync(2_500);
    expect(players(container).showing).toBeTruthy();
    expect(container.querySelector(".bg.has-video")).not.toBeNull();
  });

  it("marks .bg as has-video once a clip is playing", async () => {
    const { container } = render(MusicVideos, {
      mode: "video",
      data: data(["/a"]),
    });
    const bg = container.querySelector(".bg");
    await vi.advanceTimersByTimeAsync(0);
    expect(bg?.classList.contains("has-video")).toBe(true);
  });

  it("pauses video playback on outrostart so frame stays visible during transition to clock", async () => {
    const pauseSpy = vi.spyOn(HTMLMediaElement.prototype, "pause");
    const { container } = render(MusicVideos, {
      mode: "video",
      data: data(["/a"]),
    });
    await vi.advanceTimersByTimeAsync(0);
    pauseSpy.mockClear();

    const music = container.querySelector(".music")!;
    music.dispatchEvent(new CustomEvent("outrostart"));
    expect(pauseSpy).toHaveBeenCalled();
  });

  it("releases video sources on outroend when transition to clock finishes", async () => {
    const { container } = render(MusicVideos, {
      mode: "video",
      data: data(["/a"]),
    });
    await vi.advanceTimersByTimeAsync(0);
    const music = container.querySelector(".music")!;
    music.dispatchEvent(new CustomEvent("outroend"));
    const v = container.querySelector("video");
    expect(v?.getAttribute("src")).toBeNull();
  });
});

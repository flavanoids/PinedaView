<!-- SPDX-License-Identifier: Apache-2.0 -->
<!-- The music display: while music plays, the playing artist's music-video
     clips (silent, 10 s, cut on the server: core music_videos.py), shuffled
     and crossfading on two <video>s.

     "album_art": the clips soft and dim behind a big album cover, the clock
     small above it and the track below. The blur is cheap on the Pi: the
     videos play into a small box that's scaled up (a soft upscale) with a
     light blur on the small box, never a blur over a full-screen frame.
     "video": the clips sharp, full screen; the corner music card stays
     (NightClock). Neither shows the time: the music is the point.

     The order (lib/musicVideos ClipPicker): every clip once before repeats,
     never two from one video back to back, and about half from the playing
     song's own video when it has one; a new song cuts to a fresh clip. Each
     clip loads 1.5 s before it's due, and the next is timed from when one
     actually swaps in. A clip that won't load is skipped.

     The dissolve: each new clip fades in over FADE_MS (4 s) on top of the
     one before, which stays fully up beneath it until the fade is done, so
     the picture never dims mid-blend (two half-faded layers over black
     would). Each clip is up for DWELL_MS before the next starts in, so its
     own fade-out ends before the 10 s clip would loop back to its start.

     The wait: in Album Art the cover itself fills the background, drifting
     slowly, until a clip is actually playing (an archived artist's first
     clip can take a few seconds off the NFS share), then the clip fades in
     over it. Before each new artist the cover comes back as the old clips go.

     The Pi guard: reduced motion cuts instead of dissolving, and so does a
     screen dropping too many frames while two clips play (lib/musicVideos);
     the Pi decodes both in hardware, so it dissolves too. The cover's drift
     stays off on the lite tier. -->
<script lang="ts">
  import { fade } from "svelte/transition";
  import GlanceLine from "./GlanceLine.svelte";
  import type { GlanceItem } from "../lib/glance";
  import { untrack } from "svelte";
  import {
    ClipPicker,
    struggling,
    type MusicDisplay,
    type MusicVideosData,
  } from "../lib/musicVideos";
  import { motion, effectiveTier } from "../lib/tier.svelte";
  import { createClient } from "@pineda-web/protocol";
  import { shouldReport } from "../lib/diagnostics";
  import { isPreview } from "../lib/preview.svelte";

  let {
    mode,
    data = null,
    track = null,
    glance = null,
  }: {
    mode: Exclude<MusicDisplay, "off">;
    data?: MusicVideosData | null;
    track?: {
      title?: string;
      artist?: string;
      album?: string;
      source?: string;
      coverRev?: number;
    } | null;
    glance?: GlanceItem[] | null;
  } = $props();

  const CLIP_MS = 10_000;
  /** The next clip loads this long before it's due, so it's ready on time. */
  const PRELOAD_MS = 1_500;
  /** The slow dissolve between clips, a new song's and a new artist's. */
  const FADE_MS = 4_000;
  const ARTIST_FADE_MS = FADE_MS;
  /** From one clip starting in to the next: its fade-in, a moment clear,
      and room for its own fade-out to finish before the clip loops (10 s:
      4 s in + 1.6 s clear + 4 s out = 9.6 s). */
  const DWELL_MS = CLIP_MS - FADE_MS - 400;
  const TRANSITION_FADE_MS = 1_500;
  const RETRY_MS = 1_000;
  /** A new song: wait this long for the server to say which clips are its. */
  const SONG_SETTLE_MS = 700;

  const base = import.meta.env.VITE_API_BASE ?? "";
  const cover = $derived(
    track?.coverRev ? `${base}/api/nowplaying/cover?v=${track.coverRev}` : null,
  );
  // Shown as soon as there are any: a new artist's clips arrive one by one
  // (state "fetching" with clips) and join the shuffle as they land.
  const clips = $derived(data?.clips ?? []);
  const soft = $derived(mode === "album_art");

  // Two players: `front` is showing, the other loads the next clip.
  let players = $state<[HTMLVideoElement | null, HTMLVideoElement | null]>([
    null,
    null,
  ]);
  /** Which players have a clip showing (so an empty one stays clear). */
  let filled = $state<[boolean, boolean]>([false, false]);
  /** Bumped per request: a slow clip that's been overtaken never swaps in. */
  const asked: [number, number] = [0, 0];
  /** Each player's pending "canplay" wait, so a new load can cancel it. */
  const waiting: [(() => void) | null, (() => void) | null] = [null, null];
  let front = $state<0 | 1>(0);
  /** The player kept fully up beneath the one fading in, until it's in. */
  let under = $state<0 | 1 | null>(null);
  /** When the dissolve under way ends (performance.now()); -∞, none. */
  let fadeEnds = -Infinity;
  let fadeMs = $state(FADE_MS);
  /** How fast a player that's going goes: at once beneath a new clip, or
      over a fade when the clips go together (a new artist). */
  let outMs = $state(0);
  let cutsOnly = $state(false);
  const crossfade = $derived(!cutsOnly && !motion.reduced);
  const drift = $derived(!motion.reduced && effectiveTier() !== "lite");
  const hasVideo = $derived(filled[0] || filled[1]);
  const picker = new ClipPicker();
  /** The clip on screen, and the one loaded behind it. */
  let showing: string | null = null;
  let queued: { src: string; ticket: number } | null = null;
  let slug: string | null = null;
  let timer: ReturnType<typeof setTimeout> | undefined;

  const hidden = (): 0 | 1 => (front === 0 ? 1 : 0);

  function unwait(i: 0 | 1): void {
    const fn = waiting[i];
    if (fn) players[i]?.removeEventListener("canplay", fn);
    waiting[i] = null;
  }

  /** Load a clip on the hidden player, without showing it yet. */
  function prepare(src: string): void {
    const i = hidden();
    const el = players[i];
    if (!el) return;
    unwait(i);
    queued = { src, ticket: ++asked[i] };
    const url = base + src;
    if (el.getAttribute("src") === url) {
      el.currentTime = 0;
      return;
    }
    el.src = url;
    el.load();
  }

  // Show the loaded clip once it's actually playing; the old one keeps
  // looping until then, so a slow load never freezes the screen, and is
  // paused once it's faded out. The next clip is timed from this moment.
  function swap(ms: number): void {
    const i = hidden();
    const el = players[i];
    const q = queued;
    if (!el || !q) return schedule();
    // A load that never finishes and never errors: move on regardless.
    clearTimeout(timer);
    timer = setTimeout(step, CLIP_MS);
    const go = (): void => {
      if (q.ticket !== asked[i]) return;
      fadeMs = crossfade ? ms : 0;
      outMs = 0;
      filled[i] = true;
      const was = front;
      const old = players[was];
      // The old clip stays up beneath until the new one is all the way in.
      under = filled[was] && was !== i ? was : null;
      front = i;
      showing = q.src;
      queued = null;
      fadeEnds = performance.now() + fadeMs;
      setTimeout(() => {
        if (front !== i) return;
        if (under === was) under = null;
        old?.pause();
      }, fadeMs + 100);
      schedule();
    };
    const start = (): void => {
      waiting[i] = null;
      if (q.ticket !== asked[i]) return;
      el.play().then(go, () => {
        if (q.ticket === asked[i]) retry();
      });
    };
    if (el.readyState >= 3) {
      start();
    } else {
      unwait(i);
      waiting[i] = start;
      el.addEventListener("canplay", start, { once: true });
    }
  }

  function schedule(): void {
    clearTimeout(timer);
    timer = setTimeout(step, (crossfade ? DWELL_MS : CLIP_MS) - PRELOAD_MS);
  }

  function retry(): void {
    clearTimeout(timer);
    timer = setTimeout(step, RETRY_MS);
  }

  /** Pick the next clip and load it; it swaps in PRELOAD_MS later. */
  function step(): void {
    clearTimeout(timer);
    const next = picker.next(data, showing);
    // With one clip so far it just keeps looping until the next arrives.
    if (!next || next === showing) {
      timer = setTimeout(step, PRELOAD_MS);
      return;
    }
    prepare(next);
    timer = setTimeout(() => swap(FADE_MS), PRELOAD_MS);
  }

  /** Straight to a fresh clip: the first of an artist, or a new song. Not
      mid-dissolve: the player it would load into is still fading out. */
  function cutNow(ms: number): void {
    clearTimeout(timer);
    const wait = fadeEnds + 150 - performance.now();
    if (wait > 0) {
      timer = setTimeout(() => cutNow(ms), wait);
      return;
    }
    const next = picker.next(data, showing);
    if (!next || next === showing) return schedule();
    prepare(next);
    swap(ms);
  }

  /** A clip that won't load (deleted, hidden, a 404): skip it from now on. */
  function failed(i: 0 | 1): void {
    if (i === hidden() && queued) {
      picker.drop(queued.src);
      queued = null;
      asked[i] += 1;
      retry();
    } else if (i === front && showing) {
      picker.drop(showing);
      cutNow(FADE_MS);
    }
  }

  // A new artist: the old one's clips go at once (the cover or the Photo
  // Clock shows through), and its first clip fades in the moment it lands.
  let started: string | null = null;
  $effect(() => {
    const now = data?.slug ?? null;
    if (now === slug) return;
    slug = now;
    started = null;
    showing = null;
    queued = null;
    picker.reset();
    clearTimeout(timer);
    asked[0] += 1;
    asked[1] += 1;
    unwait(0);
    unwait(1);
    fadeMs = crossfade ? ARTIST_FADE_MS : 0;
    outMs = fadeMs;
    under = null;
    fadeEnds = -Infinity;
    filled = [false, false];
    const fading = players.slice();
    setTimeout(() => fading.forEach((p) => p?.pause()), fadeMs + 100);
  });
  $effect(() => {
    if (!slug || !clips.length || started === slug) return;
    started = slug;
    untrack(() => cutNow(ARTIST_FADE_MS));
  });

  // A new song by the same artist: cut to a fresh clip, from its own video
  // when it has one (the server marks those a moment after the track).
  let heard: { title: string | null; artist: string | null } | null = null;
  let settle: ReturnType<typeof setTimeout> | undefined;
  $effect(() => {
    const now = { title: track?.title ?? null, artist: track?.artist ?? null };
    const was = heard;
    heard = now;
    if (!was || was.title === now.title || was.artist !== now.artist) return;
    const at = slug;
    clearTimeout(settle);
    settle = setTimeout(() => {
      settle = undefined;
      if (slug === at && started === at && showing) cutNow(FADE_MS);
    }, SONG_SETTLE_MS);
  });

  // If the playing song's own clips arrive mid-track (e.g. on-demand fetch),
  // cut to one immediately.
  let hadSong = $state(false);
  $effect(() => {
    const hasSong = Boolean(data?.song && data.song.length > 0);
    if (hasSong && !hadSong && showing && started === slug && !settle) {
      cutNow(FADE_MS);
    }
    hadSong = hasSong;
  });

  // The Pi guard: too many dropped frames over 30 s → hard cuts from then on.
  // Each window is also a report (lib/diagnostics): the first few after a
  // load, and any that trips the guard.
  $effect(() => {
    const el = players[0];
    if (!el || !("getVideoPlaybackQuality" in el)) return;
    let before = { total: 0, dropped: 0 };
    const id = setInterval(() => {
      const q = [players[0], players[1]].reduce(
        (sum, p) => {
          const m = p?.getVideoPlaybackQuality();
          return {
            total: sum.total + (m?.totalVideoFrames ?? 0),
            dropped: sum.dropped + (m?.droppedVideoFrames ?? 0),
          };
        },
        { total: 0, dropped: 0 },
      );
      const bad = struggling(before, q);
      if (bad) cutsOnly = true;
      report(before, q, bad);
      before = q;
    }, 30_000);
    return () => clearInterval(id);
  });

  const reporter = createClient(base);
  function report(
    before: { total: number; dropped: number },
    now: { total: number; dropped: number },
    bad: boolean,
  ): void {
    const total = now.total - before.total;
    const dropped = now.dropped - before.dropped;
    if (isPreview || total <= 0 || !shouldReport("clips", bad)) return;
    const pct = Math.round((dropped / total) * 1000) / 10;
    void reporter.reportMotion({
      what: "clips",
      anomaly: bad,
      frames: total,
      ms: 30_000,
      fps: Math.round((total / 30) * 10) / 10,
      p50: 0,
      p95: 0,
      worst: 0,
      detail:
        `dropped=${dropped}/${total} (${pct}%) mode=${mode} ` +
        `dissolve=${crossfade ? FADE_MS : 0}ms cuts=${cutsOnly ? "yes" : "no"} ` +
        `tier=${effectiveTier()}`,
    });
  }

  // Tell the rest of the page which music display is up (the corner music
  // card is bigger over full-screen video).
  $effect(() => {
    const root = document.documentElement;
    root.dataset.musicVideo = mode;
    return () => delete root.dataset.musicVideo;
  });

  // Keep the current frame frozen during fade-out so the video transitions
  // smoothly into the background clock default instead of flashing black.
  let leaving = false;
  function onoutrostart(): void {
    leaving = true;
    clearTimeout(timer);
    clearTimeout(settle);
    for (const p of players) {
      p?.pause();
    }
  }

  function onoutroend(): void {
    for (const p of players) {
      if (!p) continue;
      p.removeAttribute("src");
      p.load();
    }
  }

  // Let the decoders go when this closes without an outro.
  $effect(() => () => {
    clearTimeout(timer);
    clearTimeout(settle);
    if (!leaving) {
      for (const p of players) {
        if (!p) continue;
        p.pause();
        p.removeAttribute("src");
        p.load();
      }
    }
  });
</script>

<div
  class="music"
  class:soft
  in:fade={{ duration: motion.reduced ? 0 : TRANSITION_FADE_MS }}
  out:fade={{ duration: motion.reduced ? 0 : TRANSITION_FADE_MS }}
  {onoutrostart}
  {onoutroend}
  aria-hidden={mode === "video" ? "true" : undefined}
>
  <div
    class="bg"
    class:has-video={hasVideo}
    style:transition-duration="{crossfade ? TRANSITION_FADE_MS : 0}ms"
  >
    {#if soft && cover && !hasVideo}
      <img
        class="layer still"
        class:drift
        src={cover}
        alt=""
        transition:fade={{ duration: crossfade ? ARTIST_FADE_MS : 0 }}
      />
    {/if}
    {#each [0, 1] as i (i)}
      <video
        class="layer"
        bind:this={players[i]}
        muted
        loop
        playsinline
        preload="auto"
        disablepictureinpicture
        onerror={() => failed(i as 0 | 1)}
        style:opacity={filled[i] && (front === i || under === i) ? 1 : 0}
        style:z-index={front === i ? 1 : 0}
        style:transition-duration="{front === i ? fadeMs : outMs}ms"
      ></video>
    {/each}
  </div>
  {#if soft}
    <div class="dim"></div>
    <div class="stage">
      {#if cover}
        <img class="art" src={cover} alt="Album art" />
      {:else}
        <div class="art blank" aria-hidden="true">♪</div>
      {/if}
      <div class="info">
        <div class="title">{track?.title ?? ""}</div>
        <div class="by">
          {[
            track?.artist,
            track?.album,
            // Heard on the turntable (Antigua's kitchen-mic listener).
            track?.source?.toLowerCase() === "vinyl" ? "On vinyl" : null,
          ]
            .filter(Boolean)
            .join(" · ")}
        </div>
      </div>
    </div>
    {#if glance?.length}
      <GlanceLine items={glance} />
    {/if}
  {/if}
</div>

<style>
  .music {
    position: fixed;
    inset: 0;
    z-index: 11;
    overflow: hidden;
    pointer-events: none;
    container-type: size;
  }
  .music.soft {
    background: #000;
  }
  .bg {
    position: absolute;
    inset: 0;
    background: transparent;
    transition-property: background-color;
    transition-timing-function: ease-in-out;
  }
  .bg.has-video {
    background: #000;
  }
  @media (prefers-reduced-motion: reduce) {
    .bg {
      transition: none;
    }
  }
  .layer {
    position: absolute;
    inset: 0;
    width: 100%;
    height: 100%;
    object-fit: cover;
    transition-property: opacity;
    transition-timing-function: ease-in-out;
  }
  /* The wait: a slow push-in on the cover (transform only, compositor). */
  .still.drift {
    animation: drift 24s ease-in-out infinite alternate;
  }
  @keyframes drift {
    from {
      transform: scale(1);
    }
    to {
      transform: scale(1.12) translate(1.5%, -1%);
    }
  }
  @media (prefers-reduced-motion: reduce) {
    .still.drift {
      animation: none;
    }
  }
  /* Album Art: the clips play into a quarter-size box that's scaled up
     four times — a soft upscale. No filter: see the note at the top. */
  .soft .bg {
    inset: auto;
    left: 50%;
    top: 50%;
    width: 25%;
    height: 25%;
    translate: -50% -50%;
    scale: 4.2;
  }
  .dim {
    position: absolute;
    inset: 0;
    background: radial-gradient(
      ellipse at center,
      rgb(0 0 0 / 0.25),
      rgb(0 0 0 / 0.6)
    );
  }
  .stage {
    position: absolute;
    inset: 0;
    display: flex;
    flex-direction: column;
    align-items: center;
    justify-content: center;
    gap: min(2.6cqh, 28px);
    /* More room above than below: the cover sits a little low. */
    padding: min(11cqh, 110px) 0 min(7cqh, 72px);
    color: #fff;
  }
  .art {
    width: min(65cqh, 50cqi);
    aspect-ratio: 1;
    object-fit: cover;
    border-radius: min(2.4cqh, 22px);
    box-shadow:
      0 30px 80px rgb(0 0 0 / 0.55),
      0 0 0 1px rgb(255 255 255 / 0.08);
  }
  .art.blank {
    display: grid;
    place-items: center;
    font-size: min(16cqh, 140px);
    color: rgb(255 255 255 / 0.5);
    background: rgb(255 255 255 / 0.08);
  }
  .info {
    text-align: center;
    max-width: 76cqi;
  }
  .title {
    font: 700 min(5cqh, 3.6cqi) / 1.15 var(--font-body, sans-serif);
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
  }
  .by {
    margin-top: 0.35em;
    font: 500 min(3.4cqh, 2.6cqi) / 1.2 var(--font-body, sans-serif);
    color: rgb(255 255 255 / 0.72);
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
  }
</style>

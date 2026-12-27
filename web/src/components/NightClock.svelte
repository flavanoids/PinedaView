<!-- SPDX-License-Identifier: Apache-2.0 -->
<script lang="ts">
  import { fade, fly } from "svelte/transition";
  import { FONTS } from "@pineda-web/tokens";
  import PhotoClock from "../cards/PhotoClock.svelte";
  import RoundPhotoClock from "../cards/RoundPhotoClock.svelte";
  import MiniNowPlaying, {
    miniShowing,
    type MiniTrack,
  } from "./MiniNowPlaying.svelte";
  import MiniTimer from "./MiniTimer.svelte";
  import type { PhotoClockSettings } from "../lib/clockface.svelte";
  import { formatClock } from "../lib/format";
  import { frameX } from "../lib/frame.svelte";
  import { clock } from "../lib/time.svelte";
  import { radarDue, type GlanceItem } from "../lib/glance";
  import { platform } from "../lib/platform.svelte";
  import { prefs } from "../lib/prefs.svelte";
  import Radar from "../cards/Radar.svelte";
  // Loaded when music first plays: kept out of the start-up bundle.
  const loadMusicVideos = () => import("./MusicVideos.svelte");
  import type { MusicVideosData } from "../lib/musicVideos";
  import type HolidayLightsType from "./HolidayLights.svelte";
  import type MusicVideosType from "./MusicVideos.svelte";

  type MusicTrack = {
    title?: string;
    artist?: string;
    album?: string;
    source?: string;
    coverRev?: number;
  };
  import type { ViewModel } from "@pineda-web/protocol";

  let {
    onWake,
    held = false,
    onLeave,
    onSettings,
    font = null,
    color = null,
    photo = false,
    tint = null,
    photoClock,
    weather = null,
    units = "imperial",
    nowPlaying = null,
    timers = [],
    paused = false,
    covered = false,
    glance = null,
    radar = null,
    musicVideos = null,
  }: {
    onWake: () => void;
    /** Shown now, not by the clock: a tap offers a way out instead of a
        peek, which would only bring the clock back. */
    held?: boolean;
    /** Back to the dashboard for good (lets go of the held clock). */
    onLeave?: () => void;
    onSettings?: () => void;
    /** A FONTS id; null keeps the thin serif. */
    font?: string | null;
    /** #rrggbb; null keeps the soft pink. */
    color?: string | null;
    /** Clock only with photos: the Photo Clock, full screen, instead. */
    photo?: boolean;
    /** The Photo Clock's glass tint: #rrggbb, "auto", or null for clear. */
    tint?: string | null;
    photoClock: PhotoClockSettings;
    weather?: import("../cards/types").WeatherData | null;
    units?: string | null;
    /** The AirPlay track (nowPlaying store), for the corner music card. */
    nowPlaying?: MiniTrack | null;
    /** Running timers and alarms, for the corner timer pill. */
    timers?: import("../cards/types").TimerEntry[];
    /** Hold the Photo Clock's current photo (Alternate's handover). */
    paused?: boolean;
    /** Out of sight under something opaque (the controller's menu): the
        minute turns without the melt, which no one would see. */
    covered?: boolean;
    /** The glance line under the Photo Clock (the glance store). */
    glance?: GlanceItem[] | null;
    /** The radar store, for the look just before rain starts. */
    radar?: unknown;
    /** The playing artist's clips (the musicVideos store). */
    musicVideos?: MusicVideosData | null;
  } = $props();

  // The music card fades out on the last track it showed, not on the
  // cleared one play_end leaves behind.
  const musicOn = $derived(miniShowing(nowPlaying));
  let musicCard = $state<HTMLElement | null>(null);
  let timerCard = $state<HTMLElement | null>(null);
  let lastTrack: MiniTrack | null = null;
  const musicTrack = $derived.by(() => {
    if (musicOn) lastTrack = nowPlaying;
    return lastTrack;
  });

  // While music plays, the glass takes the album's colour (the server works
  // it out once per cover, mqtt.py); the photo's own tint comes back after.
  const playingTint = $derived(
    prefs.music_colours && musicOn
      ? ((nowPlaying as { tint?: string | null } | null)?.tint ?? null)
      : null,
  );
  const glassTint = $derived(playingTint ?? tint);

  // Rain about to start: the radar takes over the photo for 20 s, once a
  // spell (lib/glance radarDue). Not while held paused (Alternate's handover).
  const RADAR_SHOW_MS = 20_000;
  let radarShownAt: number | null = null;
  let radarUp = $state(false);
  let radarTimer: ReturnType<typeof setTimeout> | undefined;
  const radarView = $derived({ data: { radar } } as unknown as ViewModel);
  $effect(() => {
    const minute = Math.floor(clock.now.getTime() / 60_000);
    if (!photo || paused || !prefs.radar_flash || !radar || radarUp) return;
    const due = radarDue(glance, new Date(minute * 60_000), radarShownAt);
    if (!due) return;
    radarShownAt = Date.now();
    radarUp = true;
    radarTimer = setTimeout(() => (radarUp = false), RADAR_SHOW_MS);
  });
  $effect(() => () => clearTimeout(radarTimer));

  // While music plays: the album-art or music-video display (Settings →
  // Music display). Album Art shows even before any clips (the cover, soft,
  // behind); Background Music Video waits for clips.
  const musicMode = $derived(prefs.music_display ?? "off");
  const musicShow = $derived(
    photo &&
      musicOn &&
      (musicMode === "album_art" ||
        (musicMode === "video" && (musicVideos?.clips?.length ?? 0) > 0)),
  );
  let MusicVideosComponent = $state<typeof MusicVideosType | null>(null);
  $effect(() => {
    if (musicShow && musicMode !== "off" && !MusicVideosComponent) {
      void loadMusicVideos().then((mod) => {
        MusicVideosComponent = mod.default;
      });
    }
  });

  // The string lights, fetched only by a screen that has them up.
  let Lights = $state<typeof HolidayLightsType | null>(null);
  $effect(() => {
    if (photo && photoClock.lights !== "off" && !Lights)
      void import("./HolidayLights.svelte").then((m) => (Lights = m.default));
  });

  const stack = $derived(FONTS.find((f) => f.id === font)?.stack);

  // Wide faces (Unbounded, Geist Mono) would run off the sides at the thin
  // serif's size; shrink to 88% of the width a picture frame leaves showing. Re-measured when the face or
  // the digits change, once the face has loaded.
  let timeEl = $state<HTMLSpanElement>();
  let fit = $state(1);
  $effect(() => {
    void stack;
    void parts.hh;
    void parts.mm;
    const el = timeEl;
    if (!el) return;
    let live = true;
    void document.fonts.ready.then(() => {
      if (!live) return;
      const w = el.offsetWidth;
      const shown =
        window.innerWidth - 2 * frameX(window.innerWidth, window.innerHeight);
      fit = w ? Math.min(1, (shown * 0.88) / w) : 1;
    });
    return () => {
      live = false;
    };
  });

  // The way out of a held clock, up for a few seconds after a tap.
  let offering = $state(false);
  let offerTimer: ReturnType<typeof setTimeout> | undefined;
  function tapped(): void {
    if (!held) return onWake();
    clearTimeout(offerTimer);
    offering = !offering;
    if (offering) offerTimer = setTimeout(() => (offering = false), 8000);
  }
  $effect(() => () => clearTimeout(offerTimer));

  const parts = $derived(formatClock(clock.now));
  // The colon breathes with the seconds. Driven by a class the 1 s clock tick
  // flips (a transition, not a CSS animation) so the idle rule that pauses
  // animations after a minute untouched doesn't freeze it mid-fade.
  const lit = $derived(clock.now.getSeconds() % 2 === 0);
  // Creep a few pixels each minute so a screen left on all night never holds
  // the same pixels for five hours.
  const drift = $derived.by(() => {
    const m = clock.now.getHours() * 60 + clock.now.getMinutes();
    return `${((m * 7) % 21) - 10}px, ${((m * 5) % 17) - 8}px`;
  });
</script>

<button
  type="button"
  class="night"
  in:fade={{ duration: 420 }}
  out:fade={{ duration: 240 }}
  aria-label="{parts.time} {parts.ampm}. {held
    ? 'Tap for the dashboard and settings.'
    : 'Tap to show the dashboard.'}"
  onclick={tapped}
>
  {#if photo}
    {#if photoClock.face === "hands"}
      <RoundPhotoClock
        tint={glassTint}
        date={parts.date}
        settings={photoClock}
      />
    {:else}
      <PhotoClock
        {parts}
        {font}
        tint={glassTint}
        settings={photoClock}
        glance={prefs.glance ? glance : null}
        {weather}
        {units}
        avoid={musicOn ? "br" : null}
        panels={[musicCard, timerCard]}
        {paused}
        unseen={covered}
        video={platform.isPi && !musicOn && !radarUp && !covered}
      />
    {/if}
  {:else}
    <span
      class="time"
      bind:this={timeEl}
      style:translate={drift}
      style:scale={fit}
      style:font-family={stack}
      style:color
      aria-hidden="true"
    >
      {parts.hh}<span class="colon" class:lit>:</span>{parts.mm}
    </span>
  {/if}
</button>
{#if MusicVideosComponent && musicShow && musicMode !== "off"}
  <MusicVideosComponent
    mode={musicMode}
    data={musicVideos}
    track={musicTrack as MusicTrack | null}
    {glance}
  />
{/if}
{#if radarUp}
  <div
    class="radar-look"
    in:fade={{ duration: 900 }}
    out:fade={{ duration: 900 }}
    aria-hidden="true"
  >
    <Radar view={radarView} stale={false} hero />
  </div>
{/if}
{#if Lights && photo && photoClock.lights !== "off"}
  <Lights
    kind={photoClock.lights}
    steady={covered || (musicShow && musicMode === "video")}
  />
{/if}
{#if musicOn && musicTrack && !(musicShow && musicMode === "album_art")}
  <MiniNowPlaying track={musicTrack} bind:el={musicCard} />
{/if}
<MiniTimer {timers} bind:el={timerCard} />
{#if offering}
  <div
    class="way-out"
    role="group"
    aria-label="Clock only"
    transition:fly={{ y: 20, duration: 220 }}
  >
    <button type="button" class="primary" onclick={onLeave}
      >Back to dashboard</button
    >
    {#if onSettings}
      <button type="button" onclick={onSettings}
        ><span aria-hidden="true">⚙</span> Settings</button
      >
    {/if}
  </div>
{/if}

<style>
  .night {
    position: fixed;
    inset: 0;
    display: grid;
    place-items: center;
    padding: 0;
    border: none;
    background: #000;
    cursor: none;
    z-index: 11;
  }
  /* The radar's look before rain: over the photo, under the music card. */
  .radar-look {
    position: fixed;
    inset: 0;
    z-index: 11;
    display: flex;
    pointer-events: none;
    background: #000;
  }
  .radar-look :global(> *) {
    flex: 1;
    border-radius: 0;
  }
  .way-out {
    position: fixed;
    left: 50%;
    bottom: 2.5rem;
    translate: -50% 0;
    z-index: 12;
    display: flex;
    gap: 0.75rem;
    padding: 0.6rem;
    border-radius: 999px;
    background: rgb(0 0 0 / 0.55);
    backdrop-filter: blur(12px);
    box-shadow: 0 0.5rem 2rem rgb(0 0 0 / 0.4);
  }
  .way-out button {
    min-height: 3rem;
    padding: 0 1.4rem;
    border: none;
    border-radius: 999px;
    font: 600 1.1rem var(--font-body, sans-serif);
    color: #fff;
    background: rgb(255 255 255 / 0.14);
  }
  .way-out .primary {
    color: #000;
    background: #fff;
  }
  .time {
    font-family: "Cormorant", var(--font-clock);
    font-weight: 300;
    font-size: min(34vw, 62vh);
    line-height: 1;
    letter-spacing: -0.01em;
    font-variant-numeric: lining-nums proportional-nums;
    color: #f6cfdc;
    /* The minute's burn-in creep glides rather than jumps. */
    transition: translate 1.6s ease-in-out;
  }
  /* Old-style colon sits low; lift it to the figures' middle. */
  .colon {
    display: inline-block;
    translate: 0 -0.08em;
    margin-inline: 0.02em;
    opacity: 0.2;
    transition: opacity 0.9s ease-in-out;
  }
  .colon.lit {
    opacity: 1;
  }
  @media (prefers-reduced-motion: reduce) {
    .way-out {
      animation: none;
    }
    .colon,
    .time {
      transition: none;
    }
    .colon {
      opacity: 1;
    }
  }
</style>

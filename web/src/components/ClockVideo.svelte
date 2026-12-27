<!-- SPDX-License-Identifier: Apache-2.0 -->
<!--
  The Photo Clock as video, over the live one: photos moving in depth behind
  real glass, drawn ahead by a server (docs/CLOCK_VIDEO.md) for a kiosk that
  can't draw it itself. Faded in only while it's in step with the clock.
-->
<script lang="ts">
  import { createClient, type ClockVideoSpec } from "@pineda-web/protocol";
  import { ClockVideoPlayer } from "../lib/clockVideo";

  let {
    spec,
    onshow,
    onphoto,
  }: {
    spec: ClockVideoSpec;
    onshow: (on: boolean) => void;
    onphoto: (name: string) => void;
  } = $props();

  const client = createClient(import.meta.env.VITE_API_URL ?? "");
  const REPORT_MS = 10 * 60_000;
  const FADE_MS = 500;

  let el = $state<HTMLVideoElement>();
  let on = $state(false);

  // Only what it says matters: a new object that says the same would start
  // the video over.
  const asked = $derived(JSON.stringify(spec));

  function report(video: HTMLVideoElement, what: string): void {
    const q = video.getVideoPlaybackQuality();
    void client.reportMotion({
      what: "clock-video",
      anomaly: what !== "",
      frames: q.totalVideoFrames,
      ms: 0,
      fps: 0,
      p50: 0,
      p95: 0,
      worst: 0,
      detail: `dropped=${q.droppedVideoFrames} ${what}`.slice(0, 200),
    });
  }

  $effect(() => {
    const video = el;
    const said = asked;
    if (!video || !ClockVideoPlayer.supported) return;
    const player = new ClockVideoPlayer(video, {
      ask: () => client.askClockVideo(JSON.parse(said) as ClockVideoSpec),
      fetch: async (job, minute, from, to) => {
        const r = await fetch(client.clockVideoUrl(job, minute), {
          headers: { Range: `bytes=${from}-${to - 1}` },
          signal: AbortSignal.timeout(5000),
        });
        if (r.status !== 206) throw new Error(`HTTP ${r.status}`);
        return r.arrayBuffer();
      },
      onShow: (shown) => {
        on = shown;
        onshow(shown);
      },
      onPhoto: onphoto,
      onTrouble: (what) => {
        report(video, what);
      },
    });
    player.start();
    // The controller's swipe is the live clock's: out of its way.
    const onStep = (): void => {
      player.rest(30_000);
    };
    window.addEventListener("pineda:photo-step", onStep);
    const timer = setInterval(() => {
      if (on) report(video, "");
    }, REPORT_MS);
    return () => {
      clearInterval(timer);
      window.removeEventListener("pineda:photo-step", onStep);
      player.stop();
    };
  });
</script>

<video
  class="clock-video"
  class:on
  bind:this={el}
  muted
  playsinline
  disablepictureinpicture
  aria-hidden="true"
  style:--fade="{FADE_MS}ms"
></video>

<style>
  .clock-video {
    position: absolute;
    inset: 0;
    z-index: 3; /* over the cutout, under everything that's read */
    width: 100%;
    height: 100%;
    object-fit: cover;
    opacity: 0;
    transition: opacity var(--fade) ease;
    pointer-events: none;
  }
  .clock-video.on {
    opacity: 1;
  }
</style>

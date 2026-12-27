<!-- SPDX-License-Identifier: Apache-2.0 -->
<script lang="ts">
  import { createClient, type components } from "@pineda-web/protocol";
  import { fade } from "svelte/transition";

  import { dockArrive, dockDepart } from "../lib/balloon";
  import { loadGuess } from "../lib/loadGuess";

  type Takeover = components["schemas"]["Takeover"];
  type Camera = components["schemas"]["CameraTakeover"];

  interface Props {
    takeover: Takeover;
  }
  let { takeover }: Props = $props();

  const client = createClient(import.meta.env.VITE_API_URL ?? "");
  const card = $derived(takeover.card as Camera);
  const src = $derived(
    `/api/cameras/${encodeURIComponent(card.camera)}/stream.mp4`,
  );
  const pipSrc = $derived(
    card.pip_camera
      ? `/api/cameras/${encodeURIComponent(card.pip_camera)}/stream.mp4`
      : undefined,
  );
  // "Identifying…" pulses until whoever's watching names who it is.
  const pending = $derived(card.caption.endsWith("…"));
  const totalMs = $derived(
    Date.parse(takeover.expires_at) - Date.parse(takeover.shown_at),
  );
  const leftMs = $derived(
    Math.max(0, Date.parse(takeover.expires_at) - Date.now()),
  );

  // Fullscreen expansion toggle (Option 3 allows tapping to expand to full screen)
  let isExpanded = $state(false);
  function toggleExpand() {
    isExpanded = !isExpanded;
  }

  // Going away: hold the last frames still, so the Pi isn't decoding two
  // streams while it animates out.
  let pipVideo: HTMLVideoElement | undefined = $state();
  let leaving = $state(false);
  function stopVideos() {
    leaving = true;
    video?.pause();
    pipVideo?.pause();
  }

  function dismiss() {
    stopVideos();
    void client.clearTakeover().catch(() => {});
  }

  // A battery camera takes a moment to wake and start sending, and the
  // stream can drop; keep asking until it plays, for as long as it's up.
  let video: HTMLVideoElement | undefined = $state();
  let live = $state(false);
  // While it connects: a ring and a percentage that follow a guess at the
  // wait (lib/loadGuess), since the camera can't say how far along it is.
  // Restarts if the stream drops and it reconnects.
  let since = $state(performance.now());
  let now = $state(performance.now());
  let done = $state(false); // video arrived: 100%, then the overlay fades
  const percent = $derived(done ? 100 : loadGuess(now - since));
  let played = $state(false); // the video has shown a picture at least once

  // Behind the ring: the camera's latest snapshot (from HA's event push or
  // recent capture), shown crisp and full-frame so the user sees who arrived
  // immediately in <500ms rather than waiting 4-8s for the live video stream.
  let backdrop: HTMLCanvasElement | undefined = $state();
  let hasBackdrop = $state(false);
  $effect(() => {
    const c = backdrop;
    if (!c) return;
    const img = new Image();
    img.onload = () => {
      const ctx = c.getContext("2d");
      if (!ctx || !img.naturalWidth) return;
      c.width = img.naturalWidth;
      c.height = img.naturalHeight;
      ctx.drawImage(img, 0, 0, c.width, c.height);
      hasBackdrop = true;
    };
    // Fresh snapshot cache-buster: uses exact takeover shown_at timestamp or now,
    // ensuring the fresh event snapshot displays immediately.
    const v = Date.parse(takeover.shown_at) || Date.now();
    img.src = `/api/home-cams/${encodeURIComponent(card.camera)}.jpg?v=${v}`;
    return () => (img.onload = null);
  });
  $effect(() => {
    if ((live && !done) || leaving) return;
    const tick = setInterval(() => (now = performance.now()), 100);
    return () => clearInterval(tick);
  });
  $effect(() => {
    const el = video;
    const url = src;
    if (!el) return;
    let retry: ReturnType<typeof setTimeout> | undefined;
    const load = () => {
      live = false;
      done = false;
      since = now = performance.now();
      el.src = `${url}?t=${Date.now()}`;
      el.play()?.catch(() => {});
    };
    const again = () => {
      clearTimeout(retry);
      if (leaving) return; // the server dropped it as the card went away
      retry = setTimeout(load, 1500);
    };
    const playing = () => {
      done = true;
      played = true;
      setTimeout(() => (live = true), 250); // let 100% show for a moment
    };
    el.addEventListener("error", again);
    el.addEventListener("ended", again);
    el.addEventListener("playing", playing);
    load();
    return () => {
      clearTimeout(retry);
      el.removeEventListener("error", again);
      el.removeEventListener("ended", again);
      el.removeEventListener("playing", playing);
      // Drop the connection so the server stops relaying.
      el.removeAttribute("src");
      el.load();
    };
  });

  // ── Secondary camera (e.g. garage) ──
  let pipLive = $state(false);
  let pipSince = $state(performance.now());
  let pipNow = $state(performance.now());
  let pipDone = $state(false);
  const pipPercent = $derived(pipDone ? 100 : loadGuess(pipNow - pipSince));
  let pipPlayed = $state(false);

  let pipBackdrop: HTMLCanvasElement | undefined = $state();
  let hasPipBackdrop = $state(false);
  $effect(() => {
    const c = pipBackdrop;
    const pipCam = card.pip_camera;
    if (!c || !pipCam) return;
    const img = new Image();
    img.onload = () => {
      const ctx = c.getContext("2d");
      if (!ctx || !img.naturalWidth) return;
      c.width = img.naturalWidth;
      c.height = img.naturalHeight;
      ctx.drawImage(img, 0, 0, c.width, c.height);
      hasPipBackdrop = true;
    };
    const v = Date.parse(takeover.shown_at) || Date.now();
    img.src = `/api/home-cams/${encodeURIComponent(pipCam)}.jpg?v=${v}`;
    return () => (img.onload = null);
  });
  $effect(() => {
    if ((pipLive && !pipDone) || !card.pip_camera || leaving) return;
    const tick = setInterval(() => (pipNow = performance.now()), 100);
    return () => clearInterval(tick);
  });
  $effect(() => {
    const el = pipVideo;
    const url = pipSrc;
    const cam = card.pip_camera;
    if (!el || !url || !cam) return;
    let retry: ReturnType<typeof setTimeout> | undefined;
    const load = () => {
      pipLive = false;
      pipDone = false;
      pipSince = pipNow = performance.now();
      el.src = `${url}?t=${Date.now()}`;
      el.play()?.catch(() => {});
    };
    const again = () => {
      clearTimeout(retry);
      if (leaving) return; // the server dropped it as the card went away
      retry = setTimeout(load, 1500);
    };
    const playing = () => {
      pipDone = true;
      pipPlayed = true;
      setTimeout(() => (pipLive = true), 250);
    };
    el.addEventListener("error", again);
    el.addEventListener("ended", again);
    el.addEventListener("playing", playing);
    load();
    return () => {
      clearTimeout(retry);
      el.removeEventListener("error", again);
      el.removeEventListener("ended", again);
      el.removeEventListener("playing", playing);
      el.removeAttribute("src");
      el.load();
    };
  });
</script>

{#if !isExpanded}
  <!-- Option 3 Ambient Scrim: softly dims background without stopping music video or clock -->
  <div
    class="scrim"
    transition:fade={{ duration: 250 }}
    onclick={dismiss}
    aria-hidden="true"
  ></div>
{/if}

<div
  class="camera"
  class:paired={!!card.pip_camera}
  class:fullscreen={isExpanded}
  role="dialog"
  aria-modal={isExpanded ? "true" : "false"}
  aria-label={`Camera: ${card.title || card.camera}`}
  in:dockArrive|global
  out:dockDepart|global
  onoutrostart={stopVideos}
>
  <!-- Dock header actions (Expand to full-screen / collapse, & Dismiss) -->
  <div class="dock-actions">
    <button
      type="button"
      class="dock-btn"
      onclick={toggleExpand}
      aria-label={isExpanded ? "Collapse to dock" : "Expand to full screen"}
      title={isExpanded ? "Collapse to dock" : "Expand to full screen"}
    >
      {#if isExpanded}
        <svg viewBox="0 0 24 24" width="16" height="16" aria-hidden="true">
          <path
            fill="currentColor"
            d="M5 16h3v3h2v-5H5v2zm3-8H5v2h5V5H8v3zm6 11h2v-3h3v-2h-5v5zm2-14v3h3v2h-5V5h2z"
          />
        </svg>
      {:else}
        <svg viewBox="0 0 24 24" width="16" height="16" aria-hidden="true">
          <path
            fill="currentColor"
            d="M7 14H5v5h5v-2H7v-3zm-2-4h2V7h3V5H5v5zm12 7h-3v2h5v-5h-2v3zM14 5v2h3v3h2V5h-5z"
          />
        </svg>
      {/if}
    </button>
    <button
      type="button"
      class="dock-btn close"
      onclick={dismiss}
      aria-label="Dismiss"
      title="Dismiss"
    >
      <svg viewBox="0 0 24 24" width="16" height="16" aria-hidden="true">
        <path
          fill="currentColor"
          d="M19 6.41L17.59 5 12 10.59 6.41 5 5 6.41 10.59 12 5 17.59 6.41 19 12 13.41 17.59 19 19 17.59 13.41 12 19 6.41z"
        />
      </svg>
    </button>
  </div>

  <div class="feeds" class:paired={!!card.pip_camera}>
    <!-- Primary Camera Feed -->
    <div class="feed primary">
      <canvas
        class="backdrop"
        class:shown={hasBackdrop}
        bind:this={backdrop}
        aria-hidden="true"
      ></canvas>
      <video bind:this={video} class:sharp={played} muted autoplay playsinline
      ></video>
      {#if !live}
        <div
          class="waking"
          role="progressbar"
          aria-label="Connecting to the camera"
          aria-valuemin="0"
          aria-valuemax="100"
          aria-valuenow={percent}
          out:fade={{ duration: 300 }}
        >
          <svg class="ring" viewBox="0 0 120 120" aria-hidden="true">
            <circle class="track" cx="60" cy="60" r="52" />
            <circle
              class="fill"
              cx="60"
              cy="60"
              r="52"
              pathLength="100"
              style:stroke-dashoffset={100 - percent}
            />
            <circle class="spin" cx="60" cy="60" r="52" pathLength="100" />
          </svg>
          <p class="pct">{percent}%</p>
          <p class="what">
            Connecting to the {card.title.toLowerCase() || "camera"}…
          </p>
          <div class="load-bar" aria-hidden="true">
            <div class="load-fill" style:width={`${percent}%`}></div>
          </div>
        </div>
      {/if}

      <p class="tag">
        {#if played}<span class="dot" aria-hidden="true"></span><span
            class="live">Live</span
          >{/if}<span class="title">{card.title || card.camera}</span>
      </p>
    </div>

    <!-- Secondary Camera Feed (e.g. Garage) - Both shown simultaneously -->
    {#if card.pip_camera}
      <div
        class="pip feed"
        role="region"
        aria-label={`Picture in picture: ${card.pip_title || card.pip_camera}`}
      >
        <canvas
          class="pip-backdrop"
          class:shown={hasPipBackdrop}
          bind:this={pipBackdrop}
          aria-hidden="true"
        ></canvas>
        <video
          bind:this={pipVideo}
          class="pip-video"
          class:sharp={pipPlayed}
          muted
          autoplay
          playsinline
        ></video>
        {#if !pipLive}
          <div
            class="pip-waking"
            role="progressbar"
            aria-label={`Connecting to ${card.pip_title || card.pip_camera}`}
            aria-valuemin="0"
            aria-valuemax="100"
            aria-valuenow={pipPercent}
            out:fade={{ duration: 250 }}
          >
            <div class="pip-waking-content">
              <svg class="pip-ring" viewBox="0 0 60 60" aria-hidden="true">
                <circle class="track" cx="30" cy="30" r="24" />
                <circle
                  class="fill"
                  cx="30"
                  cy="30"
                  r="24"
                  pathLength="100"
                  style:stroke-dashoffset={100 - pipPercent}
                />
                <circle class="spin" cx="30" cy="30" r="24" pathLength="100" />
              </svg>
              <p class="pip-pct">{pipPercent}%</p>
            </div>
            <p class="pip-what">
              Connecting to {card.pip_title?.toLowerCase() || card.pip_camera}…
            </p>
            <div class="pip-load-bar" aria-hidden="true">
              <div class="pip-load-fill" style:width={`${pipPercent}%`}></div>
            </div>
          </div>
        {/if}
        <p class="pip-tag">
          {#if pipPlayed}<span class="dot" aria-hidden="true"></span><span
              class="live">Live</span
            >{/if}<span class="title">{card.pip_title || card.pip_camera}</span>
        </p>
      </div>
    {/if}
  </div>

  {#if card.caption}
    {#key card.caption}
      <p class="caption" class:pending>{card.caption}</p>
    {/key}
  {/if}

  {#key takeover.expires_at}
    <div
      class="drain"
      aria-hidden="true"
      style:--left={`${leftMs}ms`}
      style:--from={totalMs > 0 ? leftMs / totalMs : 1}
    ></div>
  {/key}
</div>

<style>
  /* ── Ambient scrim (Option 3) ── */
  .scrim {
    position: fixed;
    inset: 0;
    z-index: 21;
    /* A plain dim, no backdrop-filter: a blur over playing music videos is
       redone every frame, which the Pi can't afford (see ADR 0043). */
    background: rgba(0, 0, 0, 0.4);
    cursor: pointer;
  }

  /* ── Corner PIP Floating Glass Dock Container ── */
  .camera {
    position: fixed;
    z-index: 22;
    color: #fff;
    font-family: var(--font-body);
    display: flex;
    flex-direction: column;
    overflow: hidden;
    will-change: transform, opacity;
    box-sizing: border-box;
  }

  /* Option 3 Floating PIP Glass Dock */
  .camera:not(.fullscreen) {
    right: calc(
      max(var(--space-4), env(safe-area-inset-right)) + var(--frame-x, 0px)
    );
    bottom: calc(
      max(var(--space-4), env(safe-area-inset-bottom)) + var(--frame-y, 0px)
    );
    width: calc(min(42vw, 480px) * var(--ui-scale));
    /* Near-opaque glass instead of a backdrop blur (the blur barely showed
       through 88% and cost the Pi a re-blur per video frame). */
    background: rgba(14, 18, 26, 0.94);
    border: 1px solid rgba(255, 255, 255, 0.16);
    border-radius: calc(18px * var(--ui-scale));
    box-shadow:
      0 16px 48px -8px rgba(0, 0, 0, 0.75),
      0 0 0 1px rgba(255, 255, 255, 0.08);
    padding: calc(0.55rem * var(--ui-scale));
    transform-origin: right bottom;
    /* No width/height/radius transition: those re-lay out and resize both
       videos every frame. Expanding is a cut; arriving/leaving stay
       transform + opacity. */
  }

  /* Paired cameras: wider dock to fit BOTH cameras side-by-side */
  .camera:not(.fullscreen).paired {
    width: calc(min(62vw, 760px) * var(--ui-scale));
  }

  /* Feeds layout in dock */
  .feeds {
    position: relative;
    display: flex;
    flex-direction: column;
    gap: calc(0.5rem * var(--ui-scale));
  }
  .camera:not(.fullscreen) .feeds.paired {
    display: grid;
    grid-template-columns: 1fr 1fr;
    gap: calc(0.55rem * var(--ui-scale));
  }
  @media (orientation: portrait) {
    .camera:not(.fullscreen).paired {
      width: calc(min(92vw, 460px) * var(--ui-scale));
    }
    .camera:not(.fullscreen) .feeds.paired {
      grid-template-columns: 1fr;
    }
  }

  /* ── Camera Feeds ── */
  .feed {
    position: relative;
    width: 100%;
    aspect-ratio: 16 / 9;
    border-radius: calc(12px * var(--ui-scale));
    overflow: hidden;
    background: #000;
    box-shadow: 0 4px 16px rgba(0, 0, 0, 0.4);
  }
  .feed video,
  .feed .backdrop,
  .feed .pip-video,
  .feed .pip-backdrop {
    position: absolute;
    inset: 0;
    width: 100%;
    height: 100%;
    object-fit: cover;
    display: block;
  }
  .backdrop,
  .pip-backdrop {
    opacity: 0;
    transition: opacity 0.4s ease-out;
  }
  .backdrop.shown,
  .pip-backdrop.shown {
    opacity: 1;
  }
  video,
  .pip-video {
    opacity: 0;
    transition: opacity 0.6s ease-out;
  }
  video.sharp,
  .pip-video.sharp {
    opacity: 1;
  }
  @media (prefers-reduced-motion: reduce) {
    video,
    .backdrop,
    .pip-video,
    .pip-backdrop {
      transition: none;
    }
  }

  /* ── Primary waking overlay ── */
  .waking {
    position: absolute;
    inset: 0;
    display: grid;
    place-content: center;
    justify-items: center;
    gap: calc(0.35rem * var(--ui-scale));
    margin: 0;
    color: rgb(255 255 255 / 0.88);
    background: rgba(0, 0, 0, 0.45);
  }
  .ring {
    grid-area: 1 / 1;
    width: calc(3.6rem * var(--ui-scale));
    height: calc(3.6rem * var(--ui-scale));
    transform: rotate(-90deg);
    fill: none;
    stroke-width: 5;
    stroke-linecap: round;
  }
  .camera.fullscreen .ring {
    width: calc(8rem * var(--ui-scale));
    height: calc(8rem * var(--ui-scale));
    stroke-width: 6;
  }
  .camera.fullscreen .waking {
    gap: var(--space-3);
    background: transparent;
  }
  .track {
    stroke: rgb(255 255 255 / 0.14);
  }
  .fill {
    stroke: var(--accent);
    stroke-dasharray: 100;
    transition: stroke-dashoffset 0.12s linear;
  }
  .spin {
    stroke: rgb(255 255 255 / 0.55);
    stroke-dasharray: 9 91;
    transform-origin: 60px 60px;
  }
  @media (prefers-reduced-motion: no-preference) {
    .spin {
      animation: spin 1.1s linear infinite;
    }
  }
  @keyframes spin {
    to {
      transform: rotate(360deg);
    }
  }
  .pct {
    grid-area: 1 / 1;
    align-self: center;
    margin: 0;
    font-family: var(--font-display);
    font-weight: var(--weight-display);
    font-size: calc(1rem * var(--ui-scale));
    font-variant-numeric: tabular-nums;
    color: #fff;
    text-shadow: 0 1px 6px rgb(0 0 0 / 0.7);
  }
  .camera.fullscreen .pct {
    font-size: calc(2rem * var(--ui-scale));
  }
  .what {
    margin: 0;
    font-size: calc(0.72rem * var(--ui-scale));
    font-weight: var(--weight-label);
    text-shadow: 0 1px 6px rgb(0 0 0 / 0.7);
    max-width: 90%;
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
  }
  .camera.fullscreen .what {
    font-size: var(--type-md);
    max-width: none;
    white-space: normal;
  }
  .load-bar {
    width: calc(8rem * var(--ui-scale));
    max-width: 80%;
    height: 3px;
    background: rgb(255 255 255 / 0.2);
    border-radius: 999px;
    overflow: hidden;
  }
  .camera.fullscreen .load-bar {
    width: calc(14rem * var(--ui-scale));
    height: calc(0.25rem * var(--ui-scale));
  }
  .load-fill {
    height: 100%;
    background: var(--accent);
    border-radius: 999px;
    transition: width 0.12s linear;
  }

  /* ── Secondary (PiP) waking overlay ── */
  .pip-waking {
    position: absolute;
    inset: 0;
    display: flex;
    flex-direction: column;
    align-items: center;
    justify-content: center;
    gap: calc(0.35rem * var(--ui-scale));
    padding: calc(0.5rem * var(--ui-scale));
    background: rgb(0 0 0 / 0.45);
    color: rgb(255 255 255 / 0.9);
    text-align: center;
  }
  .pip-waking-content {
    display: grid;
    place-content: center;
    justify-items: center;
  }
  .pip-ring {
    grid-area: 1 / 1;
    width: calc(3.4rem * var(--ui-scale));
    height: calc(3.4rem * var(--ui-scale));
    transform: rotate(-90deg);
    fill: none;
    stroke-width: 5;
    stroke-linecap: round;
  }
  .pip-pct {
    grid-area: 1 / 1;
    align-self: center;
    margin: 0;
    font-family: var(--font-display);
    font-weight: var(--weight-display);
    font-size: calc(0.95rem * var(--ui-scale));
    font-variant-numeric: tabular-nums;
    color: #fff;
    text-shadow: 0 1px 6px rgb(0 0 0 / 0.7);
  }
  .pip-what {
    margin: 0;
    font-size: calc(0.72rem * var(--ui-scale));
    font-weight: var(--weight-label);
    text-shadow: 0 1px 6px rgb(0 0 0 / 0.7);
    max-width: 90%;
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
  }
  .pip-load-bar {
    width: calc(8rem * var(--ui-scale));
    max-width: 80%;
    height: 3px;
    background: rgb(255 255 255 / 0.2);
    border-radius: 999px;
    overflow: hidden;
  }
  .pip-load-fill {
    height: 100%;
    background: var(--accent);
    border-radius: 999px;
    transition: width 0.12s linear;
  }

  /* ── Tags (Live badge + Title) ── */
  .tag,
  .pip-tag {
    position: absolute;
    bottom: calc(0.5rem * var(--ui-scale));
    left: calc(0.5rem * var(--ui-scale));
    margin: 0;
    display: flex;
    align-items: center;
    gap: 0.4em;
    padding: 0.3em 0.65em;
    border-radius: 999px;
    background: rgb(0 0 0 / 0.65);
    font-family: var(--font-display);
    font-weight: var(--weight-label);
    font-size: calc(0.68rem * var(--ui-scale));
    text-transform: uppercase;
    letter-spacing: 0.06em;
    z-index: 3;
    pointer-events: none;
  }
  .camera.fullscreen .tag {
    top: calc(
      max(var(--space-4), env(safe-area-inset-top)) + var(--frame-y, 0px)
    );
    bottom: auto;
    left: calc(
      max(var(--space-4), env(safe-area-inset-left)) + var(--frame-x, 0px)
    );
    font-size: var(--type-sm);
    padding: 0.45em 0.95em;
    letter-spacing: 0.08em;
  }
  .live + .title {
    margin-left: 0.35em;
  }
  .title {
    text-transform: none;
    letter-spacing: 0;
    opacity: 0.9;
  }
  .dot {
    width: 0.6em;
    height: 0.6em;
    border-radius: 50%;
    background: #e5484d;
  }
  @media (prefers-reduced-motion: no-preference) {
    .dot {
      animation: blink 1.6s ease-in-out infinite;
    }
  }
  @keyframes blink {
    50% {
      opacity: 0.25;
    }
  }

  /* ── Dock actions & controls ── */
  .dock-actions {
    position: absolute;
    top: calc(0.75rem * var(--ui-scale));
    right: calc(0.75rem * var(--ui-scale));
    display: flex;
    align-items: center;
    gap: calc(0.35rem * var(--ui-scale));
    z-index: 10;
  }
  .camera.fullscreen .dock-actions {
    top: calc(
      max(var(--space-4), env(safe-area-inset-top)) + var(--frame-y, 0px)
    );
    right: calc(
      max(var(--space-4), env(safe-area-inset-right)) + var(--frame-x, 0px)
    );
  }
  .dock-btn {
    display: flex;
    align-items: center;
    justify-content: center;
    width: calc(2rem * var(--ui-scale));
    height: calc(2rem * var(--ui-scale));
    border-radius: 50%;
    border: 1px solid rgba(255, 255, 255, 0.2);
    background: rgba(0, 0, 0, 0.65);
    color: #fff;
    cursor: pointer;
    padding: 0;
    transition:
      background 0.15s ease,
      transform 0.15s ease;
  }
  .dock-btn:hover {
    background: rgba(255, 255, 255, 0.2);
    transform: scale(1.05);
  }
  .dock-btn:active {
    transform: scale(0.95);
  }

  /* ── Caption ── */
  .caption {
    margin: 0;
    padding: calc(0.45rem * var(--ui-scale)) calc(0.75rem * var(--ui-scale));
    font-size: calc(clamp(0.85rem, 1.2vw, 1.15rem) * var(--ui-scale));
    font-weight: var(--weight-label);
    line-height: 1.2;
    text-align: center;
    text-wrap: balance;
    color: #fff;
  }
  .caption.pending {
    color: rgb(255 255 255 / 0.75);
  }
  .camera.fullscreen .caption {
    position: absolute;
    left: 0;
    right: 0;
    bottom: 0;
    padding: var(--space-6, 4rem) calc(var(--space-5) + var(--frame-x, 0px))
      calc(var(--space-5) + var(--frame-y, 0px));
    background: linear-gradient(to top, rgb(0 0 0 / 0.7), transparent);
    font-size: calc(clamp(1.75rem, min(2.6vw, 4vh), 3.25rem) * var(--ui-scale));
    line-height: 1.15;
  }
  @media (prefers-reduced-motion: no-preference) {
    .caption.pending {
      animation: breathe 1.4s ease-in-out infinite;
    }
  }
  @keyframes breathe {
    50% {
      opacity: 0.45;
    }
  }

  /* ── Drain ── */
  .drain {
    position: absolute;
    left: 0;
    right: 0;
    bottom: 0;
    height: calc(0.25rem * var(--ui-scale));
    background: var(--accent);
    transform-origin: left center;
    transform: scaleX(var(--from));
    animation: drain var(--left) linear forwards;
    opacity: 0.9;
  }
  .camera.fullscreen .drain {
    bottom: var(--frame-y, 0px);
    height: calc(0.3rem * var(--ui-scale));
  }
  @keyframes drain {
    from {
      transform: scaleX(var(--from));
    }
    to {
      transform: scaleX(0);
    }
  }
  @media (prefers-reduced-motion: reduce) {
    .drain {
      animation: none;
    }
  }

  /* ── Fullscreen Mode ── */
  .camera.fullscreen {
    position: fixed;
    inset: 0;
    width: 100vw;
    height: 100vh;
    border-radius: 0;
    background: #000;
    padding: 0;
    margin: 0;
    z-index: 25;
  }
  .camera.fullscreen .feeds {
    position: absolute;
    inset: 0;
    display: block;
  }
  .camera.fullscreen .feed.primary {
    position: absolute;
    inset: 0;
    width: 100%;
    height: 100%;
    aspect-ratio: auto;
    border-radius: 0;
    box-shadow: none;
  }
  .camera.fullscreen .feed.primary video,
  .camera.fullscreen .feed.primary .backdrop {
    object-fit: contain;
  }
  .camera.fullscreen .pip {
    position: absolute;
    top: calc(
      max(var(--space-4), env(safe-area-inset-top)) + var(--frame-y, 0px)
    );
    right: calc(
      max(var(--space-4), env(safe-area-inset-right)) + var(--frame-x, 0px)
    );
    width: calc(min(30vw, 380px) * var(--ui-scale));
    aspect-ratio: 16 / 9;
    border-radius: calc(14px * var(--ui-scale));
    box-shadow:
      0 12px 36px rgb(0 0 0 / 0.8),
      0 0 0 1px rgb(255 255 255 / 0.18);
    z-index: 4;
  }

  @media (orientation: portrait) {
    .camera.fullscreen .feed.primary video,
    .camera.fullscreen .feed.primary .backdrop {
      top: var(--frame-y, 0px);
      bottom: var(--frame-y, 0px);
      height: auto;
    }
    .camera.fullscreen.paired {
      --pip-h: calc((100vw - 2 * var(--space-4)) * 9 / 16);
      --pip-room: calc(var(--pip-h) + 2 * var(--space-4));
    }
    .camera.fullscreen.paired .feed.primary video,
    .camera.fullscreen.paired .feed.primary .backdrop {
      bottom: calc(var(--frame-y, 0px) + var(--pip-room));
    }
    .camera.fullscreen.paired .pip {
      top: auto;
      bottom: calc(var(--frame-y, 0px) + var(--space-4));
      left: var(--space-4);
      right: var(--space-4);
      width: auto;
    }
    .camera.fullscreen.paired .caption {
      bottom: var(--pip-room);
    }
  }
</style>

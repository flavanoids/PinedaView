<!-- SPDX-License-Identifier: Apache-2.0 -->
<script lang="ts">
  /**
   * The console-style boot before a game (GameTakeover): the PD ring mark
   * (a "p" and a "d" sharing one bowl) assembles on the Blush canvas in step
   * with lib/bootChime. It opens and closes on black, like a console:
   *
   *   0.0 s  black, then the canvas fades up (0.3 s → 0.9 s)
   *   1.0 s  the bowl draws itself round under the rising swell
   *   2.35 s the chord: the d's stem shoots up, the p's down, a ripple
   *   2.7 s  "Pineda Display" settles in
   *   4.0 s  the deep chime: the mark breathes, a second ripple,
   *          "Entertainment" appears
   *   6.4 s  down to black with the sound; black held a moment, then the
   *          game fades up from it (GameTakeover)
   *
   * Cross, Start, Enter or Escape skips it; reduced motion skips it.
   * The game loads behind it and waits for `ondone`.
   */
  import { onDestroy, onMount } from "svelte";
  import { playBootChime, type Chime } from "../lib/bootChime";

  interface Props {
    ondone: () => void;
    /** Linear gain for the chime (the game's own volume). */
    level?: number;
  }
  let { ondone, level = 0.5 }: Props = $props();

  /** The animation and sound start once the canvas is up out of black. */
  const LEAD_MS = 800;
  /** When it starts back down to black, how long that takes, and the hold. */
  const CLOSE_AT_MS = 6400;
  const CLOSE_MS = 700;
  const HOLD_MS = 350;
  const SKIP_CLOSE_MS = 300;
  /** Cross and Start (the standard mapping). */
  const SKIP_BUTTONS = [0, 9];

  let chime: Chime | null = null;
  let timer: ReturnType<typeof setTimeout> | undefined;
  let frame = 0;
  let finished = false;
  let closeMs = $state(CLOSE_MS);
  let closing = $state(false);
  let held = new Set<string>();

  /** Down to black (sound with it), hold, then hand over to the game. */
  function finish(ms = CLOSE_MS): void {
    if (finished) return;
    finished = true;
    if (timer) clearTimeout(timer);
    closeMs = ms;
    closing = true;
    chime?.stop(ms / 1000);
    timer = setTimeout(ondone, ms + HOLD_MS);
  }

  const skip = () => finish(SKIP_CLOSE_MS);

  function pressed(): Set<string> {
    const now = new Set<string>();
    for (const p of navigator.getGamepads?.() ?? []) {
      if (!p) continue;
      for (const b of SKIP_BUTTONS)
        if (p.buttons[b]?.pressed) now.add(`${p.index}:${b}`);
    }
    return now;
  }

  function poll(): void {
    frame = requestAnimationFrame(poll);
    const now = pressed();
    for (const k of now) if (!held.has(k)) skip();
    held = now;
  }

  function onKey(e: KeyboardEvent): void {
    if (["Enter", "Escape", " "].includes(e.key)) skip();
  }

  onMount(() => {
    if (matchMedia("(prefers-reduced-motion: reduce)").matches) {
      ondone();
      return;
    }
    void document.fonts?.load("600 1em Parkinsans").catch(() => {});
    chime = playBootChime(level, LEAD_MS / 1000);
    timer = setTimeout(() => finish(), CLOSE_AT_MS);
    held = pressed();
    frame = requestAnimationFrame(poll);
  });

  onDestroy(() => {
    cancelAnimationFrame(frame);
    if (timer) clearTimeout(timer);
    chime?.stop();
  });
</script>

<svelte:window onkeydown={onKey} />

<div class="boot" class:closing style:--close="{closeMs}ms" aria-hidden="true">
  <div class="mark-wrap">
    <svg class="mark" viewBox="-110 -110 220 220">
      <defs>
        <linearGradient
          id="bi-rose"
          gradientUnits="userSpaceOnUse"
          x1="-80"
          y1="-90"
          x2="80"
          y2="90"
        >
          <stop offset="0" stop-color="#e8aebe" />
          <stop offset="1" stop-color="#a8456a" />
        </linearGradient>
      </defs>
      <circle class="ripple r1" r="40" />
      <circle class="ripple r2" r="40" />
      <g class="breathe">
        <g class="ink" stroke="url(#bi-rose)">
          <circle class="bowl" r="40" pathLength="100" />
          <path class="stem up" d="M40 0V-86" pathLength="100" />
          <path class="stem down" d="M-40 0V86" pathLength="100" />
        </g>
      </g>
    </svg>
  </div>
  <div class="words">
    <span class="name">Pineda Display</span>
    <span class="sub">Entertainment</span>
  </div>
  <div class="curtain"></div>
</div>

<style>
  .boot {
    --ease-out: cubic-bezier(0.16, 1, 0.3, 1);
    --spring: cubic-bezier(0.34, 1.56, 0.64, 1);
    position: absolute;
    inset: 0;
    z-index: 5;
    display: flex;
    flex-direction: column;
    align-items: center;
    justify-content: center;
    gap: 4.5vh;
    overflow: hidden;
    background: radial-gradient(
      ellipse 70% 60% at 50% 45%,
      #fdf7f6,
      #faf1ef 55%,
      #f6e6e7
    );
    color: #4a2e36;
    font-family: "Parkinsans", "Roboto", sans-serif;
  }
  /* Black over everything: lifts after a beat at the start, comes back down
     at the end (or quicker on a skip). */
  .curtain {
    position: absolute;
    inset: 0;
    z-index: 1;
    background: #000;
    opacity: 0;
    pointer-events: none;
    animation: lift 600ms cubic-bezier(0.33, 0, 0.2, 1) 300ms backwards;
  }
  @keyframes lift {
    from {
      opacity: 1;
    }
  }
  .closing .curtain {
    animation: none;
    opacity: 1;
    transition: opacity var(--close) cubic-bezier(0.55, 0, 0.45, 1);
  }

  .mark-wrap {
    width: 38vh;
    height: 38vh;
    animation: settle 1500ms var(--ease-out) 950ms both;
  }
  /* The whole mark turns a quarter into place as the bowl draws. */
  @keyframes settle {
    from {
      transform: rotate(-90deg) scale(0.82);
    }
  }
  .mark {
    width: 100%;
    height: 100%;
    overflow: visible;
  }
  .ink {
    fill: none;
    stroke-width: 24;
    stroke-linecap: round;
  }
  .bowl {
    stroke-dasharray: 100 100;
    stroke-dashoffset: 100;
    animation: draw 1350ms cubic-bezier(0.65, 0, 0.35, 1) 1000ms forwards;
  }
  .stem {
    stroke-dasharray: 100 200;
    stroke-dashoffset: 100;
    opacity: 0;
    animation: shoot 520ms var(--spring) 2350ms forwards;
  }
  .stem.down {
    animation-delay: 2410ms;
  }
  @keyframes draw {
    to {
      stroke-dashoffset: 0;
    }
  }
  @keyframes shoot {
    from {
      opacity: 1;
    }
    to {
      opacity: 1;
      stroke-dashoffset: 0;
    }
  }

  /* Soft rings out from the bowl: on the chord, then on the deep chime. */
  .ripple {
    fill: none;
    stroke: #e8aebe;
    stroke-width: 6;
    opacity: 0;
    transform-box: fill-box;
    transform-origin: center;
    animation: ripple 1400ms var(--ease-out) 2350ms;
  }
  .ripple.r2 {
    stroke: #c2607e;
    stroke-width: 4;
    animation-duration: 1800ms;
    animation-delay: 4000ms;
  }
  @keyframes ripple {
    from {
      opacity: 0.55;
      transform: scale(1);
    }
    to {
      opacity: 0;
      transform: scale(2.6);
    }
  }
  .breathe {
    transform-box: fill-box;
    transform-origin: center;
    animation: breathe 900ms var(--ease-out) 4000ms;
  }
  @keyframes breathe {
    35% {
      transform: scale(1.06);
    }
  }

  .words {
    display: flex;
    flex-direction: column;
    align-items: center;
    gap: 0.6vh;
  }
  .name {
    font-size: 6.4vh;
    font-weight: 600;
    letter-spacing: -0.01em;
    line-height: 1.1;
    animation: rise 900ms var(--ease-out) 2700ms both;
  }
  .sub {
    font-size: 3.1vh;
    font-weight: 400;
    opacity: 0.68;
    animation: rise-soft 900ms var(--ease-out) 4000ms both;
  }
  @keyframes rise {
    from {
      opacity: 0;
      transform: translateY(1.2vh);
      letter-spacing: 0.08em;
    }
  }
  @keyframes rise-soft {
    from {
      opacity: 0;
      transform: translateY(0.8vh);
    }
  }
</style>

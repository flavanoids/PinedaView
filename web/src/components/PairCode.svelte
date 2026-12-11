<!-- SPDX-License-Identifier: Apache-2.0 -->
<script lang="ts">
  import type { PairCodeEvent } from "@pineda-web/protocol";
  import { fade } from "svelte/transition";
  import { cubicOut } from "svelte/easing";

  // Someone asked Antigua for the pairing code: it sits along the bottom of
  // the screen for 30 s, big enough to read across the kitchen but leaving
  // the clock and photos alone. The rule under it drains as its time runs
  // out. When a phone uses it, the same card says so and fades away.
  interface Props {
    event: PairCodeEvent;
    onDone: () => void;
  }

  let { event, onDone }: Props = $props();

  const halves = $derived(
    event.code ? [event.code.slice(0, 3), event.code.slice(3)] : null,
  );

  $effect(() => {
    const ms = event.code ? (event.expires_in ?? 30) * 1000 : 6000;
    const timer = setTimeout(onDone, ms);
    return () => clearTimeout(timer);
  });

  // Fade in with a small lift; fade out in place.
  function rise(_node: Element, { duration = 700 } = {}) {
    return {
      duration,
      easing: cubicOut,
      css: (t: number) =>
        `opacity: ${t}; transform: translate(-50%, ${(1 - t) * 14}px)`,
    };
  }
</script>

<div
  class="pair"
  role="status"
  aria-live="polite"
  in:rise|global
  out:fade|global={{ duration: 900 }}
>
  {#key event.code ?? event.paired}
    <div class="face" in:fade={{ duration: 450, delay: 150 }}>
      {#if halves}
        <p class="label">Pairing code</p>
        <p
          class="digits"
          aria-label={`Code ${event.code?.split("").join(" ")}`}
        >
          <span>{halves[0]}</span><span class="gap"></span><span
            >{halves[1]}</span
          >
        </p>
        <span
          class="drain"
          style:--life="{event.expires_in ?? 30}s"
          aria-hidden="true"
        ></span>
        <p class="say">Type it on the phone you're connecting</p>
      {:else}
        <p class="joined">
          <span class="tick" aria-hidden="true">
            <svg
              viewBox="0 0 24 24"
              fill="none"
              stroke="currentColor"
              stroke-width="2.6"
              stroke-linecap="round"
              stroke-linejoin="round"
            >
              <path d="M5 12.5l4.5 4.5L19 7.5" />
            </svg>
          </span>
          {event.paired} is connected
        </p>
      {/if}
    </div>
  {/key}
</div>

<style>
  .pair {
    position: fixed;
    left: 50%;
    bottom: 5vh;
    transform: translateX(-50%);
    z-index: 90;
    padding: 2.2vh 4.5vh 2.4vh;
    border-radius: 3.2vh;
    color: var(--on-stage, #f4efe5);
    /* Glass over whatever's behind, dark enough that numbers on the clock
       or a busy photo never fight the code. */
    background: color-mix(in srgb, var(--stage, #000) 72%, transparent);
    backdrop-filter: blur(24px) saturate(1.2);
    -webkit-backdrop-filter: blur(24px) saturate(1.2);
    box-shadow:
      0 1.2vh 4vh rgba(0, 0, 0, 0.35),
      inset 0 0 0 1px
        color-mix(in srgb, var(--on-stage, #f4efe5) 14%, transparent);
    text-align: center;
    pointer-events: none;
  }

  .face {
    display: flex;
    flex-direction: column;
    align-items: center;
  }

  .label {
    margin: 0 0 0.6vh;
    font-family: var(--font-body, system-ui, sans-serif);
    font-size: 2.1vh;
    font-weight: 600;
    letter-spacing: 0.16em;
    text-transform: uppercase;
    color: var(--on-stage-soft, rgba(244, 239, 229, 0.62));
  }

  /* ~13 vh digits: about 2.8 cm tall on a 16" screen, easy from across the room. */
  .digits {
    display: flex;
    align-items: baseline;
    margin: 0;
    font-family: "Fraunces", Georgia, serif;
    font-weight: 400;
    font-size: 13vh;
    line-height: 1;
    font-variation-settings:
      "SOFT" 100,
      "opsz" 144;
    font-variant-numeric: tabular-nums lining-nums;
    letter-spacing: 0.04em;
  }
  .gap {
    width: 0.32em;
  }

  .drain {
    display: block;
    width: 100%;
    height: 0.35vh;
    min-height: 3px;
    margin: 1.4vh 0 1.2vh;
    border-radius: 2px;
    background: color-mix(in srgb, var(--on-stage, #f4efe5) 45%, transparent);
    transform-origin: left center;
    animation: drain var(--life) linear forwards;
  }

  .say {
    margin: 0;
    font-family: var(--font-body, system-ui, sans-serif);
    font-size: 2.3vh;
    color: var(--on-stage-soft, rgba(244, 239, 229, 0.62));
  }

  .joined {
    display: flex;
    align-items: center;
    gap: 1.6vh;
    margin: 0.6vh 0;
    font-family: var(--font-body, system-ui, sans-serif);
    font-size: 3.4vh;
    white-space: nowrap;
  }

  .tick {
    display: grid;
    place-items: center;
    width: 5vh;
    height: 5vh;
    border-radius: 50%;
    background: var(--on-stage, #f4efe5);
    color: var(--stage, #000);
  }
  .tick svg {
    width: 55%;
    height: 55%;
  }

  @keyframes drain {
    to {
      transform: scaleX(0);
    }
  }

  @media (prefers-reduced-motion: reduce) {
    .drain {
      animation: none;
    }
  }
</style>

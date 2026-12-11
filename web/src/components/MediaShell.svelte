<!-- SPDX-License-Identifier: Apache-2.0 -->
<!--
  The frame the movie cards share (movie, showtimes, person, coming soon):
  the kicker, what to say next, the close button, and the bar draining over
  the time left. The card itself goes in `children`; pictures come through
  this server by id (image_proxy), via `picture()`.
-->
<script lang="ts" module>
  export function picture(
    shownAt: string,
    id: string,
    size: "thumb" | "full" = "full",
  ): string {
    const v = encodeURIComponent(shownAt);
    return `/api/takeover/images/${encodeURIComponent(id)}?size=${size}&v=${v}`;
  }

  export function initials(name: string): string {
    return name
      .split(/\s+/)
      .filter(Boolean)
      .slice(0, 2)
      .map((w) => w[0]!.toUpperCase())
      .join("");
  }
</script>

<script lang="ts">
  import { createClient, type components } from "@pineda-web/protocol";
  import { untrack, type Snippet } from "svelte";
  import { cubicInOut } from "svelte/easing";

  import "../styles/marquee.css";

  type Takeover = components["schemas"]["Takeover"];

  interface Props {
    takeover: Takeover;
    kicker: string;
    hint?: string;
    children: Snippet;
  }
  let { takeover, kicker, hint = "", children }: Props = $props();

  const client = createClient(import.meta.env.VITE_API_URL ?? "");

  const firstExpiry = untrack(() => takeover.expires_at);
  const totalMs = $derived(
    Date.parse(takeover.expires_at) - Date.parse(takeover.shown_at),
  );
  const leftMs = $derived(
    Math.max(0, Date.parse(takeover.expires_at) - Date.now()),
  );
  const drainFrom = $derived(
    takeover.expires_at !== firstExpiry || totalMs <= 0 ? 1 : leftMs / totalMs,
  );

  function leave(_node: HTMLElement) {
    if (matchMedia("(prefers-reduced-motion: reduce)").matches) {
      return { duration: 0 };
    }
    return {
      duration: 420,
      easing: cubicInOut,
      css: (t: number) =>
        `opacity: ${t}; transform: scale(${0.97 + 0.03 * t});`,
    };
  }
  function dismiss(): void {
    void client.clearTakeover().catch(() => {});
  }
</script>

<div class="shell" style:--left={`${leftMs}ms`} out:leave|global>
  <header>
    <p class="kicker mq-rise" style:--d="120ms">{kicker}</p>
    {#if hint}
      <p class="say mq-rise" style:--d="200ms">Say <strong>“{hint}”</strong></p>
    {/if}
    <button type="button" class="close" onclick={dismiss} aria-label="Close">
      <svg viewBox="0 0 24 24" aria-hidden="true">
        <path d="M18 6 6 18M6 6l12 12" />
      </svg>
    </button>
  </header>
  <main>{@render children()}</main>
  <div class="drain" aria-hidden="true" style:--from={drainFrom}></div>
</div>

<style>
  .shell {
    position: fixed;
    inset: 0;
    z-index: 25;
    display: grid;
    grid-template-rows: auto minmax(0, 1fr);
    gap: var(--space-4);
    padding: calc(
        max(var(--space-4), env(safe-area-inset-top)) + var(--frame-y, 0px)
      )
      calc(
        max(var(--space-5), env(safe-area-inset-right)) + var(--frame-x, 0px)
      )
      calc(var(--space-4) + var(--frame-y, 0px))
      calc(max(var(--space-5), env(safe-area-inset-left)) + var(--frame-x, 0px));
    background: var(--stage);
    color: var(--on-stage);
    font-family: var(--font-body);
    overflow: hidden;
    user-select: none;
    /* One unit sized to the screen; the cards scale everything by it. */
    --u: min(1.6vw, 2.6vh);
  }
  @media (orientation: portrait) {
    .shell {
      --u: min(2.6vw, 1.7vh);
    }
  }
  header {
    display: flex;
    align-items: center;
    gap: var(--space-4);
  }
  .kicker {
    flex: 1;
    margin: 0;
    color: var(--accent);
    font-family: var(--font-display);
    font-weight: var(--weight-label);
    font-size: calc(var(--u) * 1.4);
  }
  .say {
    margin: 0;
    color: var(--on-stage-soft);
    font-size: calc(var(--u) * 1.15);
  }
  .say strong {
    color: var(--on-stage);
    font-weight: var(--weight-label);
  }
  .close {
    flex-shrink: 0;
    display: grid;
    place-items: center;
    width: calc(2.6rem * var(--ui-scale));
    aspect-ratio: 1;
    padding: 0;
    border: 0;
    border-radius: 50%;
    background: color-mix(in srgb, var(--on-stage) 10%, transparent);
    color: var(--on-stage-soft);
    cursor: pointer;
  }
  .close:focus-visible {
    outline: 3px solid var(--accent);
    outline-offset: 3px;
  }
  .close svg {
    width: 45%;
    fill: none;
    stroke: currentColor;
    stroke-width: 2.4;
    stroke-linecap: round;
  }
  main {
    min-height: 0;
    display: grid;
  }
  .drain {
    position: absolute;
    left: 0;
    right: 0;
    bottom: var(--frame-y, 0px);
    height: calc(0.3rem * var(--ui-scale));
    background: var(--accent);
    transform-origin: left center;
    transform: scaleX(var(--from));
    animation: drain var(--left) linear forwards;
    opacity: 0.85;
  }
  @keyframes drain {
    from {
      transform: scaleX(var(--from));
    }
    to {
      transform: scaleX(0);
    }
  }
</style>

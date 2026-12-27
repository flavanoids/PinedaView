<!-- SPDX-License-Identifier: Apache-2.0 -->
<!-- The glance line under the Photo Clock: one quiet pill, there only while
     something is worth a look (core glance.py). Two or more take turns, 10 s
     each, most important first. Hidden mid-swipe like the date pill: its
     backdrop blur isn't redrawn over moving photos. -->
<script lang="ts">
  import { glanceText, type GlanceItem } from "../lib/glance";
  import { clock } from "../lib/time.svelte";

  let {
    items = [],
    away = false,
  }: {
    items?: GlanceItem[] | null;
    /** A swipe is under way: fade out until it lands. */
    away?: boolean;
  } = $props();

  const TURN_MS = 10_000;

  const list = $derived(items ?? []);
  let turn = $state(0);
  $effect(() => {
    if (list.length < 2) return;
    const id = setInterval(() => (turn += 1), TURN_MS);
    return () => clearInterval(id);
  });
  const item = $derived(list.length ? list[turn % list.length] : null);
  // Read once a minute, not every tick: "25 min" moves by the minute.
  const minute = $derived(Math.floor(clock.now.getTime() / 60_000));
  const text = $derived(
    item ? glanceText(item, new Date(minute * 60_000 + 30_000)) : "",
  );
</script>

{#if item}
  <div class="glance" class:away role="status" aria-live="polite">
    {#key item.key}
      <span class="line">{text}</span>
    {/key}
  </div>
{/if}

<style>
  .glance {
    position: absolute;
    /* Up past the string lights, when the clock has them. */
    bottom: calc(min(4.5cqh, 48px) + var(--lights-room, 0px));
    left: 50%;
    translate: -50% 0;
    z-index: 4;
    pointer-events: none;
    max-width: 80cqi;
    font-family: var(--font-body, -apple-system, sans-serif);
    /* Read from across the kitchen, yet a size below the date pill. */
    font-size: min(3.2cqh, 2.6cqi, 1.6rem);
    font-weight: 500;
    letter-spacing: 0.04em;
    white-space: nowrap;
    color: rgba(255, 255, 255, 0.88);
    background: rgba(0, 0, 0, 0.35);
    backdrop-filter: blur(16px);
    -webkit-backdrop-filter: blur(16px);
    padding: min(1.1cqh, 10px) min(2.6cqh, 26px);
    border-radius: 999px;
    border: 1px solid rgba(255, 255, 255, 0.16);
    box-shadow: 0 4px 20px rgba(0, 0, 0, 0.35);
    animation: rise 1.2s cubic-bezier(0.16, 1, 0.3, 1) both;
    transition:
      opacity 0.6s ease,
      visibility 0s 0s;
  }
  .glance.away {
    opacity: 0;
    visibility: hidden;
    transition:
      opacity 0.3s ease,
      visibility 0s 0.3s;
  }
  .line {
    display: block;
    overflow: hidden;
    text-overflow: ellipsis;
    animation: swap 0.9s ease both;
  }
  @keyframes rise {
    from {
      opacity: 0;
      translate: -50% 4px;
    }
    to {
      opacity: 1;
      translate: -50% 0;
    }
  }
  @keyframes swap {
    from {
      opacity: 0;
    }
    to {
      opacity: 1;
    }
  }
  @media (prefers-reduced-motion: reduce) {
    .glance,
    .line {
      animation: none;
    }
  }
</style>

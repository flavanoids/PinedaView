<!-- SPDX-License-Identifier: Apache-2.0 -->
<!--
  String lights round the edge of the Photo Clock, over the photo, its glass
  and any music video. Pictures only (lib/holidayLights.ts): the glow is
  part of them. Most bulbs burn steadily; some dip now and then, each on its
  own but all on one slow beat (BEAT_MS), so a Pi draws the screen again no
  more often than it must.
-->
<script lang="ts">
  import { photoSwipe } from "../lib/clockface.svelte";
  import {
    BEAT_MS,
    PICTURE,
    SIDES,
    STRIP,
    TWINKLE,
    between,
    burning,
    dip,
    dipEnd,
    lightsUrl,
    nearTurn,
    twinklers,
    type Dip,
    type LightString,
    type Twinkler,
  } from "../lib/holidayLights";
  import { motion } from "../lib/tier.svelte";

  let {
    kind,
    steady = false,
  }: {
    kind: LightString;
    /** Every bulb lit, no twinkling: nothing extra to draw while a music
        video plays, or out of sight. */
    steady?: boolean;
  } = $props();

  let width = $state(0);
  let height = $state(0);
  /** An upright screen gets the same picture on its side. */
  const tall = $derived(height > width);
  const long = $derived(tall ? height : width);
  const short = $derived(tall ? width : height);

  const still = $derived(steady || motion.reduced || motion.batterySaver);
  const some = $derived(twinklers(kind));
  const scale = $derived(short / PICTURE.height);
  /** Where a bulb's picture goes. On a screen of another shape the top and
      bottom strips stretch and the side ones don't. */
  function placed(b: Twinkler): { left: number; width: number } {
    const middle = b.y + some.size / 2;
    const reach = STRIP * PICTURE.height;
    if (middle < reach || middle > PICTURE.height - reach) {
      const stretch = long / PICTURE.width;
      return { left: b.x * stretch, width: some.size * stretch };
    }
    const width = some.size * scale;
    return b.x < PICTURE.width / 2
      ? { left: b.x * scale, width }
      : { left: long - (PICTURE.width - b.x) * scale, width };
  }
  const bulbs = $state<(HTMLElement | null)[]>([]);

  $effect(() => {
    if (still || !long) return;
    const count = some.bulbs.length;
    const dips = new Map<number, Dip>();
    let due = 0;
    const beat = setInterval(() => {
      const now = Date.now();
      if (now >= due) {
        due = now + between(TWINKLE.gap, Math.random());
        const i = Math.floor(Math.random() * count);
        const d = dip(now);
        // The minute turning and a photo swiping by have the GPU to
        // themselves.
        if (!dips.has(i) && !nearTurn(now, dipEnd(d) - now) && !photoSwipe.on)
          dips.set(i, d);
      }
      for (const [i, d] of dips) {
        const el = bulbs[i];
        if (el) el.style.opacity = burning(d, now).toFixed(2);
        if (now >= dipEnd(d)) dips.delete(i);
      }
    }, BEAT_MS);
    return () => {
      clearInterval(beat);
      for (const i of dips.keys()) bulbs[i]?.style.removeProperty("opacity");
    };
  });
</script>

<div
  class="lights"
  data-kind={kind}
  aria-hidden="true"
  bind:clientWidth={width}
  bind:clientHeight={height}
>
  {#if long}
    <div
      class="frame"
      class:tall
      style:width="{long}px"
      style:height="{short}px"
      style:--strip="{Math.round(short * STRIP)}px"
    >
      {#each SIDES as side (side)}
        <img class={side} src={lightsUrl(kind, side)} alt="" decoding="async" />
      {/each}
      {#each some.bulbs as bulb, i (`${kind}${i}`)}
        {@const box = placed(bulb)}
        <div
          class="bulb"
          bind:this={bulbs[i]}
          style:left="{box.left}px"
          style:top="{bulb.y * scale}px"
          style:width="{box.width}px"
          style:height="{some.size * scale}px"
          style:background-image="url({lightsUrl(kind, 'bulbs')})"
          style:background-size="{some.sheet[0] * 100}% {some.sheet[1] * 100}%"
          style:background-position="{(bulb.sheetX / (some.sheet[0] - 1)) *
            100}% {(bulb.sheetY / (some.sheet[1] - 1)) * 100}%"
        ></div>
      {/each}
    </div>
  {/if}
</div>

<style>
  .lights {
    position: fixed;
    inset: 0;
    z-index: 11;
    overflow: hidden;
    pointer-events: none;
  }
  .frame {
    position: absolute;
    top: 0;
    left: 0;
    transform-origin: 0 0;
  }
  .frame.tall {
    transform: rotate(90deg) translateY(-100%);
  }
  .bulb {
    position: absolute;
    will-change: opacity;
  }
  img {
    position: absolute;
    display: block;
  }
  .top,
  .bottom {
    left: 0;
    width: 100%;
    height: var(--strip);
  }
  .top {
    top: 0;
  }
  .bottom {
    bottom: 0;
  }
  .left,
  .right {
    top: var(--strip);
    width: var(--strip);
    height: calc(100% - 2 * var(--strip));
  }
  .left {
    left: 0;
  }
  .right {
    right: 0;
  }
</style>

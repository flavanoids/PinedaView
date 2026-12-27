<!-- SPDX-License-Identifier: Apache-2.0 -->
<!--
  A few numbers over time, for Antigua's "graph that": the week's highs and
  lows, a stock's month, the house since yesterday. Plain SVG, no chart
  library; lib/chartView works out the axis, the points and the labels.
  Read from across the room: what Antigua said is the headline, the lines are
  thick and named where they end, and a few bars carry their own values.
-->
<script lang="ts">
  import { createClient, type components } from "@pineda-web/protocol";
  import { untrack } from "svelte";
  import { cubicInOut } from "svelte/easing";

  import { chartView } from "../lib/chartView";

  type Takeover = components["schemas"]["Takeover"];
  type ChartCard = components["schemas"]["ChartTakeover"];

  interface Props {
    takeover: Takeover;
  }
  let { takeover }: Props = $props();

  const client = createClient(import.meta.env.VITE_API_URL ?? "");
  const card = $derived(takeover.card as ChartCard);
  const COLORS = ["var(--accent)", "var(--accent-teal)", "var(--accent-red)"];

  let width = $state(0);
  let height = $state(0);
  const w = $derived(width || window.innerWidth || 1280);
  const h = $derived(height || (window.innerHeight || 800) * 0.75);
  // Axis room scales with the type, so labels clear the plot on any screen.
  const em = $derived(Math.max(14, Math.min(w, h) / 22));
  const view = $derived(
    chartView(card.x, card.series, card.style, card.unit, {
      width: w,
      height: h,
      left: em * 4,
      right: em * (card.style === "line" && card.series.length > 1 ? 6 : 2),
      // Widest label at ~0.6em a character, and a gap.
      labelGap: em * (Math.max(...card.x.map((l) => l.length)) * 0.6 + 1.4),
      top: em * 2.4,
      bottom: em * 3,
    }),
  );
  const path = (run: { x: number; y: number }[]) =>
    run
      .map((p, i) => `${i ? "L" : "M"}${p.x.toFixed(1)},${p.y.toFixed(1)}`)
      .join("");
  const dots = $derived(card.style === "line" && card.x.length <= 8);
  const bottom = $derived(view.ticks[0]?.y ?? h);
  // One line gets a soft fill down to the axis; two or three stay lines.
  const area = $derived(
    card.style === "line" && card.series.length === 1
      ? view.runs[0]!.map(
          (run) =>
            `${path(run)}L${run.at(-1)!.x.toFixed(1)},${bottom}L${run[0]!.x.toFixed(1)},${bottom}Z`,
        )
      : [],
  );
  // Each line is named where it ends, in its own colour: no legend to find.
  const ends = $derived(
    card.style === "line" && card.series.length > 1
      ? card.series.map((s, k) => {
          const last = view.runs[k]!.at(-1)?.at(-1);
          return last ? { k, x: last.x, y: last.y, name: s.name } : null;
        })
      : [],
  );

  // The bar drains over whatever time is left, as on the collage.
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

<div class="chartcard" style:--left={`${leftMs}ms`} out:leave|global>
  <header>
    <div class="title">
      {#if card.takeaway}
        <p class="kicker">{card.title}</p>
        <h1>{card.takeaway}</h1>
      {:else}
        <h1>{card.title}</h1>
      {/if}
    </div>
    <button type="button" class="close" onclick={dismiss} aria-label="Close">
      <svg viewBox="0 0 24 24" aria-hidden="true">
        <path d="M18 6 6 18M6 6l12 12" />
      </svg>
    </button>
  </header>
  <main bind:clientWidth={width} bind:clientHeight={height}>
    <svg
      width={w}
      height={h}
      style:--em={`${em}px`}
      role="img"
      aria-label={`${card.title}${card.takeaway ? `: ${card.takeaway}` : ""}`}
    >
      <defs>
        <linearGradient id="chart-fill" x1="0" x2="0" y1="0" y2="1">
          <stop offset="0" stop-color="var(--accent)" stop-opacity="0.32" />
          <stop offset="1" stop-color="var(--accent)" stop-opacity="0" />
        </linearGradient>
      </defs>
      {#each view.ticks as t (t.label)}
        <line class="grid" x1={em * 4} x2={w - em * 1.5} y1={t.y} y2={t.y} />
        <text class="tick" x={em * 3.4} y={t.y} dy="0.35em">{t.label}</text>
      {/each}
      {#each view.labels as l, i (i)}
        <text class="xlabel" x={l.x} y={h - em * 0.6}>{l.label}</text>
      {/each}
      {#each area as d, i (i)}
        <path class="area" {d} />
      {/each}
      {#each view.bars as bars, k (k)}
        {#each bars as b, i (i)}
          <rect
            class="bar"
            x={b.x}
            y={b.y}
            width={b.w}
            height={Math.max(2, b.h)}
            rx={Math.min(8, b.w / 5)}
            fill={COLORS[k]}
          />
          {#if view.labelled}
            <text class="value" x={b.x + b.w / 2} y={b.y} dy="-0.5em"
              >{b.label}</text
            >
          {/if}
        {/each}
      {/each}
      {#each view.runs as runs, k (k)}
        {#each runs as run, r (r)}
          <path class="line" d={path(run)} stroke={COLORS[k]} />
          {#if dots}
            {#each run as p (p.i)}
              <circle
                class="dot"
                cx={p.x}
                cy={p.y}
                r={em * 0.32}
                fill={COLORS[k]}
              />
            {/each}
          {/if}
        {/each}
      {/each}
      {#each ends as e (e?.k)}
        {#if e}
          <text
            class="end"
            x={e.x + em * 0.7}
            y={e.y}
            dy="0.35em"
            fill={COLORS[e.k]}>{e.name}</text
          >
        {/if}
      {/each}
      {#each view.callouts as c, i (i)}
        <text
          class="callout"
          x={c.x}
          y={c.y}
          dy={c.above ? "-0.7em" : "1.45em"}
          fill={COLORS[c.series]}>{c.label}</text
        >
      {/each}
    </svg>
  </main>
  {#key takeover.expires_at}
    <div class="drain" aria-hidden="true" style:--from={drainFrom}></div>
  {/key}
</div>

<style>
  .chartcard {
    position: fixed;
    inset: 0;
    z-index: 25;
    display: grid;
    grid-template-rows: auto minmax(0, 1fr);
    gap: var(--space-3);
    padding: calc(
        max(var(--space-4), env(safe-area-inset-top)) + var(--frame-y, 0px)
      )
      calc(
        max(var(--space-4), env(safe-area-inset-right)) + var(--frame-x, 0px)
      )
      calc(var(--space-4) + var(--frame-y, 0px))
      calc(max(var(--space-4), env(safe-area-inset-left)) + var(--frame-x, 0px));
    background: var(--stage);
    color: var(--on-stage);
    font-family: var(--font-body);
    overflow: hidden;
    user-select: none;
  }
  header {
    display: flex;
    align-items: start;
    gap: var(--space-4);
    min-width: 0;
  }
  .title {
    flex: 1;
    min-width: 0;
  }
  .kicker {
    margin: 0;
    color: var(--accent);
    font-family: var(--font-display);
    font-weight: var(--weight-label);
    font-size: var(--type-sm);
  }
  h1 {
    margin: 0.1em 0 0;
    max-width: 30ch;
    display: -webkit-box;
    -webkit-box-orient: vertical;
    -webkit-line-clamp: 2;
    line-clamp: 2;
    overflow: hidden;
    font-family: var(--font-display);
    font-weight: var(--weight-display);
    font-size: calc(var(--type-lg) * 0.8);
    line-height: 1.08;
    letter-spacing: -0.015em;
    text-wrap: balance;
  }
  .close:focus-visible {
    outline: 3px solid var(--accent);
    outline-offset: 3px;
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
  .close svg {
    width: 45%;
    fill: none;
    stroke: currentColor;
    stroke-width: 2.4;
    stroke-linecap: round;
  }

  main {
    position: relative;
    min-height: 0;
  }
  main > svg {
    position: absolute;
    inset: 0;
    overflow: visible;
    font-family: var(--font-body);
    font-size: var(--em);
  }
  .grid {
    stroke: color-mix(in srgb, var(--on-stage) 10%, transparent);
    stroke-width: 1;
  }
  .tick,
  .xlabel {
    fill: var(--on-stage-soft);
  }
  .tick {
    text-anchor: end;
  }
  .xlabel {
    text-anchor: middle;
  }
  .area {
    fill: url(#chart-fill);
  }
  .line {
    fill: none;
    stroke-width: calc(var(--em) * 0.3);
    stroke-linecap: round;
    stroke-linejoin: round;
  }
  .dot {
    stroke: var(--stage);
    stroke-width: calc(var(--em) * 0.12);
  }
  .end {
    font-weight: var(--weight-display);
    font-size: calc(var(--em) * 1.05);
  }
  .value {
    fill: var(--on-stage);
    text-anchor: middle;
    font-family: var(--font-display);
    font-weight: var(--weight-display);
    font-size: calc(var(--em) * 1.1);
  }
  .callout {
    text-anchor: middle;
    font-family: var(--font-display);
    font-weight: var(--weight-display);
    font-size: calc(var(--em) * 1.5);
    paint-order: stroke;
    stroke: var(--stage);
    stroke-width: calc(var(--em) * 0.25);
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

<!-- SPDX-License-Identifier: Apache-2.0 -->
<!--
  A map of a few places, lettered so they can be asked about ("how long to
  B?"), with the drive to one of them when Antigua sends a route. Read from
  across the room: the map runs edge to edge, tinted to the theme, with
  plain letter pins; the rail beside it says what each letter is, its drive
  time big. The zoom, tiles and positions come from lib/mapView; the tiles
  are Esri's keyless Dark Gray Canvas, as on the radar card.
-->
<script lang="ts">
  import { createClient, type components } from "@pineda-web/protocol";
  import { untrack } from "svelte";
  import { cubicInOut } from "svelte/easing";

  import { mapView, thin, type LatLon } from "../lib/mapView";

  type Takeover = components["schemas"]["Takeover"];
  type MapCard = components["schemas"]["MapTakeover"];

  interface Props {
    takeover: Takeover;
  }
  let { takeover }: Props = $props();

  const client = createClient(import.meta.env.VITE_API_URL ?? "");
  const card = $derived(takeover.card as MapCard);

  // Before layout (and in tests) the map is as big as the window.
  let width = $state(0);
  let height = $state(0);
  const w = $derived(width || window.innerWidth || 1280);
  const h = $derived(height || window.innerHeight || 800);

  const route = $derived(thin((card.route ?? []) as LatLon[]));
  const start = $derived((card.start ?? null) as LatLon | null);
  const view = $derived(
    mapView(
      [
        ...card.pins.map((p) => [p.lat, p.lon] as LatLon),
        ...route,
        ...(start ? [start] : []),
      ],
      w,
      h,
      { x: 120, y: 80 },
    ),
  );
  const pins = $derived(
    card.pins.map((p) => ({ ...p, ...view.project([p.lat, p.lon]) })),
  );
  const line = $derived(
    route
      .map((p) => {
        const { x, y } = view.project(p);
        return `${x.toFixed(1)},${y.toFixed(1)}`;
      })
      .join(" "),
  );
  const home = $derived(start ? view.project(start) : null);
  const active = $derived(card.highlight?.toUpperCase() ?? null);
  // A chain's stores share a name (the title says it), so each row leads
  // with what tells them apart: the drive time, else the street.
  const oneName = $derived(new Set(card.pins.map((p) => p.label)).size === 1);
  const rows = $derived(
    card.pins.map((p) => {
      const [street = "", ...more] = p.detail.split(" · ");
      const lead = p.eta || (oneName ? street || p.label : p.label);
      const rest = [
        !oneName && lead !== p.label ? p.label : "",
        lead === street ? more.join(", ") : p.detail.replaceAll(" · ", ", "),
      ]
        .filter(Boolean)
        .join(", ");
      return { id: p.id, lead, rest };
    }),
  );
  const ask = $derived(
    card.pins.length > 1
      ? `“how long to ${card.pins[1]!.id}?”`
      : "“when do they close?”",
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

<div
  class="mapcard"
  class:many={card.pins.length > 4}
  style:--left={`${leftMs}ms`}
  out:leave|global
>
  <main>
    <div class="map" bind:clientWidth={width} bind:clientHeight={height}>
      <div class="tiles" aria-hidden="true">
        {#each view.tiles as t (t.key)}
          <img
            class="base"
            src={t.base}
            alt=""
            style:left={`${t.left}px`}
            style:top={`${t.top}px`}
            decoding="async"
          />
        {/each}
        {#each view.tiles as t (t.key)}
          <img
            class="roads"
            src={t.roads}
            alt=""
            style:left={`${t.left}px`}
            style:top={`${t.top}px`}
            decoding="async"
          />
        {/each}
        {#each view.tiles as t (t.key)}
          <img
            class="labels"
            src={t.labels}
            alt=""
            style:left={`${t.left}px`}
            style:top={`${t.top}px`}
            decoding="async"
          />
        {/each}
      </div>
      <div class="tint" aria-hidden="true"></div>
      <svg class="overlay" width={w} height={h} aria-hidden="true">
        {#if line}
          <polyline class="casing" points={line} />
          <polyline class="route" points={line} />
        {/if}
        {#if home}
          <circle class="start" cx={home.x} cy={home.y} r="11" />
        {/if}
      </svg>
      {#each pins as p (p.id)}
        <span
          class="badge pin"
          class:lit={active === p.id}
          style:left={`${p.x}px`}
          style:top={`${p.y}px`}
          aria-hidden="true">{p.id}</span
        >
      {/each}
      <span class="credit">Esri</span>
    </div>
  </main>
  <aside>
    <button type="button" class="close" onclick={dismiss} aria-label="Close">
      <svg viewBox="0 0 24 24" aria-hidden="true">
        <path d="M18 6 6 18M6 6l12 12" />
      </svg>
    </button>
    <h1>{card.title}</h1>
    <ol>
      {#each rows as r (r.id)}
        <li class:lit={active === r.id}>
          <span class="badge">{r.id}</span>
          <span class="lead">{r.lead}</span>
          {#if r.rest}<span class="rest">{r.rest}</span>{/if}
        </li>
      {/each}
    </ol>
    <p class="say">Say <strong>{ask}</strong></p>
  </aside>
  {#key takeover.expires_at}
    <div class="drain" aria-hidden="true" style:--from={drainFrom}></div>
  {/key}
</div>

<style>
  .mapcard {
    position: fixed;
    inset: 0;
    z-index: 25;
    display: grid;
    grid-template-columns: minmax(0, 1fr) calc(
        clamp(20rem, 30vw, 36rem) + var(--frame-x, 0px)
      );
    background: var(--stage);
    color: var(--on-stage);
    font-family: var(--font-body);
    overflow: hidden;
    user-select: none;
    --disc: calc(3.4rem * var(--ui-scale));
  }
  /* A tall screen: the map on top, the list under it. */
  @media (orientation: portrait) {
    .mapcard {
      grid-template-columns: none;
      grid-template-rows: minmax(0, 1fr) auto;
    }
  }

  /* The map keeps out from under a picture frame's lip (only stage colour
     goes there), so no pin can hide behind it. */
  main {
    position: relative;
    display: grid;
    min-height: 0;
    padding: var(--frame-y, 0px) 0 var(--frame-y, 0px) var(--frame-x, 0px);
  }
  .map {
    position: relative;
    min-height: 0;
    overflow: hidden;
    background: #1b1b1d;
  }
  .tiles img {
    position: absolute;
    width: 384px;
    height: 384px;
    max-width: none;
  }
  /* Streets for orientation only; the pins and the route are the news. */
  .tiles .base {
    filter: sepia(0.3) brightness(0.8);
  }
  .tiles .roads {
    filter: grayscale(1) brightness(1.3);
    opacity: 0.28;
  }
  .tiles .labels {
    opacity: 0.55;
  }
  /* Pull the grey map toward the theme's own stage colour. */
  .tint {
    position: absolute;
    inset: 0;
    background: var(--stage);
    mix-blend-mode: color;
    opacity: 0.55;
  }
  /* The map fades into the list, no hard edge. */
  main::after {
    content: "";
    position: absolute;
    inset: 0 0 0 auto;
    width: calc(var(--space-5) * 2);
    background: linear-gradient(to right, transparent, var(--stage));
    pointer-events: none;
  }
  @media (orientation: portrait) {
    main::after {
      inset: auto 0 0 0;
      width: auto;
      height: calc(var(--space-5) * 2);
      background: linear-gradient(to bottom, transparent, var(--stage));
    }
  }
  .overlay {
    position: absolute;
    inset: 0;
    overflow: visible;
  }
  polyline {
    fill: none;
    stroke-linecap: round;
    stroke-linejoin: round;
  }
  .casing {
    stroke: var(--stage);
    stroke-width: 16;
    opacity: 0.8;
  }
  .route {
    stroke: var(--accent);
    stroke-width: 8;
  }
  .start {
    fill: var(--on-stage);
    stroke: var(--stage);
    stroke-width: 5;
  }

  /* One disc for a place, on the map and in the list, so the eye links them. */
  .badge {
    display: grid;
    place-items: center;
    width: var(--disc);
    aspect-ratio: 1;
    border-radius: 50%;
    background: var(--accent);
    color: var(--stage);
    font-family: var(--font-display);
    font-weight: var(--weight-display);
    font-size: calc(var(--disc) * 0.52);
    line-height: 1;
  }
  .pin {
    position: absolute;
    translate: -50% -50%;
    box-shadow:
      0 0 0 calc(var(--disc) * 0.08) var(--stage),
      0 0.4rem 1.2rem rgb(0 0 0 / 0.55);
    transition: scale var(--dur-normal) var(--ease-spring);
  }
  /* The place being asked about stands out; the rest step back. */
  .pin.lit {
    scale: 1.3;
    z-index: 1;
  }
  .mapcard:has(.lit) .badge:not(.lit, .lit > .badge) {
    background: color-mix(in srgb, var(--on-stage) 82%, var(--stage));
  }
  .credit {
    position: absolute;
    left: var(--space-2);
    bottom: var(--space-2);
    color: rgb(255 255 255 / 0.45);
    font-size: var(--type-caption);
  }

  aside {
    display: grid;
    grid-template-columns: minmax(0, 1fr) auto;
    grid-template-rows: auto minmax(0, 1fr) auto;
    align-items: start;
    gap: var(--space-5) var(--space-3);
    min-width: 0;
    padding: calc(
        max(var(--space-5), env(safe-area-inset-top)) + var(--frame-y, 0px)
      )
      calc(
        max(var(--space-5), env(safe-area-inset-right)) + var(--frame-x, 0px)
      )
      calc(var(--space-5) + var(--frame-y, 0px)) var(--space-3);
  }
  @media (orientation: portrait) {
    aside {
      gap: var(--space-3);
      padding: var(--space-3) calc(var(--space-4) + var(--frame-x, 0px))
        calc(var(--space-4) + var(--frame-y, 0px));
    }
  }
  aside h1 {
    grid-area: 1 / 1;
  }
  aside ol,
  aside .say {
    grid-column: 1 / -1;
  }
  aside .say {
    align-self: end;
  }
  .close {
    grid-area: 1 / 2;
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
  h1 {
    margin: 0;
    font-family: var(--font-display);
    font-weight: var(--weight-display);
    font-size: calc(var(--type-lg) * 0.78);
    line-height: 1.05;
    letter-spacing: -0.015em;
    text-wrap: balance;
  }

  ol {
    display: grid;
    align-content: start;
    gap: var(--space-4);
    margin: 0;
    padding: 0;
    list-style: none;
    min-height: 0;
  }
  li {
    display: grid;
    grid-template-columns: var(--disc) minmax(0, 1fr);
    column-gap: var(--space-3);
    align-items: center;
  }
  .lead {
    overflow: hidden;
    white-space: nowrap;
    text-overflow: ellipsis;
    font-family: var(--font-display);
    font-weight: var(--weight-display);
    font-size: calc(var(--disc) * 0.62);
    line-height: 1.1;
    letter-spacing: -0.01em;
  }
  .rest {
    grid-column: 2;
    overflow: hidden;
    white-space: nowrap;
    text-overflow: ellipsis;
    color: var(--on-stage-soft);
    font-size: var(--type-sm);
  }
  li:has(.rest) .badge {
    grid-row: span 2;
  }
  .mapcard.many {
    --disc: calc(2.4rem * var(--ui-scale));
  }
  .mapcard.many ol {
    gap: var(--space-2);
  }
  .say {
    margin: 0;
    color: var(--on-stage-soft);
    font-size: var(--type-sm);
  }
  .say strong {
    color: var(--on-stage);
    font-weight: var(--weight-label);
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
  @media (prefers-reduced-motion: reduce) {
    .pin {
      transition: none;
    }
  }
</style>

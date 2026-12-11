<!-- SPDX-License-Identifier: Apache-2.0 -->
<!--
  A TV show for Antigua's "show me" after a TV answer: the poster on the
  left, the next episode big, and the season's episodes with the aired ones
  dimmed and the next one lit. Antigua writes every line as it should read;
  this only lays it out. The poster comes through this server (image_proxy).
-->
<script lang="ts">
  import { createClient, type components } from "@pineda-web/protocol";
  import { untrack } from "svelte";
  import { cubicInOut } from "svelte/easing";

  import "../styles/marquee.css";
  import FlapText from "./FlapText.svelte";

  type Takeover = components["schemas"]["Takeover"];
  type TvCard = components["schemas"]["TvShowTakeover"];

  interface Props {
    takeover: Takeover;
  }
  let { takeover }: Props = $props();

  const client = createClient(import.meta.env.VITE_API_URL ?? "");
  const card = $derived(takeover.card as TvCard);
  const poster = $derived(card.images?.[0]?.id ?? null);
  let posterOk = $state(true);
  let posterLoaded = $state(false);
  let retried = $state(false);
  const episodes = $derived(card.episodes ?? []);
  // Six lines, one column, so the names fit: the two before the next
  // episode, it, and what follows (the last six once the season's over).
  const ROWS = 6;
  const shown = $derived.by(() => {
    const next = episodes.findIndex((e) => e.state !== "aired");
    const at = next < 0 ? episodes.length : next;
    const from = Math.max(0, Math.min(at - 2, episodes.length - ROWS));
    return episodes.slice(from, from + ROWS);
  });

  function picture(id: string): string {
    const v = encodeURIComponent(takeover.shown_at);
    return `/api/takeover/images/${encodeURIComponent(id)}?size=full&v=${v}${retried ? "&again=1" : ""}`;
  }
  function missing(): void {
    if (retried) {
      posterOk = false;
      return;
    }
    setTimeout(() => (retried = true), 1500);
  }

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

<div class="tvcard" style:--left={`${leftMs}ms`} out:leave|global>
  <header>
    <p class="kicker mq-rise" style:--d="120ms">TV show</p>
    {#if card.hint}
      <p class="say mq-rise" style:--d="200ms">
        Say <strong>“{card.hint}”</strong>
      </p>
    {/if}
    <button type="button" class="close" onclick={dismiss} aria-label="Close">
      <svg viewBox="0 0 24 24" aria-hidden="true">
        <path d="M18 6 6 18M6 6l12 12" />
      </svg>
    </button>
  </header>
  <main>
    <aside>
      <div class="poster mq-slide" class:loaded={posterLoaded}>
        {#if poster && posterOk}
          <img
            src={picture(poster)}
            alt=""
            onload={() => (posterLoaded = true)}
            onerror={missing}
          />
        {/if}
        {#if !posterLoaded}
          <p class="postername">{card.title}</p>
        {/if}
      </div>
      {#if card.following}
        <p class="following mq-rise" style:--d="900ms">
          <svg viewBox="0 0 24 24" aria-hidden="true"
            ><path d="M20 6 9 17l-5-5" /></svg
          >
          Following — news in the morning
        </p>
      {/if}
    </aside>
    <section>
      <div class="name">
        <h1><FlapText text={card.title} start={250} /></h1>
        {#if card.subtitle}<p class="sub mq-rise" style:--d="650ms">
            {card.subtitle}
          </p>{/if}
      </div>
      {#if card.headline}
        <div class="headline mq-rise" style:--d="750ms">
          <span class="label">{card.headline.label}</span>
          <span class="big"
            ><FlapText text={card.headline.big} start={850} /></span
          >
          {#if card.headline.detail}<span class="detail"
              >{card.headline.detail}</span
            >{/if}
        </div>
      {/if}
      {#if shown.length}
        <div class="season">
          {#if card.season}<p class="seasonname">{card.season}</p>{/if}
          <ol style:--rows={shown.length}>
            {#each shown as e, i (i)}
              <li class="mq-flap {e.state}" style:--d={`${1100 + i * 80}ms`}>
                <span class="n">{e.number}</span>
                <span class="ep">{e.name}</span>
                <span class="d">{e.date}</span>
              </li>
            {/each}
          </ol>
        </div>
      {/if}
    </section>
  </main>
  <div class="drain" aria-hidden="true" style:--from={drainFrom}></div>
</div>

<style>
  .tvcard {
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
    /* Sized to the screen, not a card: one unit everything below scales by. */
    --u: min(1.6vw, 2.6vh);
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
    display: grid;
    grid-template-columns: minmax(0, 0.42fr) minmax(0, 1fr);
    gap: calc(var(--u) * 3);
    min-height: 0;
  }
  aside {
    display: flex;
    flex-direction: column;
    gap: calc(var(--u) * 1.2);
    min-height: 0;
  }
  .poster {
    position: relative;
    flex: 0 1 auto;
    aspect-ratio: 2 / 3;
    max-height: 100%;
    min-height: 0;
    border-radius: var(--radius-card);
    overflow: hidden;
    background: var(--card-weather);
    display: flex;
    align-items: flex-end;
  }
  .poster img {
    position: absolute;
    inset: 0;
    width: 100%;
    height: 100%;
    object-fit: cover;
    opacity: 0;
    transition: opacity var(--dur-mid) ease;
  }
  .poster.loaded img {
    opacity: 1;
  }
  .postername {
    margin: 0;
    padding: calc(var(--u) * 1.6);
    font-family: var(--font-clock);
    font-size: calc(var(--u) * 2.4);
    line-height: 1.05;
  }
  .following {
    margin: 0;
    display: flex;
    align-items: center;
    gap: 0.5em;
    font-size: calc(var(--u) * 1.15);
  }
  .following svg {
    width: 1.3em;
    flex-shrink: 0;
    fill: none;
    stroke: var(--accent);
    stroke-width: 2.4;
    stroke-linecap: round;
    stroke-linejoin: round;
  }

  section {
    display: flex;
    flex-direction: column;
    gap: calc(var(--u) * 1.6);
    min-width: 0;
    min-height: 0;
  }
  .name {
    display: grid;
    gap: calc(var(--u) * 0.5);
  }
  h1 {
    margin: 0;
    font-family: var(--font-display);
    font-weight: var(--weight-display);
    font-size: calc(var(--u) * 4);
    line-height: 1;
    letter-spacing: -0.01em;
    display: -webkit-box;
    -webkit-box-orient: vertical;
    -webkit-line-clamp: 2;
    line-clamp: 2;
    overflow: hidden;
    text-wrap: balance;
  }
  .sub {
    margin: 0;
    font-size: calc(var(--u) * 1.35);
    color: color-mix(in srgb, var(--on-stage) 80%, transparent);
  }
  .headline {
    display: grid;
    gap: calc(var(--u) * 0.35);
    padding: calc(var(--u) * 1.3) calc(var(--u) * 1.6);
    border-radius: var(--radius-card);
    background: color-mix(in srgb, var(--on-stage) 9%, var(--stage));
  }
  .label {
    color: var(--accent);
    font-weight: var(--weight-label);
    font-size: calc(var(--u) * 1.05);
  }
  .big {
    font-family: var(--font-display);
    font-weight: var(--weight-display);
    font-size: calc(var(--u) * 3.2);
    line-height: 1.05;
  }
  .detail {
    font-size: calc(var(--u) * 1.25);
    color: color-mix(in srgb, var(--on-stage) 80%, transparent);
  }
  .season {
    display: grid;
    overflow: hidden;
    gap: calc(var(--u) * 0.7);
    min-height: 0;
  }
  .seasonname {
    margin: 0;
    color: var(--on-stage-soft);
    font-weight: var(--weight-label);
    font-size: calc(var(--u) * 1);
    letter-spacing: 0.04em;
    text-transform: uppercase;
  }
  ol {
    margin: 0;
    padding: 0;
    list-style: none;
    display: grid;
    grid-auto-flow: column;
    grid-template-rows: repeat(var(--rows), auto);
    column-gap: calc(var(--u) * 2);
    row-gap: calc(var(--u) * 0.5);
    font-size: calc(var(--u) * 1.15);
  }
  li {
    display: grid;
    grid-template-columns: 2.2em minmax(0, 1fr) auto;
    gap: 0.6em;
    align-items: baseline;
  }
  .n {
    font-weight: var(--weight-label);
  }
  .ep {
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
  }
  .d {
    text-align: right;
  }
  li.aired {
    color: color-mix(in srgb, var(--on-stage) 42%, transparent);
  }
  li.next {
    color: var(--accent);
    font-weight: var(--weight-label);
  }

  /* A tall screen: the poster shrinks beside the name instead. */
  @media (orientation: portrait) {
    .tvcard {
      --u: min(2.6vw, 1.7vh);
    }
    main {
      grid-template-columns: 1fr;
      grid-template-rows: auto minmax(0, 1fr);
    }
    aside {
      flex-direction: row;
      align-items: flex-end;
    }
    .poster {
      width: 38%;
    }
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

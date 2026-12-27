<!-- SPDX-License-Identifier: Apache-2.0 -->
<!--
  What's coming out, for "show me what's coming out this weekend": theater
  releases as posters with their dates (a watchlist tag on the household's),
  and digital releases as a row of dated chips.
-->
<script lang="ts">
  import type { components } from "@pineda-web/protocol";

  import FlapText from "./FlapText.svelte";
  import MediaShell, { picture } from "./MediaShell.svelte";

  type Takeover = components["schemas"]["Takeover"];
  type ComingCard = components["schemas"]["ComingSoonTakeover"];

  interface Props {
    takeover: Takeover;
  }
  let { takeover }: Props = $props();
  const card = $derived(takeover.card as ComingCard);
  const ids = $derived(new Set((card.images ?? []).map((i) => i.id)));
  let gone = $state<Record<string, boolean>>({});
  const has = (id: string | null | undefined): id is string =>
    !!id && ids.has(id) && !gone[id];
</script>

<MediaShell {takeover} kicker="Coming soon" hint={card.hint ?? ""}>
  <div class="coming">
    <h1><FlapText text={card.title} start={200} /></h1>
    {#if card.theaters?.length}
      <p class="section mq-rise" style:--d="550ms">In theaters</p>
      <ul class="posters">
        {#each card.theaters as m, i (i)}
          <li class="mq-rise" style:--d={`${650 + i * 110}ms`}>
            <span class="poster">
              <span class="pname">{m.title}</span>
              {#if has(m.image)}
                <img
                  src={picture(takeover.shown_at, m.image)}
                  alt=""
                  onerror={() => (gone[m.image!] = true)}
                />
              {/if}
              {#if m.date}<span
                  class="date mq-flap"
                  style:--d={`${1000 + i * 110}ms`}>{m.date}</span
                >{/if}
              {#if m.watchlist}<span
                  class="watch mq-flap"
                  style:--d={`${1100 + i * 110}ms`}>Watchlist</span
                >{/if}
            </span>
            <span class="title">{m.title}</span>
            {#if m.meta}<span class="meta">{m.meta}</span>{/if}
          </li>
        {/each}
      </ul>
    {/if}
    {#if card.digital?.length}
      <p class="section mq-rise" style:--d="1200ms">On digital</p>
      <div class="digital">
        {#each card.digital as d, i (i)}
          <span class="chip mq-flap" style:--d={`${1300 + i * 80}ms`}
            ><strong>{d.date}</strong> · {d.title}</span
          >
        {/each}
      </div>
    {/if}
  </div>
</MediaShell>

<style>
  .coming {
    display: flex;
    flex-direction: column;
    gap: calc(var(--u) * 1);
    min-height: 0;
    overflow: hidden;
  }
  h1 {
    margin: 0 0 calc(var(--u) * 0.4);
    font-family: var(--font-display);
    font-weight: var(--weight-display);
    font-size: calc(var(--u) * 2.6);
    line-height: 1.05;
  }
  .section {
    margin: 0;
    color: var(--on-stage-soft);
    font-weight: var(--weight-label);
    font-size: calc(var(--u) * 1);
    letter-spacing: 0.04em;
    text-transform: uppercase;
  }
  .posters {
    margin: 0;
    padding: 0;
    list-style: none;
    display: grid;
    grid-template-columns: repeat(5, minmax(0, 1fr));
    gap: calc(var(--u) * 1.3);
    min-height: 0;
  }
  li {
    display: grid;
    gap: calc(var(--u) * 0.35);
    min-width: 0;
  }
  .poster {
    position: relative;
    aspect-ratio: 2 / 3;
    max-height: calc(100vh * 0.42);
    border-radius: var(--radius-card);
    overflow: hidden;
    background: var(--card-weather);
    display: flex;
    align-items: flex-end;
  }
  .pname {
    padding: calc(var(--u) * 0.9);
    font-family: var(--font-clock);
    font-size: calc(var(--u) * 1.3);
    line-height: 1.1;
  }
  .poster img {
    position: absolute;
    inset: 0;
    width: 100%;
    height: 100%;
    object-fit: cover;
  }
  .date,
  .watch {
    position: absolute;
    left: calc(var(--u) * 0.6);
    padding: 0.3em 0.7em;
    border-radius: var(--radius-pill);
    font-weight: var(--weight-label);
    font-size: calc(var(--u) * 0.95);
  }
  .date {
    top: calc(var(--u) * 0.6);
    background: color-mix(in srgb, var(--stage) 72%, transparent);
    color: var(--on-stage);
  }
  .watch {
    bottom: calc(var(--u) * 0.6);
    background: var(--accent);
    color: var(--stage);
  }
  .title {
    font-size: calc(var(--u) * 1.15);
    font-weight: var(--weight-label);
    line-height: 1.15;
    display: -webkit-box;
    -webkit-box-orient: vertical;
    -webkit-line-clamp: 2;
    line-clamp: 2;
    overflow: hidden;
  }
  .meta {
    font-size: calc(var(--u) * 0.95);
    color: var(--on-stage-soft);
  }
  .digital {
    display: flex;
    flex-wrap: wrap;
    gap: calc(var(--u) * 0.7);
    font-size: calc(var(--u) * 1.15);
  }
  .chip {
    padding: 0.45em 0.95em;
    border-radius: calc(var(--u) * 0.8);
    background: color-mix(in srgb, var(--on-stage) 9%, var(--stage));
  }
  .chip strong {
    font-weight: var(--weight-label);
  }
</style>

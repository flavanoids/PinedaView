<!-- SPDX-License-Identifier: Apache-2.0 -->
<!--
  A theater's movies for a day, for "show me what's playing tonight": day
  tabs, then one row per movie with its poster and its times by format,
  past ones struck out and the next one lit.
-->
<script lang="ts">
  import type { components } from "@pineda-web/protocol";

  import FlapText from "./FlapText.svelte";
  import MediaShell, { picture } from "./MediaShell.svelte";

  type Takeover = components["schemas"]["Takeover"];
  type ShowtimesCard = components["schemas"]["ShowtimesTakeover"];

  interface Props {
    takeover: Takeover;
  }
  let { takeover }: Props = $props();
  const card = $derived(takeover.card as ShowtimesCard);
  const ids = $derived(new Set((card.images ?? []).map((i) => i.id)));
  let gone = $state<Record<string, boolean>>({});
  const has = (id: string | null | undefined): id is string =>
    !!id && ids.has(id) && !gone[id];
</script>

<MediaShell {takeover} kicker="Showtimes" hint={card.hint ?? ""}>
  <div class="showtimes">
    <div class="head">
      <h1><FlapText text={card.theater} start={200} /></h1>
      {#if card.badge}<span class="badge mq-rise" style:--d="700ms"
          >{card.badge}</span
        >{/if}
    </div>
    {#if card.days?.length}
      <div class="days">
        {#each card.days as d, i (i)}
          <span
            class="day mq-flap"
            class:active={d.active}
            style:--d={`${450 + i * 60}ms`}>{d.label}</span
          >
        {/each}
      </div>
    {/if}
    <ul class="rows">
      {#each card.movies as m, i (i)}
        <li class="mq-rise" style:--d={`${700 + i * 150}ms`}>
          <span class="thumb">
            {#if has(m.image)}
              <img
                src={picture(takeover.shown_at, m.image, "thumb")}
                alt=""
                onerror={() => (gone[m.image!] = true)}
              />
            {/if}
          </span>
          <span class="what">
            <span class="title">{m.title}</span>
            {#if m.meta}<span class="meta">{m.meta}</span>{/if}
          </span>
          <span class="formats">
            {#each m.formats as f, j (j)}
              <span class="format" style:--row={`${1000 + i * 150 + j * 120}`}>
                <span class="fname">{f.name}</span>
                {#each f.times as t, k (k)}
                  <span
                    class="chip mq-flap {t.state}"
                    style:--d={`calc(var(--row) * 1ms + ${k * 70}ms)`}
                    >{t.time}</span
                  >
                {/each}
              </span>
            {/each}
          </span>
        </li>
      {/each}
    </ul>
    {#if card.footer}<p
        class="footer mq-rise"
        style:--d={`${900 + card.movies.length * 150}ms`}
      >
        {card.footer}
      </p>{/if}
  </div>
</MediaShell>

<style>
  .showtimes {
    display: grid;
    grid-template-rows: auto auto minmax(0, 1fr) auto;
    gap: calc(var(--u) * 1.1);
    min-height: 0;
  }
  .head {
    display: flex;
    align-items: center;
    gap: calc(var(--u) * 1);
    min-width: 0;
  }
  h1 {
    margin: 0;
    font-family: var(--font-display);
    font-weight: var(--weight-display);
    font-size: calc(var(--u) * 2.6);
    line-height: 1.05;
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
  }
  .badge {
    flex-shrink: 0;
    padding: 0.3em 0.8em;
    border: 1.5px solid var(--accent);
    border-radius: var(--radius-pill);
    color: var(--accent);
    font-weight: var(--weight-label);
    font-size: calc(var(--u) * 0.95);
  }
  .days {
    display: flex;
    gap: calc(var(--u) * 0.6);
    font-size: calc(var(--u) * 1.1);
  }
  .day {
    padding: 0.35em 0.95em;
    border-radius: var(--radius-pill);
    background: color-mix(in srgb, var(--on-stage) 8%, var(--stage));
    color: color-mix(in srgb, var(--on-stage) 80%, transparent);
  }
  .day.active {
    background: var(--on-stage);
    color: var(--stage);
    font-weight: var(--weight-label);
  }
  .rows {
    margin: 0;
    padding: 0;
    list-style: none;
    display: flex;
    flex-direction: column;
    gap: calc(var(--u) * 0.7);
    min-height: 0;
    overflow: hidden;
  }
  li {
    display: grid;
    grid-template-columns: calc(var(--u) * 3.6) minmax(0, 0.42fr) minmax(
        0,
        1fr
      );
    gap: calc(var(--u) * 1.3);
    align-items: center;
    padding: calc(var(--u) * 0.6) calc(var(--u) * 0.9);
    border-radius: var(--radius-card);
    background: color-mix(in srgb, var(--on-stage) 5%, var(--stage));
  }
  .thumb {
    position: relative;
    aspect-ratio: 2 / 3;
    border-radius: calc(var(--u) * 0.5);
    overflow: hidden;
    background: var(--card-weather);
  }
  .thumb img {
    position: absolute;
    inset: 0;
    width: 100%;
    height: 100%;
    object-fit: cover;
  }
  .what {
    display: grid;
    gap: calc(var(--u) * 0.25);
    min-width: 0;
  }
  .title {
    font-family: var(--font-display);
    font-weight: var(--weight-display);
    font-size: calc(var(--u) * 1.5);
    line-height: 1.1;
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
  .formats {
    display: grid;
    gap: calc(var(--u) * 0.5);
  }
  .format {
    display: flex;
    align-items: center;
    flex-wrap: nowrap;
    overflow: hidden;
    white-space: nowrap;
    gap: calc(var(--u) * 0.5);
    font-size: calc(var(--u) * 1.1);
  }
  .fname {
    width: 5.6em;
    font-size: 0.8em;
    font-weight: var(--weight-label);
    letter-spacing: 0.04em;
    color: var(--on-stage-soft);
  }
  .chip {
    padding: 0.3em 0.8em;
    border-radius: var(--radius-pill);
    background: color-mix(in srgb, var(--on-stage) 11%, var(--stage));
  }
  .chip.past {
    background: color-mix(in srgb, var(--on-stage) 5%, var(--stage));
    color: color-mix(in srgb, var(--on-stage) 40%, transparent);
    text-decoration: line-through;
  }
  .chip.next {
    background: var(--accent);
    color: var(--stage);
    font-weight: var(--weight-label);
  }
  .footer {
    margin: 0;
    font-size: calc(var(--u) * 1.05);
    color: var(--on-stage-soft);
  }
</style>

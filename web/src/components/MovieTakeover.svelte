<!-- SPDX-License-Identifier: Apache-2.0 -->
<!--
  A movie for Antigua's "show me": poster left; the title, scores, release
  dates and cast right; today's times at the household's theater along the
  bottom, past ones struck out and the next one lit. Antigua writes every
  line as it should read.
-->
<script lang="ts">
  import type { components } from "@pineda-web/protocol";

  import FlapText from "./FlapText.svelte";
  import MediaShell, { initials, picture } from "./MediaShell.svelte";

  type Takeover = components["schemas"]["Takeover"];
  type MovieCard = components["schemas"]["MovieTakeover"];

  interface Props {
    takeover: Takeover;
  }
  let { takeover }: Props = $props();
  const card = $derived(takeover.card as MovieCard);
  const ids = $derived(new Set((card.images ?? []).map((i) => i.id)));
  let gone = $state<Record<string, boolean>>({});
  const has = (id: string | null | undefined): id is string =>
    !!id && ids.has(id) && !gone[id];
</script>

<MediaShell {takeover} kicker="Movie" hint={card.hint ?? ""}>
  <div class="movie">
    <div class="poster mq-slide">
      <p class="postername">{card.title}</p>
      {#if has("P")}
        <img
          src={picture(takeover.shown_at, "P")}
          alt=""
          onerror={() => (gone["P"] = true)}
        />
      {/if}
    </div>
    <div class="about">
      <div class="name">
        <h1><FlapText text={card.title} start={250} /></h1>
        {#if card.subtitle}<p class="sub mq-rise" style:--d="650ms">
            {card.subtitle}
          </p>{/if}
      </div>
      {#if card.scores?.length}
        <div class="scores" style:--n={card.scores.length}>
          {#each card.scores as s, i (i)}
            <div class="score mq-rise" style:--d={`${700 + i * 70}ms`}>
              <span class="value"
                ><FlapText text={s.value} start={800 + i * 70} /></span
              >
              <span class="label">{s.label}</span>
            </div>
          {/each}
        </div>
      {/if}
      {#if card.facts?.length}
        <dl class="facts">
          {#each card.facts as f, i (i)}
            <dt class="mq-rise" style:--d={`${850 + i * 70}ms`}>{f.label}</dt>
            <dd
              class="mq-rise"
              class:dim={f.dim}
              style:--d={`${850 + i * 70}ms`}
            >
              {f.value}
            </dd>
          {/each}
        </dl>
      {/if}
      {#if card.cast?.length}
        <ul class="cast">
          {#each card.cast as c, i (i)}
            <li class="mq-rise" style:--d={`${1150 + i * 70}ms`}>
              <span class="face">
                {initials(c.name)}
                {#if has(c.image)}
                  <img
                    src={picture(takeover.shown_at, c.image, "thumb")}
                    alt=""
                    onerror={() => (gone[c.image!] = true)}
                  />
                {/if}
              </span>
              <span class="who">{c.name}</span>
              {#if c.role}<span class="role">{c.role}</span>{/if}
            </li>
          {/each}
        </ul>
      {/if}
    </div>
    {#if card.times?.length || card.price}
      <div class="times">
        {#if card.times_label}<span class="where mq-rise" style:--d="1300ms"
            >{card.times_label}</span
          >{/if}
        {#each card.times ?? [] as t, i (i)}
          <span class="chip mq-flap {t.state}" style:--d={`${1400 + i * 90}ms`}
            >{t.time}</span
          >
        {/each}
        <span class="spacer"></span>
        {#if card.price}<span class="price mq-rise" style:--d="1500ms"
            >{card.price}</span
          >{/if}
      </div>
    {/if}
  </div>
</MediaShell>

<style>
  .movie {
    display: grid;
    grid-template-columns: minmax(0, 0.42fr) minmax(0, 1fr);
    grid-template-rows: minmax(0, 1fr) auto;
    column-gap: calc(var(--u) * 3);
    row-gap: calc(var(--u) * 1.4);
    min-height: 0;
  }
  .poster {
    position: relative;
    align-self: start;
    aspect-ratio: 2 / 3;
    max-height: 100%;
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
  }
  .postername {
    margin: 0;
    padding: calc(var(--u) * 1.6);
    font-family: var(--font-clock);
    font-size: calc(var(--u) * 2.4);
    line-height: 1.05;
  }
  .about {
    display: flex;
    flex-direction: column;
    gap: calc(var(--u) * 1.2);
    min-width: 0;
    min-height: 0;
    overflow: hidden;
  }
  .name {
    display: grid;
    gap: calc(var(--u) * 0.5);
  }
  h1 {
    margin: 0;
    font-family: var(--font-display);
    font-weight: var(--weight-display);
    font-size: calc(var(--u) * 3.3);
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
    font-size: calc(var(--u) * 1.3);
    color: color-mix(in srgb, var(--on-stage) 80%, transparent);
  }
  .scores {
    display: grid;
    grid-template-columns: repeat(var(--n), minmax(0, 1fr));
    gap: calc(var(--u) * 1);
  }
  .score {
    display: grid;
    gap: calc(var(--u) * 0.2);
    padding: calc(var(--u) * 0.7) calc(var(--u) * 1.1);
    border-radius: var(--radius-card);
    background: color-mix(in srgb, var(--on-stage) 9%, var(--stage));
  }
  .value {
    font-family: var(--font-display);
    font-weight: var(--weight-display);
    font-size: calc(var(--u) * 2.2);
    line-height: 1;
  }
  .label {
    font-size: calc(var(--u) * 0.95);
    color: var(--on-stage-soft);
  }
  .facts {
    margin: 0;
    display: grid;
    grid-template-columns: auto minmax(0, 1fr);
    column-gap: calc(var(--u) * 2);
    row-gap: calc(var(--u) * 0.3);
    font-size: calc(var(--u) * 1.2);
  }
  dt {
    color: var(--on-stage-soft);
  }
  dd {
    margin: 0;
  }
  dd.dim {
    color: var(--on-stage-soft);
  }
  .cast {
    margin: 0;
    padding: 0;
    list-style: none;
    display: flex;
    gap: calc(var(--u) * 1.4);
  }
  .cast li {
    width: calc(var(--u) * 7);
    display: grid;
    justify-items: center;
    gap: calc(var(--u) * 0.3);
    text-align: center;
  }
  .face {
    position: relative;
    width: calc(var(--u) * 3.8);
    aspect-ratio: 1;
    border-radius: 50%;
    overflow: hidden;
    display: grid;
    place-items: center;
    background: var(--card-phrase);
    font-weight: var(--weight-label);
    font-size: calc(var(--u) * 1.4);
  }
  .face img {
    position: absolute;
    inset: 0;
    width: 100%;
    height: 100%;
    object-fit: cover;
  }
  .who,
  .role {
    max-width: 100%;
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
    line-height: 1.15;
  }
  .who {
    font-size: calc(var(--u) * 0.95);
    font-weight: var(--weight-label);
  }
  .role {
    font-size: calc(var(--u) * 0.85);
    color: var(--on-stage-soft);
  }
  .times {
    grid-column: 1 / -1;
    display: flex;
    align-items: center;
    flex-wrap: nowrap;
    overflow: hidden;
    white-space: nowrap;
    gap: calc(var(--u) * 0.7);
    font-size: calc(var(--u) * 1.2);
  }
  .where,
  .price {
    color: var(--on-stage-soft);
  }
  .spacer {
    flex: 1;
  }
  .chip {
    padding: 0.35em 0.85em;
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
  @media (orientation: portrait) {
    .movie {
      grid-template-columns: 1fr;
      grid-template-rows: auto minmax(0, 1fr) auto;
    }
    .poster {
      width: 40%;
    }
  }
</style>

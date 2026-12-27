<!-- SPDX-License-Identifier: Apache-2.0 -->
<!--
  Anyone with a Wikipedia article, for Antigua's "show me" after "who was
  Frida Kahlo": their photos fill the right of the screen in turn, crossfading
  slowly, and fade into the stage; the name, a summary, facts and one row (a band's members, a politician's
  offices, albums, works or films) sit over the dark side. Antigua writes
  every line as it should read.
-->
<script lang="ts">
  import type { components } from "@pineda-web/protocol";
  import { fade } from "svelte/transition";

  import FlapText from "./FlapText.svelte";
  import MediaShell, { initials, picture } from "./MediaShell.svelte";

  type Takeover = components["schemas"]["Takeover"];
  type ProfileCard = components["schemas"]["ProfileTakeover"];

  interface Props {
    takeover: Takeover;
  }
  let { takeover }: Props = $props();
  const card = $derived(takeover.card as ProfileCard);
  const ids = $derived(new Set((card.images ?? []).map((i) => i.id)));
  let gone = $state<Record<string, boolean>>({});
  const has = (id: string | null | undefined): id is string =>
    !!id && ids.has(id) && !gone[id];
  const row = $derived(card.row ?? []);
  // Six facts fit only when there's no row under them.
  const facts = $derived((card.facts ?? []).slice(0, card.row?.length ? 5 : 6));
  const rowAt = $derived(800 + facts.length * 80);
  // A long word can't wrap ("Ocasio-Cortez"): the name shrinks to fit it.
  const longest = $derived(
    Math.max(...card.name.split(/\s+/).map((w) => w.length)),
  );
  const nameSize = $derived(Math.min(4.6, 43 / Math.max(1, longest)));

  // Photos take turns, a slow crossfade every few seconds; one that fails
  // to load drops out of the turn. Better photos can arrive while the card
  // is up (Antigua chooses them after it went up): the one showing fades
  // out as a new one fades in, never a blink.
  const HOLD_MS = 7000;
  const shots = $derived(
    (card.photos?.length ? card.photos : ["P"]).filter((id) => has(id)),
  );
  let litId = $state<string | null>(null);
  const lit = $derived(Math.max(0, shots.indexOf(litId ?? "")));
  $effect(() => {
    if (litId === null || !shots.includes(litId)) {
      litId =
        litId === null ? (shots[0] ?? null) : (shots[1] ?? shots[0] ?? null);
    }
  });
  $effect(() => {
    if (shots.length < 2) return;
    const timer = setInterval(() => {
      litId = shots[(shots.indexOf(litId ?? "") + 1) % shots.length] ?? null;
    }, HOLD_MS);
    return () => clearInterval(timer);
  });
</script>

<MediaShell {takeover} kicker={card.kicker ?? "Person"} hint={card.hint ?? ""}>
  <div class="bleed" aria-hidden="true">
    <span class="ini">{initials(card.name)}</span>
    {#each shots as id, i (id)}
      <img
        class:on={i === lit}
        src={picture(takeover.shown_at, id)}
        alt=""
        onerror={() => (gone[id] = true)}
        out:fade={{ duration: 2400 }}
      />
    {/each}
  </div>
  <div class="profile">
    <div class="name">
      <h1 style:--size={nameSize}>
        <FlapText text={card.name} start={250} />
      </h1>
      {#if card.subtitle}
        <p class="sub mq-rise" style:--d="650ms">{card.subtitle}</p>
      {/if}
    </div>
    {#if card.summary}
      <p class="summary mq-rise" style:--d="750ms">{card.summary}</p>
    {/if}
    {#if facts.length}
      <dl class="facts">
        {#each facts as f, i (i)}
          <dt class="mq-rise" style:--d={`${800 + i * 80}ms`}>{f.label}</dt>
          <dd class="mq-rise" style:--d={`${800 + i * 80}ms`}>{f.value}</dd>
        {/each}
      </dl>
    {/if}
    {#if row.length}
      <div class="row">
        {#if card.row_label}
          <p class="section mq-rise" style:--d={`${rowAt}ms`}>
            {card.row_label}
          </p>
        {/if}
        <ul class={card.row_style ?? "tiles"} style:--n={row.length}>
          {#each row as r, i (i)}
            <li class="mq-flap" style:--d={`${rowAt + 100 + i * 90}ms`}>
              {#if card.row_style === "text"}
                {#if r.meta}<span class="when">{r.meta}</span>{/if}
                <span class="title">{r.title}</span>
              {:else}
                <span class="pic">
                  {#if card.row_style === "faces"}{initials(r.title)}{/if}
                  {#if has(r.image)}
                    <img
                      src={picture(takeover.shown_at, r.image, "thumb")}
                      alt=""
                      onerror={() => (gone[r.image!] = true)}
                    />
                  {/if}
                </span>
                <span class="title">{r.title}</span>
                {#if r.meta}<span class="meta">{r.meta}</span>{/if}
              {/if}
            </li>
          {/each}
        </ul>
      </div>
    {/if}
  </div>
</MediaShell>

<style>
  /* Behind the header and the text, above the stage (MediaShell is its own
     stacking context). */
  .bleed {
    position: absolute;
    inset: 0 0 0 38%;
    z-index: -1;
    display: grid;
    place-items: center;
    overflow: hidden;
    background: linear-gradient(
      160deg,
      var(--card-phrase),
      color-mix(in srgb, var(--card-phrase) 30%, var(--stage))
    );
  }
  .ini {
    font-family: var(--font-display);
    font-weight: var(--weight-display);
    font-size: calc(var(--u) * 10);
    opacity: 0.35;
  }
  .bleed img {
    position: absolute;
    inset: 0;
    width: 100%;
    height: 100%;
    object-fit: cover;
    /* Faces sit high in portraits. */
    object-position: 50% 22%;
    opacity: 0;
    transition: opacity 2.4s ease-in-out;
  }
  .bleed img.on {
    opacity: 1;
  }
  .bleed::after {
    content: "";
    position: absolute;
    inset: 0;
    background:
      linear-gradient(
        90deg,
        var(--stage) 0%,
        color-mix(in srgb, var(--stage) 75%, transparent) 22%,
        transparent 55%
      ),
      linear-gradient(0deg, var(--stage) 0%, transparent 32%),
      linear-gradient(
        180deg,
        color-mix(in srgb, var(--stage) 80%, transparent) 0%,
        transparent 16%
      );
  }
  .profile {
    display: flex;
    flex-direction: column;
    gap: calc(var(--u) * 1.1);
    max-width: 58%;
    min-height: 0;
    overflow: hidden;
  }
  .profile > * {
    flex-shrink: 0;
  }
  .name {
    display: grid;
    gap: calc(var(--u) * 0.6);
  }
  h1 {
    margin: 0;
    font-family: var(--font-display);
    font-weight: var(--weight-display);
    font-size: calc(var(--u) * var(--size, 4.6));
    line-height: 1;
    letter-spacing: -0.015em;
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
    color: color-mix(in srgb, var(--on-stage) 82%, transparent);
  }
  .summary {
    margin: 0;
    max-width: 38em;
    font-size: calc(var(--u) * 1.15);
    line-height: 1.4;
    color: color-mix(in srgb, var(--on-stage) 88%, transparent);
    display: -webkit-box;
    -webkit-box-orient: vertical;
    -webkit-line-clamp: 3;
    line-clamp: 3;
    overflow: hidden;
  }
  .facts {
    margin: 0;
    display: grid;
    grid-template-columns: auto minmax(0, 1fr);
    align-content: start;
    column-gap: calc(var(--u) * 2);
    row-gap: calc(var(--u) * 0.35);
    font-size: calc(var(--u) * 1.2);
  }
  dt {
    color: var(--on-stage-soft);
  }
  dd {
    margin: 0;
    display: -webkit-box;
    -webkit-box-orient: vertical;
    -webkit-line-clamp: 2;
    line-clamp: 2;
    overflow: hidden;
  }
  .row {
    margin-top: auto;
    display: grid;
    gap: calc(var(--u) * 0.8);
  }
  .section {
    margin: 0;
    color: var(--on-stage-soft);
    font-weight: var(--weight-label);
    font-size: calc(var(--u) * 1);
  }
  ul {
    margin: 0;
    padding: 0;
    list-style: none;
  }
  .tiles {
    display: grid;
    grid-template-columns: repeat(4, minmax(0, 1fr));
    gap: calc(var(--u) * 1.1);
  }
  .tiles li,
  .faces li {
    display: grid;
    gap: calc(var(--u) * 0.3);
    min-width: 0;
  }
  .pic {
    position: relative;
    overflow: hidden;
    display: grid;
    place-items: center;
    background: var(--card-weather);
  }
  .pic img {
    position: absolute;
    inset: 0;
    width: 100%;
    height: 100%;
    object-fit: cover;
  }
  .tiles .pic {
    aspect-ratio: 1;
    max-height: calc(var(--u) * 6.5);
    border-radius: calc(var(--u) * 0.6);
  }
  .faces {
    display: grid;
    grid-template-columns: repeat(var(--n), minmax(0, calc(var(--u) * 7)));
    gap: calc(var(--u) * 1);
  }
  .faces li {
    justify-items: center;
    text-align: center;
  }
  .faces .pic {
    width: calc(var(--u) * 4.4);
    aspect-ratio: 1;
    border-radius: 50%;
    background: var(--card-phrase);
    font-weight: var(--weight-label);
    font-size: calc(var(--u) * 1.3);
  }
  .text {
    display: grid;
    grid-template-columns: repeat(var(--n), minmax(0, calc(var(--u) * 12)));
    gap: calc(var(--u) * 0.9);
  }
  .text li {
    display: grid;
    align-content: start;
    gap: calc(var(--u) * 0.25);
    padding: calc(var(--u) * 0.8) calc(var(--u) * 1);
    border-radius: var(--radius-card);
    background: color-mix(in srgb, var(--on-stage) 9%, var(--stage));
  }
  .text .title {
    -webkit-line-clamp: 3;
    line-clamp: 3;
  }
  .when {
    color: var(--accent);
    font-weight: var(--weight-label);
    font-size: calc(var(--u) * 0.95);
  }
  .title {
    font-size: calc(var(--u) * 1);
    font-weight: var(--weight-label);
    line-height: 1.15;
    display: -webkit-box;
    -webkit-box-orient: vertical;
    -webkit-line-clamp: 2;
    line-clamp: 2;
    overflow: hidden;
  }
  .faces .title {
    text-align: center;
    font-size: calc(var(--u) * 0.95);
  }
  .tiles .title {
    max-width: 100%;
    display: block;
    white-space: nowrap;
    text-overflow: ellipsis;
  }
  .meta {
    font-size: calc(var(--u) * 0.85);
    color: var(--on-stage-soft);
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
    max-width: 100%;
  }
  @media (prefers-reduced-motion: reduce) {
    .bleed img {
      transition: none;
    }
  }
  @media (prefers-reduced-motion: no-preference) {
    .bleed {
      animation: reveal 1.6s cubic-bezier(0.16, 1, 0.3, 1) both;
    }
  }
  @keyframes reveal {
    from {
      opacity: 0;
      transform: scale(1.06);
    }
  }
  @media (orientation: portrait) {
    .bleed {
      inset: 0 0 45% 0;
    }
    .bleed::after {
      background: linear-gradient(0deg, var(--stage) 0%, transparent 60%);
    }
    .profile {
      max-width: none;
      padding-top: 38vh;
    }
  }
</style>

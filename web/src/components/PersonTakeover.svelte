<!-- SPDX-License-Identifier: Apache-2.0 -->
<!--
  An actor or director: the photo left; the name, what they're in now, and
  what they're known for (posters) right.
-->
<script lang="ts">
  import type { components } from "@pineda-web/protocol";

  import FlapText from "./FlapText.svelte";
  import MediaShell, { initials, picture } from "./MediaShell.svelte";

  type Takeover = components["schemas"]["Takeover"];
  type PersonCard = components["schemas"]["PersonTakeover"];

  interface Props {
    takeover: Takeover;
  }
  let { takeover }: Props = $props();
  const card = $derived(takeover.card as PersonCard);
  const ids = $derived(new Set((card.images ?? []).map((i) => i.id)));
  let gone = $state<Record<string, boolean>>({});
  const has = (id: string | null | undefined): id is string =>
    !!id && ids.has(id) && !gone[id];
</script>

<MediaShell {takeover} kicker="Person" hint={card.hint ?? ""}>
  <div class="person">
    <div class="photo mq-slide">
      <span class="ini">{initials(card.name)}</span>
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
        <h1><FlapText text={card.name} start={250} /></h1>
        {#if card.subtitle}<p class="sub mq-rise" style:--d="700ms">
            {card.subtitle}
          </p>{/if}
      </div>
      {#if card.now}
        <div class="now mq-rise" style:--d="850ms">
          <span class="nowthumb">
            {#if has(card.now.image)}
              <img
                src={picture(takeover.shown_at, card.now.image, "thumb")}
                alt=""
                onerror={() => (gone[card.now!.image!] = true)}
              />
            {/if}
          </span>
          <span class="nowtext">
            {#if card.now_label}<span class="label">{card.now_label}</span>{/if}
            <span class="title">{card.now.title}</span>
            {#if card.now.meta}<span class="meta">{card.now.meta}</span>{/if}
          </span>
        </div>
      {/if}
      {#if card.known_for?.length}
        <div class="known">
          <p class="section mq-rise" style:--d="1050ms">Known for</p>
          <ul>
            {#each card.known_for as k, i (i)}
              <li class="mq-flap" style:--d={`${1150 + i * 90}ms`}>
                <span class="poster">
                  {#if has(k.image)}
                    <img
                      src={picture(takeover.shown_at, k.image, "thumb")}
                      alt=""
                      onerror={() => (gone[k.image!] = true)}
                    />
                  {/if}
                </span>
                <span class="title">{k.title}</span>
                {#if k.meta}<span class="meta">{k.meta}</span>{/if}
              </li>
            {/each}
          </ul>
        </div>
      {/if}
    </div>
  </div>
</MediaShell>

<style>
  .person {
    display: grid;
    grid-template-columns: minmax(0, 0.4fr) minmax(0, 1fr);
    gap: calc(var(--u) * 3);
    min-height: 0;
  }
  .photo {
    position: relative;
    align-self: start;
    aspect-ratio: 2 / 3;
    max-height: 100%;
    border-radius: var(--radius-card);
    overflow: hidden;
    background: var(--card-phrase);
    display: grid;
    place-items: center;
  }
  .ini {
    font-family: var(--font-display);
    font-weight: var(--weight-display);
    font-size: calc(var(--u) * 5);
    opacity: 0.6;
  }
  .photo img,
  .nowthumb img,
  .poster img {
    position: absolute;
    inset: 0;
    width: 100%;
    height: 100%;
    object-fit: cover;
  }
  .about {
    display: flex;
    flex-direction: column;
    gap: calc(var(--u) * 1.6);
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
    font-size: calc(var(--u) * 3.6);
    line-height: 1;
  }
  .sub {
    margin: 0;
    font-size: calc(var(--u) * 1.3);
    color: color-mix(in srgb, var(--on-stage) 80%, transparent);
  }
  .now {
    display: flex;
    align-items: center;
    gap: calc(var(--u) * 1.2);
    padding: calc(var(--u) * 1) calc(var(--u) * 1.3);
    border-radius: var(--radius-card);
    background: color-mix(in srgb, var(--on-stage) 9%, var(--stage));
  }
  .nowthumb {
    position: relative;
    flex-shrink: 0;
    width: calc(var(--u) * 3.6);
    aspect-ratio: 2 / 3;
    border-radius: calc(var(--u) * 0.5);
    overflow: hidden;
    background: var(--card-weather);
  }
  .nowtext {
    display: grid;
    gap: calc(var(--u) * 0.2);
  }
  .label {
    color: var(--accent);
    font-weight: var(--weight-label);
    font-size: calc(var(--u) * 1);
  }
  .now .title {
    font-family: var(--font-display);
    font-weight: var(--weight-display);
    font-size: calc(var(--u) * 1.9);
  }
  .meta {
    font-size: calc(var(--u) * 1);
    color: var(--on-stage-soft);
  }
  .known {
    display: grid;
    gap: calc(var(--u) * 0.8);
    min-height: 0;
  }
  .section {
    margin: 0;
    color: var(--on-stage-soft);
    font-weight: var(--weight-label);
    font-size: calc(var(--u) * 1);
    letter-spacing: 0.04em;
    text-transform: uppercase;
  }
  ul {
    margin: 0;
    padding: 0;
    list-style: none;
    display: grid;
    grid-template-columns: repeat(5, minmax(0, 1fr));
    gap: calc(var(--u) * 1.1);
  }
  li {
    display: grid;
    gap: calc(var(--u) * 0.35);
    min-width: 0;
  }
  .poster {
    position: relative;
    aspect-ratio: 2 / 3;
    border-radius: calc(var(--u) * 0.7);
    overflow: hidden;
    background: var(--card-weather);
  }
  li .title {
    font-size: calc(var(--u) * 1.05);
    font-weight: var(--weight-label);
    line-height: 1.15;
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
  }
  li .meta {
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
  }
  .poster {
    max-height: calc(100vh * 0.26);
  }
</style>

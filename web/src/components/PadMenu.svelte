<!-- SPDX-License-Identifier: Apache-2.0 -->
<script lang="ts">
  /**
   * The controller's menu (components/PadLayer): the touchpad opens it. For
   * now a games shelf (continue where it was saved, or a new game); sections
   * are a list, so more can follow. Driven by `move`/`select` from the
   * layer, never by focus or the keyboard: the kiosk has neither.
   *
   * Console-style, and cheap on the Pi (transforms and opacity only): the
   * sheet rises in with its rows one after another, one highlight glides
   * between choices with a little overshoot, the card it's on glows, an
   * edge bumps rather than wraps, and choosing presses the highlight in and
   * zooms the card as the game starts loading.
   */
  import { tick } from "svelte";

  import PadGlyph from "./PadGlyph.svelte";
  import { clock } from "../lib/time.svelte";

  export interface MenuGame {
    slug: string;
    name: string;
    saved_at: string | null;
  }
  interface Choice {
    fresh: boolean;
    label: string;
  }
  interface Props {
    games: MenuGame[] | null;
    /** Connected controllers, shown as lights in the top bar. */
    pads: number;
    onPlay: (game: MenuGame, fresh: boolean) => void;
  }
  let { games, pads, onPlay }: Props = $props();

  function choices(game: MenuGame): Choice[] {
    return game.saved_at
      ? [
          { fresh: false, label: "Continue" },
          { fresh: true, label: "New game" },
        ]
      : [{ fresh: true, label: "Play" }];
  }

  let row = $state(0);
  let col = $state(0);
  let launching = $state(false);
  /** Which way the highlight last bumped; `bumps` restarts the animation. */
  let bump = $state<"left" | "right" | "up" | "down" | null>(null);
  let bumps = $state(0);
  let pressed = $state(0);

  let shelf = $state<HTMLElement>();
  let cursor = $state({ x: 0, y: 0, w: 0, h: 0, shown: false });

  /** Put the highlight on the focused choice (its box, in the shelf). */
  async function place(): Promise<void> {
    await tick();
    const el = shelf?.querySelector<HTMLElement>(".choice.on");
    if (!el || !shelf) return;
    // Layout offsets up to the shelf: what the cards' transforms don't move.
    let x = 0;
    let y = 0;
    for (
      let at: HTMLElement | null = el;
      at && at !== shelf;
      at = at.offsetParent as HTMLElement | null
    ) {
      x += at.offsetLeft;
      y += at.offsetTop;
    }
    cursor = {
      x,
      y,
      w: el.offsetWidth,
      h: el.offsetHeight,
      shown: true,
    };
  }

  $effect(() => {
    void games;
    void row;
    void col;
    void place();
  });

  /** "moved", or "edge" when there's nowhere further that way. */
  export function move(
    dir: "up" | "down" | "left" | "right",
  ): "moved" | "edge" {
    const list = games ?? [];
    if (!list.length || launching) return "edge";
    let r = row;
    let c = col;
    if (dir === "up") r -= 1;
    if (dir === "down") r += 1;
    if (dir === "left") c -= 1;
    if (dir === "right") c += 1;
    const game = list[r];
    if (!game) return edge(dir);
    const n = choices(game).length;
    if (dir === "left" || dir === "right") {
      if (c < 0 || c >= n) return edge(dir);
    } else c = Math.min(c, n - 1);
    row = r;
    col = c;
    return "moved";
  }

  function edge(dir: "up" | "down" | "left" | "right"): "edge" {
    bump = dir;
    bumps++;
    return "edge";
  }

  /** Choose: false when there's nothing to choose. */
  export function select(): boolean {
    const game = games?.[row];
    const choice = game ? choices(game)[col] : undefined;
    if (!game || !choice || launching) return false;
    bump = null;
    pressed++;
    launching = true;
    // Straight away: the press plays out while the game loads behind it.
    onPlay(game, choice.fresh);
    return true;
  }

  function savedWhen(iso: string): string {
    const mins = Math.round((Date.now() - Date.parse(iso)) / 60_000);
    if (mins < 1) return "Saved just now";
    if (mins < 60) return `Saved ${mins} min ago`;
    const hours = Math.round(mins / 60);
    if (hours < 24) return `Saved ${hours} h ago`;
    const days = Math.round(hours / 24);
    return `Saved ${days} day${days === 1 ? "" : "s"} ago`;
  }

  const time = $derived(
    clock.now.toLocaleTimeString([], { hour: "numeric", minute: "2-digit" }),
  );

  /** A game tile's block art: four tetrominoes (x, y in cells, colour). */
  const BLOCKS: [number, number, number][] = [
    [0, 5, 0],
    [1, 5, 0],
    [2, 5, 0],
    [1, 4, 0],
    [3, 5, 1],
    [4, 5, 1],
    [4, 4, 1],
    [4, 3, 1],
    [0, 3, 2],
    [0, 4, 2],
    [1, 3, 2],
    [2, 3, 2],
    [2, 1, 3],
    [3, 1, 3],
    [2, 2, 3],
    [3, 2, 3],
  ];
  const PALETTES = [
    ["#4fc3f7", "#ffb74d", "#e57373", "#81c784"],
    ["#ba68c8", "#4dd0e1", "#fff176", "#ff8a65"],
  ];
  function palette(slug: string): string[] {
    const sum = [...slug].reduce((a, ch) => a + ch.charCodeAt(0), 0);
    return PALETTES[sum % PALETTES.length] ?? PALETTES[0] ?? [];
  }
</script>

<div
  class="menu"
  class:launching
  role="dialog"
  aria-modal="true"
  aria-label="Menu"
>
  <div class="sheet">
    <header class="bar rise" style:--i="0">
      <h1>Menu</h1>
      <div class="status">
        <span
          class="pads"
          role="img"
          aria-label="{pads} controller{pads === 1 ? '' : 's'} on"
        >
          {#each [0, 1] as i (i)}
            <span class="light" class:lit={i < pads}></span>
          {/each}
        </span>
        <span class="time">{time}</span>
      </div>
    </header>

    <h2 class="rise" style:--i="1">Games</h2>
    {#if games === null}
      <p class="note rise" style:--i="2">Loading…</p>
    {:else if games.length === 0}
      <p class="note rise" style:--i="2">No games on this display.</p>
    {:else}
      <div class="shelf" bind:this={shelf}>
        <div
          class="cursor"
          class:shown={cursor.shown}
          style:transform="translate({cursor.x}px, {cursor.y}px)"
          style:width="{cursor.w}px"
          style:height="{cursor.h}px"
        >
          {#key `${bumps}.${pressed}`}
            <span
              class="glow"
              class:bump-left={bump === "left"}
              class:bump-right={bump === "right"}
              class:bump-up={bump === "up"}
              class:bump-down={bump === "down"}
              class:press={launching}
            ></span>
          {/key}
        </div>
        {#each games as game, r (game.slug)}
          {@const colours = palette(game.slug)}
          <div class="game rise" class:focus={r === row} style:--i={r + 2}>
            <svg class="art" viewBox="0 0 50 60" aria-hidden="true">
              <rect width="50" height="60" rx="6" class="art-bg" />
              {#each BLOCKS as [x, y, c], k (k)}
                <rect
                  x={x * 10 + 1}
                  y={y * 10 - 0.5}
                  width="8.6"
                  height="8.6"
                  rx="1.4"
                  fill={colours[c]}
                />
              {/each}
            </svg>
            <div class="text">
              <div class="name">{game.name}</div>
              <div class="saved">
                {game.saved_at ? savedWhen(game.saved_at) : "Not played yet"}
              </div>
            </div>
            <div class="choices">
              {#each choices(game) as choice, c (choice.label)}
                <span class="choice" class:on={r === row && c === col}
                  >{choice.label}</span
                >
              {/each}
            </div>
          </div>
        {/each}
      </div>
      <p class="note rise" style:--i={games.length + 2}>
        Two controllers on? Pick 2 PLAYER on the title screen.
      </p>
    {/if}
    <footer class="rise" style:--i={(games?.length ?? 0) + 3}>
      <span><PadGlyph glyph="cross" /> Choose</span>
      <span><PadGlyph glyph="circle" /> Back</span>
      <span><PadGlyph glyph="options" /> Help</span>
    </footer>
  </div>
</div>

<style>
  .menu {
    --ease-out: cubic-bezier(0.16, 1, 0.3, 1);
    --spring: cubic-bezier(0.34, 1.45, 0.64, 1);
    position: fixed;
    inset: 0;
    z-index: 40;
    display: grid;
    place-items: center;
    color: #f2f3f5;
    font-size: clamp(1rem, 2.6vh, 1.9rem);
    background:
      radial-gradient(
        ellipse 70% 60% at 50% 45%,
        rgb(30 36 52 / 0.55),
        transparent 70%
      ),
      rgb(6 8 12);
    animation: fade-in 220ms ease both;
  }
  .sheet {
    width: min(88vw, 54em);
    padding: 1.4em 2em 1.2em;
    animation: sheet-in 420ms var(--ease-out) both;
  }
  /* Each row rises in after the one before (--i). */
  .rise {
    animation: row-in 460ms var(--ease-out) both;
    animation-delay: calc(60ms + var(--i, 0) * 55ms);
  }
  @keyframes fade-in {
    from {
      opacity: 0;
    }
  }
  @keyframes sheet-in {
    from {
      opacity: 0;
      transform: translateY(3vh) scale(0.97);
    }
  }
  @keyframes row-in {
    from {
      opacity: 0;
      transform: translateY(1.4em);
    }
  }

  .bar {
    display: flex;
    align-items: baseline;
    justify-content: space-between;
    margin-bottom: 0.9em;
  }
  h1 {
    margin: 0;
    font-family: var(--font-display, inherit);
    font-size: 2.2em;
    font-weight: 700;
  }
  .status {
    display: flex;
    align-items: center;
    gap: 1.1em;
    font-weight: 600;
    font-variant-numeric: tabular-nums;
    opacity: 0.85;
  }
  .pads {
    display: inline-flex;
    gap: 0.35em;
  }
  .light {
    width: 0.55em;
    height: 0.55em;
    border-radius: 50%;
    background: rgb(255 255 255 / 0.18);
  }
  .light.lit {
    background: #7cb2e8;
    box-shadow: 0 0 0.6em #7cb2e8;
  }
  h2 {
    margin: 0 0 0.6em;
    font-size: 0.85em;
    font-weight: 700;
    letter-spacing: 0.08em;
    text-transform: uppercase;
    opacity: 0.6;
  }

  .shelf {
    position: relative;
    display: grid;
    gap: 0.8em;
  }
  .game {
    position: relative;
    /* Over the highlight (which shows through its see-through background),
       so the focused label stays on top of it. */
    z-index: 1;
    display: grid;
    grid-template-columns: auto 1fr auto;
    align-items: center;
    column-gap: 1.1em;
    padding: 0.8em 1em;
    border-radius: 0.9em;
    background: rgb(255 255 255 / 0.06);
    transition:
      transform 260ms var(--spring),
      background 200ms ease;
  }
  /* The lifted card's glow: its own layer, so only opacity changes. */
  .game::after {
    content: "";
    position: absolute;
    inset: -1px;
    border-radius: inherit;
    box-shadow:
      0 0 0 2px rgb(255 255 255 / 0.55),
      0 0.6em 2.2em rgb(124 178 232 / 0.35);
    opacity: 0;
    transition: opacity 220ms ease;
    pointer-events: none;
  }
  .game.focus {
    background: rgb(255 255 255 / 0.11);
  }
  .game.focus::after {
    opacity: 1;
  }
  .art {
    width: 3.2em;
    height: 3.8em;
  }
  .art-bg {
    fill: #11141b;
  }
  .name {
    font-size: 1.35em;
    font-weight: 700;
  }
  .saved {
    opacity: 0.65;
    font-size: 0.9em;
  }
  .choices {
    position: relative;
    z-index: 2;
    display: flex;
    gap: 0.6em;
  }
  .choice {
    padding: 0.45em 1.1em;
    border-radius: 999px;
    font-weight: 700;
    background: rgb(255 255 255 / 0.1);
    transition:
      color 180ms ease,
      background 180ms ease;
  }
  .choice.on {
    background: transparent;
    color: #101216;
  }

  /* One highlight for the whole shelf: it glides to the focused choice,
     under the cards. */
  .cursor {
    position: absolute;
    top: 0;
    left: 0;
    z-index: 0;
    pointer-events: none;
    opacity: 0;
    transition:
      transform 300ms var(--spring),
      width 300ms var(--spring),
      height 300ms var(--spring),
      opacity 150ms ease;
  }
  .cursor.shown {
    opacity: 1;
    /* In after the cards have risen into place. */
    animation: fade-in 260ms ease 360ms both;
  }
  .glow {
    position: absolute;
    inset: 0;
    border-radius: 999px;
    background: #f2f3f5;
    box-shadow: 0 0 1.4em rgb(242 243 245 / 0.45);
  }
  .glow.bump-left {
    animation: bump-left 260ms ease-out;
  }
  .glow.bump-right {
    animation: bump-right 260ms ease-out;
  }
  .glow.bump-up {
    animation: bump-up 260ms ease-out;
  }
  .glow.bump-down {
    animation: bump-down 260ms ease-out;
  }
  .glow.press {
    animation: press 240ms ease-out;
  }
  @keyframes bump-left {
    30% {
      transform: translateX(-0.45em);
    }
    60% {
      transform: translateX(0.12em);
    }
  }
  @keyframes bump-right {
    30% {
      transform: translateX(0.45em);
    }
    60% {
      transform: translateX(-0.12em);
    }
  }
  @keyframes bump-up {
    30% {
      transform: translateY(-0.35em);
    }
    60% {
      transform: translateY(0.1em);
    }
  }
  @keyframes bump-down {
    30% {
      transform: translateY(0.35em);
    }
    60% {
      transform: translateY(-0.1em);
    }
  }
  @keyframes press {
    40% {
      transform: scale(0.9);
    }
    75% {
      transform: scale(1.06);
    }
  }

  /* Chosen: the card comes forward, the rest goes. */
  .launching .rise:not(.game) {
    transition: opacity 240ms ease;
    opacity: 0;
  }
  .launching .game:not(.focus) {
    transition: opacity 240ms ease;
    opacity: 0;
  }
  .launching .game.focus,
  .launching .cursor {
    transition:
      transform 380ms cubic-bezier(0.5, 0, 0.75, 0) 120ms,
      opacity 300ms ease-in 160ms;
    opacity: 0;
  }
  .launching .game.focus {
    transform: scale(1.3);
  }

  .note {
    margin: 0.9em 0 0;
    opacity: 0.65;
  }
  .launching .note {
    opacity: 0;
  }
  footer {
    margin-top: 1.6em;
    display: flex;
    gap: 1.6em;
    justify-content: flex-end;
    font-weight: 600;
  }
  footer span {
    display: inline-flex;
    align-items: center;
    gap: 0.45em;
  }

  @media (prefers-reduced-motion: reduce) {
    .menu,
    .sheet,
    .rise,
    .glow {
      animation: none !important;
    }
    .cursor,
    .game {
      transition-duration: 1ms !important;
    }
  }
</style>

<!-- SPDX-License-Identifier: Apache-2.0 -->
<script lang="ts">
  /**
   * What the controller's buttons do (components/PadLayer): OPTIONS opens
   * it from anywhere, △ from the menu; any of ✕ ○ △, OPTIONS or the
   * touchpad closes it. Kept in step with lib/padControls and lib/nesPad.
   */
  import PadGlyph from "./PadGlyph.svelte";

  type Glyph = import("svelte").ComponentProps<typeof PadGlyph>["glyph"];
  interface Row {
    keys: Glyph[];
    what: string;
  }
  const SECTIONS: { title: string; rows: Row[] }[] = [
    {
      title: "Music & photos",
      rows: [
        { keys: ["cross"], what: "Play / pause" },
        { keys: ["l1", "r1"], what: "Previous / next song" },
        { keys: ["updown"], what: "Volume down / up" },
        { keys: ["leftright"], what: "Previous / next photo" },
        { keys: ["touchpad"], what: "Press the touchpad: menu" },
        { keys: ["options"], what: "This help" },
      ],
    },
    {
      title: "In the menu",
      rows: [
        { keys: ["dpad", "stick"], what: "Move" },
        { keys: ["cross"], what: "Choose" },
        { keys: ["circle"], what: "Back" },
        { keys: ["triangle"], what: "Help" },
      ],
    },
    {
      title: "In a game",
      rows: [
        { keys: ["dpad", "stick"], what: "Move" },
        { keys: ["cross", "square"], what: "NES B (rotate left in Tetris)" },
        { keys: ["circle", "triangle"], what: "NES A (rotate right)" },
        { keys: ["options"], what: "Start: pause, or carry on" },
        { keys: ["share"], what: "Select" },
        { keys: ["touchpad"], what: "Menu: resume or exit" },
      ],
    },
    {
      title: "On and off",
      rows: [
        { keys: ["ps"], what: "Wake the controller" },
        {
          keys: [],
          what: "It switches itself off when a game ends, or after 10 minutes untouched",
        },
        { keys: [], what: "Two controllers on: a two-player game" },
      ],
    },
  ];
</script>

<div class="help" role="dialog" aria-modal="true" aria-label="Controller help">
  <div class="sheet">
    <h1>Controller</h1>
    <div class="grid">
      {#each SECTIONS as section, i (section.title)}
        <section style:--i={i + 1}>
          <h2>{section.title}</h2>
          <ul>
            {#each section.rows as row (row.what)}
              <li>
                <span class="keys">
                  {#each row.keys as key (key)}<PadGlyph glyph={key} />{/each}
                </span>
                <span class="what">{row.what}</span>
              </li>
            {/each}
          </ul>
        </section>
      {/each}
    </div>
    <p class="close">
      <PadGlyph glyph="circle" /> Close
    </p>
  </div>
</div>

<style>
  .help {
    position: fixed;
    inset: 0;
    z-index: 40;
    display: grid;
    place-items: center;
    background: rgb(6 8 12);
    color: #f2f3f5;
    font-size: clamp(1rem, 2.4vh, 1.7rem);
  }
  .sheet {
    width: min(92vw, 78em);
    max-height: 94vh;
    overflow: hidden;
    padding: 1.6em 2em 1.2em;
  }
  h1 {
    margin: 0 0 0.8em;
    font-family: var(--font-display, inherit);
    font-size: 2.2em;
    font-weight: 700;
  }
  .grid {
    display: grid;
    grid-template-columns: repeat(2, minmax(0, 1fr));
    gap: 1.4em 3em;
  }
  h1,
  section,
  .close {
    animation: row-in 440ms cubic-bezier(0.16, 1, 0.3, 1) both;
    animation-delay: calc(40ms + var(--i, 0) * 60ms);
  }
  .close {
    --i: 5;
  }
  @keyframes row-in {
    from {
      opacity: 0;
      transform: translateY(1.2em);
    }
  }
  @media (prefers-reduced-motion: reduce) {
    h1,
    section,
    .close {
      animation: none;
    }
  }
  h2 {
    margin: 0 0 0.55em;
    font-size: 0.85em;
    font-weight: 700;
    letter-spacing: 0.08em;
    text-transform: uppercase;
    opacity: 0.6;
  }
  ul {
    margin: 0;
    padding: 0;
    list-style: none;
    display: grid;
    gap: 0.5em;
  }
  li {
    display: grid;
    grid-template-columns: 4.6em 1fr;
    align-items: center;
    gap: 0.8em;
  }
  .keys {
    display: inline-flex;
    gap: 0.3em;
    justify-content: flex-end;
  }
  .what {
    font-weight: 500;
  }
  .close {
    margin: 1.3em 0 0;
    display: flex;
    align-items: center;
    gap: 0.5em;
    justify-content: flex-end;
    font-weight: 600;
    opacity: 0.85;
  }
</style>

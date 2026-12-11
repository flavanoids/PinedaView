<!-- SPDX-License-Identifier: Apache-2.0 -->
<script lang="ts">
  /**
   * A PlayStation 4 controller button, drawn: the four face buttons in their
   * colours, the shoulders, OPTIONS/SHARE, the d-pad (one arrow lit, or
   * all), the left stick, the touchpad and the PS button. Sized by the
   * surrounding font (1.6em tall), for the help page and the menu's hints.
   */
  type Glyph =
    | "cross"
    | "circle"
    | "square"
    | "triangle"
    | "l1"
    | "r1"
    | "l2"
    | "r2"
    | "options"
    | "share"
    | "touchpad"
    | "ps"
    | "stick"
    | "dpad"
    | "up"
    | "down"
    | "left"
    | "right"
    | "updown"
    | "leftright";

  interface Props {
    glyph: Glyph;
    /** Read aloud instead of the picture (it's decorative by default). */
    label?: string;
  }
  let { glyph, label }: Props = $props();

  const FACE = {
    cross: "#7cb2e8",
    circle: "#ff6b6b",
    square: "#e899c6",
    triangle: "#3fd6a8",
  } as const;
  const isFace = $derived(glyph in FACE);
  const isPill = $derived(
    ["l1", "r1", "l2", "r2", "options", "share"].includes(glyph),
  );
  const isPad = $derived(
    ["dpad", "up", "down", "left", "right", "updown", "leftright"].includes(
      glyph,
    ),
  );
  const lit = (arm: "up" | "down" | "left" | "right"): boolean =>
    glyph === "dpad" ||
    glyph === arm ||
    (glyph === "updown" && (arm === "up" || arm === "down")) ||
    (glyph === "leftright" && (arm === "left" || arm === "right"));
  const pillText = $derived(glyph.toUpperCase());
</script>

<span
  class="glyph"
  class:pill={isPill}
  class:wide={glyph === "touchpad"}
  role={label ? "img" : undefined}
  aria-label={label}
  aria-hidden={label ? undefined : "true"}
>
  {#if isFace}
    <svg viewBox="0 0 40 40">
      <circle cx="20" cy="20" r="18" class="disc" />
      {#if glyph === "cross"}
        <path
          d="M13 13 27 27M27 13 13 27"
          stroke={FACE.cross}
          stroke-width="3.6"
          stroke-linecap="round"
        />
      {:else if glyph === "circle"}
        <circle
          cx="20"
          cy="20"
          r="8"
          fill="none"
          stroke={FACE.circle}
          stroke-width="3.4"
        />
      {:else if glyph === "square"}
        <rect
          x="12.5"
          y="12.5"
          width="15"
          height="15"
          rx="1"
          fill="none"
          stroke={FACE.square}
          stroke-width="3.2"
        />
      {:else}
        <path
          d="M20 11.5 28.5 26.5H11.5Z"
          fill="none"
          stroke={FACE.triangle}
          stroke-width="3.2"
          stroke-linejoin="round"
        />
      {/if}
    </svg>
  {:else if isPad}
    <svg viewBox="0 0 40 40">
      {#each [["up", "M15 3h10v11l-5 5-5-5z"], ["down", "M15 37h10V26l-5-5-5 5z"], ["left", "M3 15v10h11l5-5-5-5z"], ["right", "M37 15v10H26l-5-5 5-5z"]] as const as [arm, d] (arm)}
        <path {d} class="arm" class:on={lit(arm)} />
      {/each}
    </svg>
  {:else if glyph === "stick"}
    <svg viewBox="0 0 40 40">
      <circle cx="20" cy="20" r="18" class="disc" />
      <circle cx="20" cy="20" r="11" class="cap" />
      <text x="20" y="24.5" text-anchor="middle" class="stick-l">L</text>
    </svg>
  {:else if glyph === "ps"}
    <svg viewBox="0 0 40 40">
      <circle cx="20" cy="20" r="18" class="disc" />
      <text x="20" y="25" text-anchor="middle" class="ps">PS</text>
    </svg>
  {:else if glyph === "touchpad"}
    <svg viewBox="0 0 72 40">
      <rect x="2" y="4" width="68" height="32" rx="7" class="disc" />
      <circle cx="36" cy="22" r="5" class="tap" />
    </svg>
  {:else}
    <span class="pill-text">{pillText}</span>
  {/if}
</span>

<style>
  .glyph {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    height: 1.6em;
    width: 1.6em;
    flex: none;
    vertical-align: middle;
  }
  .glyph.wide {
    width: 2.9em;
  }
  svg {
    width: 100%;
    height: 100%;
    overflow: visible;
  }
  .disc {
    fill: #23262d;
    stroke: rgb(255 255 255 / 0.28);
    stroke-width: 1.2;
  }
  .cap {
    fill: #343842;
  }
  .tap {
    fill: #f2f3f5;
    opacity: 0.85;
  }
  .arm {
    fill: #4a505c;
    stroke: rgb(255 255 255 / 0.4);
    stroke-width: 1.2;
  }
  .arm.on {
    fill: #f2f3f5;
  }
  .stick-l,
  .ps {
    fill: #f2f3f5;
    font:
      700 13px system-ui,
      sans-serif;
  }
  .ps {
    font-size: 12px;
    font-style: italic;
  }
  .pill {
    width: auto;
    min-width: 1.6em;
    padding: 0 0.45em;
    border-radius: 0.45em;
    background: #23262d;
    box-shadow: inset 0 0 0 1.5px rgb(255 255 255 / 0.28);
  }
  .pill-text {
    color: #f2f3f5;
    font-size: 0.62em;
    font-weight: 800;
    letter-spacing: 0.06em;
  }
</style>

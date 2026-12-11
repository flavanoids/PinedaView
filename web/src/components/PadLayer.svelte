<!-- SPDX-License-Identifier: Apache-2.0 -->
<script lang="ts">
  /**
   * The kiosk's game controller when no game is up (lib/padControls): a
   * remote for the music Music Assistant plays (POST /api/media/…), the
   * Photo Clock's next/previous photo, a menu (the touchpad) and a help
   * page (OPTIONS). A small pill confirms each press.
   *
   * App loads this only once Chromium has seen a controller, and turns it
   * off (`active`) while a game, the settings sheet or the setup wizard is
   * up. It polls once a frame while a pad is connected and not at all
   * otherwise.
   *
   * While the menu or help covers the screen, App stops drawing what's
   * under it (`oncover`): the Photo Clock's glass underneath held the Pi to
   * ~45 fps with dozens of dropped frames as the menu moved. A game is
   * readied ahead (ready()), so choosing one starts it at once.
   */
  import { onDestroy, onMount, untrack } from "svelte";
  import { cubicOut } from "svelte/easing";
  import { fade, type TransitionConfig } from "svelte/transition";

  import {
    actionFor,
    heldOnAny,
    presses,
    type MediaAction,
    type PadAction,
    type PadButton,
    type PadContext,
  } from "../lib/padControls";
  import PadGlyph from "./PadGlyph.svelte";
  import PadHelp from "./PadHelp.svelte";
  import PadMenu, { type MenuGame } from "./PadMenu.svelte";
  import { warmBootChime } from "../lib/bootChime";
  import { play as sound, warmUiSounds } from "../lib/uiSounds";

  type Glyph = import("svelte").ComponentProps<typeof PadGlyph>["glyph"];

  interface Props {
    active: boolean;
    /** Touchpad presses so far (App: on the kiosk it's a mouse). */
    touchpad?: number;
    /** The menu or help is up and opaque (true), or going (false). */
    oncover?: (covered: boolean) => void;
  }
  let { active, touchpad = 0, oncover }: Props = $props();

  /** The menu's and help's fade up (220 ms) is done: what's under it can go. */
  const COVER_AFTER_MS = 260;

  const base = import.meta.env.VITE_API_URL ?? "";

  let context = $state<PadContext>("idle");
  /** Where help goes back to. */
  let helpFrom: PadContext = "idle";
  let games = $state<MenuGame[] | null>(null);
  /** Connected controllers (the menu's lights). */
  let padCount = $state(0);
  let menu = $state<PadMenu>();
  let pill = $state<{ glyph: Glyph; text: string; n: number } | null>(null);
  let pillTimer: ReturnType<typeof setTimeout> | undefined;

  let frame = 0;
  let held = new Set<PadButton>();
  const since = new Map<PadButton, number>();
  let busy = false;

  function show(glyph: Glyph, text: string): void {
    clearTimeout(pillTimer);
    pill = { glyph, text, n: (pill?.n ?? 0) + 1 };
    pillTimer = setTimeout(() => (pill = null), 1800);
  }

  const MEDIA_GLYPH: Record<MediaAction, Glyph> = {
    play_pause: "cross",
    next: "r1",
    previous: "l1",
    volume_up: "up",
    volume_down: "down",
  };
  const REFUSED: Record<string, string> = {
    elsewhere: "Playing from a phone: use the phone",
    nothing: "Nothing to play",
    away: "Music isn’t answering",
    media_off: "No music controls on this display",
  };

  async function media(action: MediaAction): Promise<void> {
    // One at a time: a held volume button doesn't stack requests up.
    if (busy) return;
    busy = true;
    const glyph = MEDIA_GLYPH[action];
    try {
      const r = await fetch(`${base}/api/media/${action}`, { method: "POST" });
      const body = (await r.json().catch(() => ({}))) as {
        state?: string;
        volume?: number | null;
        detail?: unknown;
      };
      if (!r.ok) {
        const why = typeof body.detail === "string" ? body.detail : "";
        show(glyph, REFUSED[why] ?? "Music isn’t answering");
        return;
      }
      if (action === "play_pause")
        show(glyph, body.state === "paused" ? "Paused" : "Playing");
      else if (action === "next") show(glyph, "Next song");
      else if (action === "previous") show(glyph, "Previous song");
      else show(glyph, `Volume ${body.volume ?? "…"}`);
    } catch {
      show(glyph, "Music isn’t answering");
    } finally {
      busy = false;
    }
  }

  function photo(dir: 1 | -1): void {
    // The Photo Clock takes it (preventDefault) when it's on screen.
    const handled = !window.dispatchEvent(
      new CustomEvent("pineda:photo-step", { detail: dir, cancelable: true }),
    );
    if (!handled) show(dir > 0 ? "right" : "left", "Photos step on the clock");
  }

  async function loadGames(): Promise<void> {
    try {
      const r = await fetch(`${base}/api/games`, { cache: "no-store" });
      games = r.ok ? ((await r.json()) as MenuGame[]) : (games ?? []);
    } catch {
      games ??= [];
    }
  }

  function openMenu(): void {
    sound("open");
    context = "menu";
    // The list readied ahead shows at once; this brings its saves up to date.
    void loadGames();
  }

  /*
   * What a game needs, loaded ahead in a quiet moment once a controller is
   * here and no game is up (not as the menu opens: that stuttered its rise):
   * the menu's sounds (their first audio context stalls the Pi ~1 s), the
   * games list, the game screen's code, the emulator and the boot chime's
   * samples. All cached after, so choosing a game starts it at once.
   */
  const READY_AFTER_MS = 3000;
  let readied = false;
  let readyTimer: ReturnType<typeof setTimeout> | undefined;
  function whenIdle(fn: () => void): void {
    if ("requestIdleCallback" in window)
      requestIdleCallback(fn, { timeout: 5000 });
    else setTimeout(fn, 0);
  }
  async function ready(): Promise<void> {
    if (readied || !active) return;
    readied = true;
    whenIdle(warmUiSounds);
    await loadGames();
    if (!games?.length) return;
    whenIdle(() => {
      void import("./GameTakeover.svelte").catch(() => {});
      void import(
        /* @vite-ignore */ `${base}/api/games/core/nostalgist.js`
      ).catch(() => {});
      void fetch(`${base}/api/games/core/fceumm_libretro.wasm`)
        .then((r) => r.arrayBuffer())
        .catch(() => {});
    });
    whenIdle(() => warmBootChime());
  }
  $effect(() => {
    if (!active || readied) return;
    readyTimer = setTimeout(() => whenIdle(() => void ready()), READY_AFTER_MS);
    return () => clearTimeout(readyTimer);
  });

  async function play(game: MenuGame, fresh: boolean): Promise<void> {
    context = "idle";
    try {
      // Like Antigua's "let's play": the music stops for the game (not
      // waited for: nothing below depends on it).
      void fetch(`${base}/api/media/pause`, { method: "POST" }).catch(() => {});
      // The save goes before the game loads, so a new game can't pick it up.
      if (fresh)
        await fetch(`${base}/api/games/${game.slug}/state`, {
          method: "DELETE",
        });
      const r = await fetch(`${base}/api/takeover`, {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          card: { kind: "game", game: game.slug, title: game.name },
          seconds: 3600,
        }),
      });
      if (!r.ok) show("cross", `Couldn’t start ${game.name}`);
    } catch {
      show("cross", `Couldn’t start ${game.name}`);
    }
  }

  // Menu ↔ help slide like console pages; closing just fades.
  function pageIn(_node: Element): TransitionConfig {
    return helpFrom === "menu"
      ? {
          duration: 340,
          easing: cubicOut,
          css: (t) => `opacity:${t};transform:translateX(${(1 - t) * 8}vw)`,
        }
      : { duration: 220, css: (t) => `opacity:${t}` };
  }
  function pageOut(
    _node: Element,
    { to }: { to: "help" | "back" },
  ): TransitionConfig {
    const sliding = to === "help" ? context === "help" : context === "menu";
    return sliding
      ? {
          duration: 300,
          easing: cubicOut,
          css: (t) =>
            `opacity:${t};transform:translateX(${(t - 1) * (to === "help" ? 6 : -6)}vw)`,
        }
      : { duration: 180, css: (t) => `opacity:${t}` };
  }

  function act(a: PadAction): void {
    switch (a.kind) {
      case "media":
        void media(a.action);
        break;
      case "photo":
        photo(a.dir);
        break;
      case "menu":
        openMenu();
        break;
      case "help":
        sound(context === "idle" ? "open" : "select");
        helpFrom = context === "help" ? helpFrom : context;
        context = "help";
        break;
      case "move":
        if (menu) sound(menu.move(a.dir) === "moved" ? "move" : "edge");
        break;
      case "select":
        if (menu?.select()) sound("select");
        break;
      case "back":
        sound("back");
        context = context === "help" ? helpFrom : "idle";
        helpFrom = "idle";
        break;
    }
  }

  function poll(t: number): void {
    frame = requestAnimationFrame(poll);
    const pads = navigator.getGamepads?.() ?? [];
    if (!pads.some(Boolean)) {
      // None yet (the touchpad opened the menu before any button was
      // pressed), or switched off (gamepaddisconnected closes the menu):
      // stop until a button brings it back.
      stop();
      return;
    }
    const on = pads.filter(Boolean).length;
    if (on !== padCount) padCount = on;
    const now = heldOnAny(pads);
    const ctx = context;
    for (const b of presses(held, now, since, t, ctx)) {
      const a = actionFor(b, ctx);
      if (a) act(a);
    }
    held = now;
  }

  function start(): void {
    if (frame || !active) return;
    // Whatever's held as it starts (Start from a game that just ended)
    // isn't a press.
    held = heldOnAny(navigator.getGamepads?.() ?? []);
    since.clear();
    frame = requestAnimationFrame(poll);
  }

  function stop(): void {
    cancelAnimationFrame(frame);
    frame = 0;
  }

  let coverTimer: ReturnType<typeof setTimeout> | undefined;
  $effect(() => {
    const up = active && context !== "idle";
    clearTimeout(coverTimer);
    // Uncovered at once, so the screen is back as the menu fades away.
    if (up) coverTimer = setTimeout(() => oncover?.(true), COVER_AFTER_MS);
    else oncover?.(false);
  });

  $effect(() => {
    if (active) start();
    else {
      stop();
      context = "idle";
    }
  });

  // The touchpad's presses on the kiosk, counted by App (where it's a
  // mouse, not button 17): each new one is a touchpad press here.
  let handledTouchpad = 0;
  $effect(() => {
    if (touchpad <= handledTouchpad) return;
    handledTouchpad = touchpad;
    if (!active) return;
    const a = actionFor(
      "touchpad",
      untrack(() => context),
    );
    if (a) untrack(() => act(a));
  });

  function padGone(): void {
    if (!navigator.getGamepads?.().some(Boolean)) context = "idle";
  }

  onMount(() => {
    window.addEventListener("gamepadconnected", start);
    window.addEventListener("gamepaddisconnected", padGone);
    start();
  });
  onDestroy(() => {
    window.removeEventListener("gamepadconnected", start);
    window.removeEventListener("gamepaddisconnected", padGone);
    stop();
    clearTimeout(pillTimer);
    clearTimeout(coverTimer);
    oncover?.(false);
  });
</script>

{#if active && context === "menu"}
  <div class="page pad-page" out:pageOut={{ to: "help" }}>
    <PadMenu
      bind:this={menu}
      {games}
      pads={padCount}
      onPlay={(g, f) => void play(g, f)}
    />
  </div>
{:else if active && context === "help"}
  <div class="page pad-page" in:pageIn out:pageOut={{ to: "back" }}>
    <PadHelp />
  </div>
{/if}

{#if pill && active}
  {#key pill.n}
    <div class="pill pad-pill" role="status" out:fade={{ duration: 160 }}>
      <PadGlyph glyph={pill.glyph} />
      <span>{pill.text}</span>
    </div>
  {/key}
{/if}

<style>
  .pill {
    position: fixed;
    left: 50%;
    bottom: 5vh;
    z-index: 45;
    transform: translateX(-50%);
    display: inline-flex;
    align-items: center;
    gap: 0.6em;
    padding: 0.5em 1.2em 0.5em 0.7em;
    border-radius: 999px;
    background: rgb(10 12 16 / 0.82);
    color: #f2f3f5;
    font-size: clamp(1.1rem, 3vh, 2.1rem);
    font-weight: 600;
    pointer-events: none;
    box-shadow: 0 0.3em 1.2em rgb(0 0 0 / 0.35);
    animation: pill-in 300ms cubic-bezier(0.34, 1.45, 0.64, 1) both;
  }
  @keyframes pill-in {
    from {
      opacity: 0;
      transform: translate(-50%, 1.2em) scale(0.92);
    }
  }
  .page {
    position: fixed;
    inset: 0;
    z-index: 40;
  }
  @media (prefers-reduced-motion: reduce) {
    .pill {
      animation: none;
    }
  }
</style>

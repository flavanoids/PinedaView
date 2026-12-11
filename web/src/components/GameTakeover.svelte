<!-- SPDX-License-Identifier: Apache-2.0 -->
<script lang="ts">
  /**
   * A NES game full screen (pinedaview.games), played with the kiosk's
   * Bluetooth controllers: one each for players 1 and 2 (lib/nesPad). The
   * picture is the full height of the screen with square pixels, so nothing is
   * stretched sideways, and the emulator only draws that box. FCEUmm runs here as WebAssembly through
   * Nostalgist.js; both come from this server (/api/games/core/), fetched at
   * install time, so neither is in the bundle.
   *
   * The save state lives on the server: loaded when the card goes up, saved
   * on a pause, every minute of play and when the card comes down for any
   * reason (exit, a camera at the door, the menu). Antigua's "pause" sets
   * `paused`; taking it off — or Start on the controller — counts 3-2-1 on
   * screen before play goes on. Five minutes without a button press: saved,
   * and the card comes down.
   *
   * The touchpad pauses it under a console-style menu: Resume (the 3-2-1
   * count-in) or Exit game (saved, and home). On the kiosk the touchpad is a
   * mouse (App counts its presses: `touchpad`); elsewhere it's button 17.
   */
  import { onDestroy, onMount, untrack } from "svelte";
  import { fade } from "svelte/transition";
  import { createClient, type components } from "@pineda-web/protocol";

  import { SLOW_GAME_FPS, shouldReport } from "../lib/diagnostics";
  import { changes, pressedByPlayer, type NesButton } from "../lib/nesPad";
  import { heldOnAny, presses, type PadButton } from "../lib/padControls";
  import { play as sound } from "../lib/uiSounds";
  import BootIntro from "./BootIntro.svelte";
  import PadGlyph from "./PadGlyph.svelte";

  type Takeover = components["schemas"]["Takeover"];
  type Game = components["schemas"]["GameTakeover"];

  interface Props {
    takeover: Takeover;
    /** Touchpad presses so far (App: on the kiosk it's a mouse). */
    touchpad?: number;
  }
  let { takeover, touchpad = 0 }: Props = $props();

  /** What the screen needs of a Nostalgist instance. */
  interface Emulator {
    pause(): void;
    resume(): void;
    pressDown(press: { button: NesButton; player: number }): void;
    pressUp(press: { button: NesButton; player: number }): void;
    saveState(): Promise<{ state: Blob }>;
    loadState(state: Blob): Promise<void>;
    exit(options?: { removeCanvas?: boolean }): void;
  }
  interface NostalgistModule {
    Nostalgist: { launch(options: unknown): Promise<Emulator> };
  }

  const IDLE_MS = 5 * 60_000;
  const SAVE_EVERY_MS = 60_000;
  const KEEP_UP_S = 3600;
  /**
   * Games play at 60% of the speaker, not 100% (asked 2026-11-27): the
   * emulator's own gain, so nothing else on the Pi changes. 60% the way
   * PulseAudio counts it (cubic, as pactl shows): 20·log10(0.6³) dB.
   */
  const GAME_VOLUME = 0.6;
  const GAME_DB = 20 * Math.log10(GAME_VOLUME ** 3);
  /** Ask for more time this long before the card would run out. */
  const KEEP_UP_MARGIN_MS = 15 * 60_000;

  const base = import.meta.env.VITE_API_URL ?? "";
  const client = createClient(base);
  const card = $derived(takeover.card as Game);
  // The card's slug never changes while it's up ({#key shown_at} in App).
  const slug = untrack(() => (takeover.card as Game).game);

  let canvas: HTMLCanvasElement;
  let phase = $state<
    "loading" | "playing" | "paused" | "countdown" | "menu" | "error"
  >("loading");
  /** The in-game menu: 0 Resume, 1 Exit game. */
  const MENU = ["Resume", "Exit game"] as const;
  let menuAt = $state(0);
  let bumps = $state(0);
  let leaving = $state(false);
  let menuHeld = new Set<PadButton>();
  const menuSince = new Map<PadButton, number>();
  let count = $state(3);
  let problem = $state("");
  let padConnected = $state(true);
  /** The console-style boot (BootIntro) plays while the game loads. */
  let booting = $state(true);
  let booted: () => void = () => {};
  const bootDone = new Promise<void>((done) => (booted = done));
  function endBoot(): void {
    booting = false;
    booted();
  }

  let emu: Emulator | null = null;
  /** What each player is holding: [player 1, player 2]. */
  let held: [Set<NesButton>, Set<NesButton>] = [new Set(), new Set()];
  let lastInput = Date.now();
  let lastSave = Date.now();
  let playedSinceSave = false;
  let frame = 0;
  let ticker: ReturnType<typeof setInterval> | undefined;
  let countdownTimer: ReturnType<typeof setInterval> | undefined;
  let closing = false;
  let touchpadHeld = false;
  /** Frame gaps (ms) while playing, reported per 30 s (lib/diagnostics). */
  let gaps: number[] = [];
  let lastFrameAt = 0;
  let paceFrom = 0;
  const PACE_MS = 30_000;
  let gone = false;

  async function save(): Promise<void> {
    if (!emu || phase === "loading" || phase === "error") return;
    try {
      const { state } = await emu.saveState();
      const r = await fetch(`${base}/api/games/${slug}/state`, {
        method: "PUT",
        headers: { "Content-Type": "application/octet-stream" },
        body: state,
      });
      if (r.ok) {
        lastSave = Date.now();
        playedSinceSave = false;
      }
    } catch {
      // Best-effort: the next save tries again.
    }
  }

  function releaseAll(): void {
    held.forEach((buttons, i) => {
      for (const button of buttons) emu?.pressUp({ button, player: i + 1 });
    });
    held = [new Set(), new Set()];
  }

  function pauseNow(): void {
    stopCountdown();
    releaseAll();
    emu?.pause();
    phase = "paused";
    void save();
  }

  function stopCountdown(): void {
    if (countdownTimer) clearInterval(countdownTimer);
    countdownTimer = undefined;
  }

  /** 3-2-1 on screen, then play goes on. */
  function countIn(): void {
    stopCountdown();
    releaseAll();
    emu?.pause();
    phase = "countdown";
    count = 3;
    countdownTimer = setInterval(() => {
      count -= 1;
      if (count > 0) return;
      stopCountdown();
      lastInput = Date.now();
      emu?.resume();
      phase = "playing";
    }, 1000);
  }

  // Antigua's pause and resume.
  $effect(() => {
    const paused = card.paused;
    if (paused && (phase === "playing" || phase === "countdown")) pauseNow();
    else if (!paused && phase === "paused") countIn();
  });

  /** How smoothly it's running: the emulator steps once per animation frame. */
  function pace(t: number): void {
    if (phase !== "playing") {
      lastFrameAt = 0;
      return;
    }
    if (lastFrameAt) gaps.push(t - lastFrameAt);
    else if (!paceFrom) paceFrom = t;
    lastFrameAt = t;
    if (t - paceFrom < PACE_MS) return;
    const ms = gaps.reduce((a, b) => a + b, 0);
    const sorted = [...gaps].sort((a, b) => a - b);
    const at = (q: number) => sorted[Math.floor(q * (sorted.length - 1))] ?? 0;
    const fps = ms > 0 ? (gaps.length * 1000) / ms : 0;
    const round = (n: number) => Math.round(n * 10) / 10;
    if (gaps.length && shouldReport("game", fps < SLOW_GAME_FPS)) {
      const box = canvas.getBoundingClientRect();
      void client
        .reportMotion({
          what: "game",
          anomaly: fps < SLOW_GAME_FPS,
          frames: gaps.length,
          ms: Math.round(ms),
          fps: round(fps),
          p50: round(at(0.5)),
          p95: round(at(0.95)),
          worst: round(at(1)),
          detail:
            `${slug} canvas=${canvas.width}x${canvas.height} ` +
            `css=${Math.round(box.width)}x${Math.round(box.height)} ` +
            `slow=${gaps.filter((g) => g > 25).length}`,
        })
        .catch(() => {});
    }
    gaps = [];
    paceFrom = t;
  }

  function openMenu(): void {
    if (phase !== "playing" && phase !== "paused" && phase !== "countdown")
      return;
    stopCountdown();
    releaseAll();
    emu?.pause();
    phase = "menu";
    menuAt = 0;
    leaving = false;
    lastInput = Date.now();
    menuHeld = heldOnAny(navigator.getGamepads?.() ?? []);
    menuSince.clear();
    sound("open");
    void save();
  }

  function resumeFromMenu(): void {
    sound("back");
    phase = "paused";
    // Antigua's pause too, if it was on: the server hears, and the count-in
    // follows from `paused` going off.
    if (card.paused)
      void client.updateTakeover({ paused: false }).catch(() => countIn());
    else countIn();
  }

  function chooseInMenu(): void {
    if (leaving) return;
    sound("select");
    if (menuAt === 0) {
      resumeFromMenu();
      return;
    }
    leaving = true;
    void close();
  }

  function menuButtons(pads: readonly (Gamepad | null)[], t: number): void {
    const now = heldOnAny(pads);
    for (const b of presses(menuHeld, now, menuSince, t, "menu")) {
      lastInput = Date.now();
      if (b === "up" || b === "down") {
        const to = menuAt + (b === "down" ? 1 : -1);
        if (to < 0 || to >= MENU.length) {
          bumps++;
          sound("edge");
        } else {
          menuAt = to;
          sound("move");
        }
      } else if (b === "cross") chooseInMenu();
      else if (b === "circle" || b === "touchpad") resumeFromMenu();
    }
    menuHeld = now;
  }

  // The touchpad on the kiosk (a mouse there, counted by App).
  let handledTouchpad = untrack(() => touchpad);
  $effect(() => {
    if (touchpad <= handledTouchpad) return;
    handledTouchpad = touchpad;
    untrack(() => {
      if (phase === "menu") resumeFromMenu();
      else openMenu();
    });
  });

  function poll(t: number): void {
    frame = requestAnimationFrame(poll);
    if (!emu) return;
    pace(t);
    const pads = navigator.getGamepads?.() ?? [];
    padConnected = pads.some(Boolean);
    if (phase === "menu") {
      menuButtons(pads, t);
      held = pressedByPlayer(pads);
      return;
    }
    // Button 17 (the touchpad where Chromium maps it) opens the menu.
    const pad17 = pads.some((p) => p?.buttons[17]?.pressed);
    if (pad17 && !touchpadHeld) openMenu();
    touchpadHeld = pad17;
    const now = pressedByPlayer(pads);
    const moved = [changes(held[0], now[0]), changes(held[1], now[1])];
    if (moved.some((m) => m.down.length || m.up.length)) lastInput = Date.now();
    if (phase === "paused") {
      // Start goes on (with the count-in); the server hears so Antigua knows.
      if (moved.some((m) => m.down.includes("start"))) {
        void client.updateTakeover({ paused: false }).catch(() => countIn());
      }
      held = now;
      return;
    }
    if (phase !== "playing") {
      held = now;
      return;
    }
    moved.forEach(({ down, up }, i) => {
      const player = i + 1;
      for (const button of up) emu?.pressUp({ button, player });
      for (const button of down) emu?.pressDown({ button, player });
      if (down.length) playedSinceSave = true;
    });
    held = now;
  }

  async function close(): Promise<void> {
    if (closing) return;
    closing = true;
    await save();
    await client.clearTakeover().catch(() => {});
  }

  function tick(): void {
    const now = Date.now();
    if (phase === "error") return;
    if (now - lastInput >= IDLE_MS) {
      void close();
      return;
    }
    if (
      phase === "playing" &&
      playedSinceSave &&
      now - lastSave >= SAVE_EVERY_MS
    )
      void save();
    // Someone's still playing: keep the card up past its hour.
    const left = Date.parse(takeover.expires_at) - now;
    if (left < KEEP_UP_MARGIN_MS && now - lastInput < KEEP_UP_MARGIN_MS) {
      void client.updateTakeover({ seconds: KEEP_UP_S }).catch(() => {});
    }
  }

  function frames(n: number): Promise<void> {
    return new Promise((done) => {
      const step = () => (--n <= 0 ? done() : requestAnimationFrame(step));
      requestAnimationFrame(step);
    });
  }

  async function fetchBlob(path: string): Promise<Blob | null> {
    const r = await fetch(`${base}${path}`, { cache: "no-store" });
    if (r.status === 404) return null;
    if (!r.ok) throw new Error(`${path}: ${r.status}`);
    return r.blob();
  }

  onMount(() => {
    void (async () => {
      try {
        const core = `${base}/api/games/core`;
        const [mod, rom, state] = await Promise.all([
          import(
            /* @vite-ignore */ `${core}/nostalgist.js`
          ) as Promise<NostalgistModule>,
          fetchBlob(`/api/games/${slug}/rom`),
          fetchBlob(`/api/games/${slug}/state`),
        ]);
        if (!rom) throw new Error("the game's ROM is missing");
        if (gone) return;
        const launched = await mod.Nostalgist.launch({
          element: canvas,
          core: {
            name: "fceumm",
            js: `${core}/fceumm_libretro.js`,
            wasm: `${core}/fceumm_libretro.wasm`,
          },
          rom: { fileName: `${slug}.nes`, fileContent: rom },
          retroarchConfig: {
            // This screen reads the controller itself (lib/nesPad).
            input_joypad_driver: "null",
            audio_volume: GAME_DB.toFixed(2),
            video_smooth: false,
            // The canvas is already the picture's shape (.stage): fill it.
            video_scale_integer: false,
            // Player 1 keeps RetroArch's keys; player 2 needs some. Unused
            // by anything else here: the hotkeys are all off.
            input_player2_up: "t",
            input_player2_down: "g",
            input_player2_left: "f",
            input_player2_right: "h",
            input_player2_a: "w",
            input_player2_b: "q",
            input_player2_select: "o",
            input_player2_start: "p",
            // No "State loaded" or FPS text over the game.
            video_font_enable: false,
            menu_enable_widgets: false,
            savestate_thumbnail_enable: false,
          },
          // 240×224 with square pixels: the 8-pixel border a TV hid (the
          // edge columns carry stray tiles), and .stage is drawn to this shape.
          retroarchCoreConfig: {
            fceumm_aspect: "PP",
            fceumm_overscan_h_left: "8",
            fceumm_overscan_h_right: "8",
            fceumm_overscan_v_top: "8",
            fceumm_overscan_v_bottom: "8",
          },
        });
        if (gone) {
          launched.exit({ removeCanvas: false });
          return;
        }
        emu = launched;
        if (state) await emu.loadState(state);
        // Let it draw a few frames first: paused before its first frame,
        // RetroArch leaves a blank grey box behind the overlay.
        await frames(4);
        if (gone) return;
        if (booting) {
          // Held on its first frames until the boot screen is done.
          emu.pause();
          await bootDone;
          if (gone) return;
          emu.resume();
        }
        if (state) {
          // Picking up mid-game: a count-in, so nobody's caught out.
          phase = "paused";
          if (card.paused) pauseNow();
          else countIn();
        } else if (card.paused) {
          phase = "playing";
          pauseNow();
        } else {
          phase = "playing";
        }
        lastInput = Date.now();
      } catch (e) {
        problem = e instanceof Error ? e.message : String(e);
        phase = "error";
        endBoot();
        // Leave the message up a moment, then the screen goes back.
        setTimeout(() => void client.clearTakeover().catch(() => {}), 15_000);
      }
    })();
    frame = requestAnimationFrame(poll);
    ticker = setInterval(tick, 5_000);
  });

  onDestroy(() => {
    gone = true;
    cancelAnimationFrame(frame);
    if (ticker) clearInterval(ticker);
    stopCountdown();
    releaseAll();
    // Put away: save where it was (an exit, a camera, the menu), then stop.
    const was = emu;
    if (was) {
      void save().finally(() => was.exit({ removeCanvas: false }));
    }
  });
</script>

<div
  class="game"
  role="application"
  aria-label={card.title}
  in:fade={{ duration: 250 }}
  out:fade={{ duration: 200 }}
>
  <div class="stage" class:veiled={booting}>
    <canvas bind:this={canvas} class="screen" class:dim={phase !== "playing"}
    ></canvas>
  </div>

  {#if booting}
    <!-- The chime at the game's own volume (GAME_VOLUME), so the two match. -->
    <BootIntro ondone={endBoot} level={GAME_VOLUME ** 3} />
  {:else if phase === "loading"}
    <div class="overlay" transition:fade={{ duration: 200 }}>
      <span class="title">{card.title}</span>
      <span class="hint">Loading…</span>
    </div>
  {:else if phase === "countdown"}
    <div class="overlay" transition:fade={{ duration: 150 }}>
      {#key count}
        <span class="count" in:fade={{ duration: 120 }}>{count}</span>
      {/key}
      <span class="hint">Get ready</span>
    </div>
  {:else if phase === "paused"}
    <div class="overlay" transition:fade={{ duration: 200 }}>
      <span class="title">Paused</span>
      <span class="hint">Say “resume the game” or press Start</span>
    </div>
  {:else if phase === "menu"}
    <div class="overlay menu-scrim" transition:fade={{ duration: 160 }}>
      <div class="gmenu" role="dialog" aria-modal="true" aria-label="Game menu">
        <span class="gtitle">{card.title}</span>
        <div class="gchoices" style:--at={menuAt}>
          {#key bumps}
            <span class="gcursor" class:bump={bumps > 0}></span>
          {/key}
          {#each MENU as label, i (label)}
            <span class="gchoice" class:on={i === menuAt}>
              {label}
              {#if i === 1}<small>Saves first</small>{/if}
            </span>
          {/each}
        </div>
        <div class="ghints">
          <span><PadGlyph glyph="cross" /> Choose</span>
          <span><PadGlyph glyph="circle" /> Resume</span>
        </div>
      </div>
    </div>
  {:else if phase === "error"}
    <div class="overlay" transition:fade={{ duration: 200 }}>
      <span class="title">Couldn’t start {card.title}</span>
      <span class="hint">{problem}</span>
    </div>
  {/if}

  {#if !padConnected && phase !== "loading" && phase !== "error"}
    <span class="pad" transition:fade={{ duration: 300 }}
      >Turn on the controller to play</span
    >
  {/if}
</div>

<style>
  .game {
    position: fixed;
    inset: 0;
    z-index: 20;
    background: #000;
    overflow: hidden;
  }
  /* The NES picture (240×224, square pixels) as tall as the screen allows,
     centred; the emulator sizes its canvas to this box, so it never draws
     the black either side. */
  .stage {
    position: absolute;
    top: 0;
    bottom: 0;
    left: 50%;
    transform: translateX(-50%);
    height: 100%;
    max-width: 100%;
    aspect-ratio: 240 / 224;
    /* Up from black once the boot intro has gone down to it. */
    transition: opacity 700ms cubic-bezier(0.33, 0, 0.2, 1);
  }
  .stage.veiled {
    opacity: 0;
    transition: none;
  }
  .screen {
    display: block;
    width: 100% !important;
    height: 100% !important;
    image-rendering: pixelated;
    transition: opacity 250ms ease;
  }
  /* The emulator focuses its canvas; the theme's focus ring isn't the game. */
  .screen:focus,
  .screen:focus-visible {
    outline: none;
  }
  .screen.dim {
    opacity: 0.3;
  }
  .overlay {
    position: absolute;
    inset: 0;
    display: flex;
    flex-direction: column;
    align-items: center;
    justify-content: center;
    gap: 1.5rem;
    color: #fff;
    text-align: center;
    pointer-events: none;
    /* Legible over any screen of the game, which is only dimmed. */
    background: radial-gradient(
      ellipse 55% 45% at center,
      rgb(0 0 0 / 0.7),
      rgb(0 0 0 / 0.15)
    );
  }
  .title {
    font-family: var(--font-display, inherit);
    font-size: clamp(2.5rem, 9vh, 7rem);
    font-weight: 700;
    letter-spacing: 0.02em;
    text-shadow: 0 0.15em 0.6em rgb(0 0 0 / 0.6);
  }
  .count {
    font-family: var(--font-display, inherit);
    font-size: clamp(8rem, 42vh, 30rem);
    font-weight: 800;
    line-height: 1;
    font-variant-numeric: tabular-nums;
    text-shadow: 0 0.1em 0.5em rgb(0 0 0 / 0.6);
  }
  .hint {
    font-size: clamp(1.4rem, 4.4vh, 3rem);
    font-weight: 600;
    opacity: 0.9;
  }
  /* The in-game menu: console-style, like the controller menu (PadMenu). */
  .menu-scrim {
    gap: 0;
  }
  .gmenu {
    --spring: cubic-bezier(0.34, 1.45, 0.64, 1);
    min-width: min(80vw, 22em);
    padding: 1.4em 1.6em 1.2em;
    border-radius: 1.2em;
    background: rgb(12 14 20 / 0.92);
    box-shadow: 0 1.2em 4em rgb(0 0 0 / 0.55);
    font-size: clamp(1.2rem, 3.6vh, 2.6rem);
    text-align: left;
    animation: gmenu-in 360ms cubic-bezier(0.16, 1, 0.3, 1) both;
  }
  @keyframes gmenu-in {
    from {
      opacity: 0;
      transform: translateY(1.5em) scale(0.95);
    }
  }
  .gtitle {
    display: block;
    margin-bottom: 0.8em;
    font-size: 0.8em;
    font-weight: 700;
    letter-spacing: 0.08em;
    text-transform: uppercase;
    opacity: 0.6;
  }
  .gchoices {
    position: relative;
    display: grid;
    gap: 0.5em;
  }
  .gchoice {
    position: relative;
    z-index: 1;
    display: flex;
    align-items: baseline;
    justify-content: space-between;
    gap: 1em;
    height: 2.4em;
    line-height: 2.4em;
    padding: 0 1em;
    font-weight: 700;
    transition: color 180ms ease;
  }
  .gchoice small {
    font-size: 0.6em;
    font-weight: 600;
    opacity: 0.6;
  }
  .gchoice.on {
    color: #101216;
  }
  /* One highlight that glides between the two (2.4em + 0.5em apart). */
  .gcursor {
    position: absolute;
    left: 0;
    right: 0;
    top: 0;
    height: 2.4em;
    border-radius: 0.7em;
    background: #f2f3f5;
    box-shadow: 0 0 1.4em rgb(242 243 245 / 0.4);
    transform: translateY(calc(var(--at) * 2.9em));
    transition: transform 280ms var(--spring);
  }
  .gcursor.bump {
    animation: gbump 240ms ease-out;
  }
  @keyframes gbump {
    35% {
      transform: translateY(
        calc(var(--at) * 2.9em + (0.5 - var(--at)) * -0.5em)
      );
    }
  }
  .ghints {
    display: flex;
    gap: 1.4em;
    justify-content: flex-end;
    margin-top: 1.1em;
    font-size: 0.7em;
    font-weight: 600;
  }
  .ghints span {
    display: inline-flex;
    align-items: center;
    gap: 0.4em;
  }
  @media (prefers-reduced-motion: reduce) {
    .gmenu,
    .gcursor {
      animation: none;
      transition: none;
    }
  }
  .pad {
    position: absolute;
    left: 50%;
    bottom: 4vh;
    transform: translateX(-50%);
    padding: 0.55em 1.3em;
    border-radius: 999px;
    background: rgb(0 0 0 / 0.75);
    color: #fff;
    font-size: clamp(1.2rem, 3.6vh, 2.4rem);
    font-weight: 600;
    pointer-events: none;
  }
</style>

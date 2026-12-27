<!-- SPDX-License-Identifier: Apache-2.0 -->
<script lang="ts">
  import { DIAG_KEY, isDiagLevel } from "./lib/diagnostics";
  import type { MusicVideosData } from "./lib/musicVideos";
  import type { GlanceItem } from "./lib/glance";
  import { untrack } from "svelte";
  import { applyFont, applyTheme } from "@pineda-web/tokens";
  import { createClient, type Theme } from "@pineda-web/protocol";

  import AlarmTakeover from "./components/AlarmTakeover.svelte";
  import Alternate from "./components/Alternate.svelte";
  import CameraTakeover from "./components/CameraTakeover.svelte";
  import DriftBackground from "./components/DriftBackground.svelte";
  import NightClock from "./components/NightClock.svelte";
  import Overlay from "./components/Overlay.svelte";
  import RoundStage from "./components/RoundStage.svelte";
  import Stage from "./components/Stage.svelte";
  import StatusPill from "./components/StatusPill.svelte";
  import Takeover from "./components/Takeover.svelte";
  import { pick, type TimerEntry, type WeatherData } from "./cards/types";
  import { a11y, initA11y, KEY as A11Y_KEY } from "./lib/a11y.svelte";
  import {
    clockFace,
    initClockFace,
    isClockFace,
    KEY as CLOCKFACE_KEY,
    resolvePhotoClock,
    takeLegacyPhotoClock,
  } from "./lib/clockface.svelte";
  import { Connection } from "./lib/connection.svelte";
  import { dayTints } from "./lib/daypart";
  import { reloadOnTurn, reportViewport } from "./lib/device";
  import {
    display,
    initDisplay,
    KEY as DISPLAY_KEY,
    type DisplaySize,
  } from "./lib/display.svelte";
  import { enterEdit } from "./lib/edit.svelte";
  import { initIdle } from "./lib/idle.svelte";
  import { initPlatform, platform, PLATFORM_KEY } from "./lib/platform.svelte";
  import { isPreview, startMirror } from "./lib/preview.svelte";
  import { fade } from "svelte/transition";
  import { readLocal, writeLocal } from "./lib/storage";
  import { parseClockTime } from "./lib/format";
  import { clock, startClock, stopClock } from "./lib/time.svelte";
  import { frame } from "./lib/frame.svelte";
  import { isNightClock } from "./lib/nightClock";
  import { applyPrefs, prefs } from "./lib/prefs.svelte";
  import { chimeForFinishedTimers } from "./lib/timerSound.svelte";
  import {
    initMotion,
    motion,
    MOTION_KEY,
    type MotionChoice,
  } from "./lib/tier.svelte";
  import { reset as resetWizard } from "./lib/wizard.svelte";
  import { shuffle } from "./lib/shuffle.svelte";

  const baseUrl = import.meta.env.VITE_API_URL ?? "";
  const client = createClient(baseUrl);

  let connection = $state<Connection | undefined>();
  let error = $state<string | undefined>();
  /** When the next try to reach the server is due (ms epoch). */
  let retryAt = $state(0);
  const retryIn = $derived(
    Math.max(0, Math.ceil((retryAt - clock.now.getTime()) / 1000)),
  );
  let themes = $state<Theme[]>([]);
  let settingsOpen = $state(false);
  // Settings and the setup wizard load when first opened, not at start-up:
  // a kiosk can run for weeks without either, so it shouldn't parse them.
  const settingsSheet = () => import("./components/Settings.svelte");
  // Only a voice image search shows it, so it isn't in the start-up bundle.
  const imageCollage = () => import("./components/ImageCollageTakeover.svelte");
  const recipeChoices = () =>
    import("./components/RecipeChoicesTakeover.svelte");
  const placeMap = () => import("./components/MapTakeover.svelte");
  const chart = () => import("./components/ChartTakeover.svelte");
  const tvShow = () => import("./components/TvShowTakeover.svelte");
  const movie = () => import("./components/MovieTakeover.svelte");
  const showtimes = () => import("./components/ShowtimesTakeover.svelte");
  const person = () => import("./components/PersonTakeover.svelte");
  const comingSoon = () => import("./components/ComingSoonTakeover.svelte");
  const profile = () => import("./components/ProfileTakeover.svelte");
  const game = () => import("./components/GameTakeover.svelte");
  const padLayer = () => import("./components/PadLayer.svelte");
  const setupWizard = () => import("./components/Wizard.svelte");
  const updateOverlay = () => import("./components/UpdateOverlay.svelte");
  const pairCode = () => import("./components/PairCode.svelte");
  const voiceTraining = () =>
    import("./components/VoiceTrainingTakeover.svelte");

  // Small hours (see lib/nightClock): a lone clock on black replaces the
  // dashboard — unless the screen has it switched off, or all the time when
  // it's held on. A held clock shows its photos, but not in the small hours:
  // then it's the plain clock too. A tap shows the dashboard for a while
  // (Settings → Night & sleep), then it's back.
  let peekUntil = $state(0);

  const smallHours = $derived(
    isNightClock(clock.now, {
      weeknightStart: prefs.night_weeknight_start,
      weekendStart: prefs.night_weekend_start,
      end: prefs.night_end,
      weekendEnd: prefs.night_weekend_end,
    }),
  );

  const sleeping = $derived.by(() => {
    const view = connection?.view;
    if (!view?.night_clock) return false;
    const due = view.night_clock_hold || smallHours;
    return due && clock.now.getTime() >= peekUntil;
  });

  // Hands-free ambient cycle (Option C): when resting on the photo clock / night clock,
  // periodically reveal the dashboard so the card queue rotates for peek_s seconds.
  $effect(() => {
    if (!prefs.dynamic_shuffle || !sleeping || settingsOpen) return;
    const intervalMs = Math.max(60_000, (prefs.ambient_cycle_m ?? 5) * 60_000);
    const timer = setTimeout(() => {
      peekUntil = Date.now() + (prefs.peek_s ?? 60) * 1000;
    }, intervalMs);
    return () => clearTimeout(timer);
  });

  // Pause dynamic shuffle whenever settings is open
  $effect(() => {
    if (settingsOpen) shuffle.pause();
    else shuffle.resume();
  });
  let setupNeeded = $state(false);

  // A full-screen card (Antigua's recipe) over the dashboard or the night
  // clock. The server takes it down at expires_at; the client check covers a
  // dropped stream and a cached view from before a reload.
  const takeover = $derived.by(() => {
    const t = connection?.view?.takeover;
    return t && Date.parse(t.expires_at) > clock.now.getTime() ? t : null;
  });

  // A game covers the whole screen and needs every frame the Pi has: nothing
  // is drawn under it (no clock, no melt, no backdrop) while it's up.
  const gameUp = $derived(takeover?.card.kind === "game" && !settingsOpen);

  // While this screen shows its dashboard, tell the server every 30 s: the
  // card-only feeds idle (hourly) under the held clock, and come back to
  // their own pace, refreshed, the moment a peek or Settings shows the cards.
  const dashboardUp = $derived(
    !!connection?.view && !gameUp && !(sleeping && !settingsOpen),
  );
  $effect(() => {
    if (!dashboardUp || isPreview) return;
    void client.reportAwake();
    const id = setInterval(() => void client.reportAwake(), 30_000);
    return () => clearInterval(id);
  });

  // The game controller outside a game (components/PadLayer): loaded once
  // Chromium has seen one, which it reports on the first button press.
  let padSeen = $state(false);
  /** The controller's menu or help covers the screen (PadLayer): nothing
      under it is drawn, and the photo holds still. */
  let padCover = $state(false);
  $effect(() => {
    document.documentElement.toggleAttribute("data-pad-cover", padCover);
  });
  /*
   * The PS4 touchpad isn't a gamepad button on the kiosk: Linux's
   * hid-playstation driver makes it a mouse of its own, so a press was a
   * click wherever the hidden pointer was ("Back to dashboard" came up) and
   * Chromium never shows button 17. The kiosk has no other mouse (no
   * touchscreen either), so there mouse input is the touchpad: a press is
   * counted for PadLayer, and none of it reaches the page.
   */
  let touchpadPresses = $state(0);
  $effect(() => {
    if (isPreview || !platform.isPi) return;
    // Pointer events and clicks are all the page listens to (nothing uses
    // the mouse-only ones).
    const types = ["pointerdown", "pointerup", "pointermove", "click", "wheel"];
    const take = (e: Event) => {
      const p = e as PointerEvent;
      if (p.pointerType && p.pointerType !== "mouse") return;
      e.preventDefault();
      e.stopImmediatePropagation();
      if (e.type == "pointerdown" && !p.button) touchpadPresses++;
      padSeen ||= e.type == "pointerdown";
    };
    const opts = { capture: true, passive: false };
    types.forEach((t) => addEventListener(t, take, opts));
    return () => types.forEach((t) => removeEventListener(t, take, opts));
  });
  $effect(() => {
    if (isPreview) return;
    const seen = () => (padSeen = true);
    if (navigator.getGamepads?.().some(Boolean)) seen();
    window.addEventListener("gamepadconnected", seen, { once: true });
    return () => window.removeEventListener("gamepadconnected", seen);
  });

  // Day-part tint (lib/daypart): amber around sunrise/sunset, indigo at night.
  // minuteOfDay is a primitive, so the 1 s tick doesn't re-run the tint math.
  const minuteOfDay = $derived(
    clock.now.getHours() * 60 + clock.now.getMinutes(),
  );
  const today = $derived(
    connection?.view
      ? pick<WeatherData>(connection.view, "weather")?.forecast?.[0]
      : undefined,
  );
  // Glass themes keep their own wallpaper; the drift would paint over it.
  const drifting = $derived(
    !!connection?.view?.animated_background &&
      themes.find((t) => t.name === connection?.view?.theme)?.surface !==
        "glass",
  );
  const tints = $derived(
    dayTints(
      minuteOfDay,
      parseClockTime(today?.sunrise),
      parseClockTime(today?.sunset),
    ),
  );

  // Optional spoken updates (Accessibility → Announce updates).
  let announcement = $state("");
  $effect(() => {
    const view = connection?.view;
    if (!a11y.announceUpdates || !view) return;
    const parts: string[] = [];
    if (view.alert)
      parts.push(`Alert: ${view.alert.event}. ${view.alert.headline}`);
    if (view.state === "playing") parts.push("Now playing");
    announcement = parts.join(". ");
  });

  // A custom theme was made or edited since the list was fetched: fetch it
  // again so the new colours show without a reload.
  let themesRev: number | undefined;
  $effect(() => {
    const view = connection?.view;
    if (!view || themesRev === view.theme_rev) return;
    const known = themes.some((t) => t.name === view.theme);
    const first = themesRev === undefined;
    themesRev = view.theme_rev;
    if (first && known) return;
    void client.listThemes().then(
      (list) => (themes = list.themes),
      () => {},
    );
  });

  // Formatting, timings and the night schedule (lib/prefs) for every card.
  $effect(() => {
    applyPrefs(connection?.view?.prefs);
  });

  // A timer that ran out plays this screen's chime (Settings → Timers).
  $effect(() => {
    chimeForFinishedTimers(connection?.view?.data?.timer);
  });

  let activeThemeName = "";
  $effect(() => {
    const view = connection?.view;
    if (!view) return;
    const theme = themes.find((candidate) => candidate.name === view.theme);
    const themeChanged =
      activeThemeName !== "" && activeThemeName !== view.theme;
    activeThemeName = view.theme ?? "";

    const apply = () => {
      if (theme) applyTheme(theme);
      // The profile's accent colour wins over the theme's (Appearance).
      if (theme && view.prefs?.accent) {
        document.documentElement.style.setProperty(
          "--accent",
          view.prefs.accent,
        );
      }
      // The profile's font wins; a theme of your own can bring one too.
      applyFont(view.font ?? theme?.font);
      document.documentElement.dataset.layout = view.layout;
      frame.inset = (view.frame_inset ?? 0) / 100;
      document.documentElement.style.setProperty(
        "--frame-inset",
        String(view.frame_inset ?? 0),
      );
      clockFace.pushed = isClockFace(view.clock_face) ? view.clock_face : null;

      // Liquid Glass wallpaper: pin the URL to the revision so a new upload
      // repaints live displays. rev 0 (or a non-glass theme) → the CSS gradient.
      // With "every theme" on, a solid theme shows it too (styles/base.css).
      const root = document.documentElement;
      const everywhere =
        !!view.prefs?.wallpaper_everywhere && view.wallpaper_rev > 0;
      root.toggleAttribute(
        "data-wallpaper",
        everywhere && theme?.surface !== "glass",
      );
      if (
        (theme?.surface === "glass" || everywhere) &&
        view.wallpaper_rev > 0
      ) {
        root.style.setProperty(
          "--glass-wallpaper",
          `url("/api/wallpaper?v=${view.wallpaper_rev}")`,
        );
        // Heavier after dark so a bright daytime photo doesn't glare at night.
        root.style.setProperty(
          "--glass-scrim",
          root.dataset.dark
            ? "rgba(8, 10, 24, 0.58)"
            : "rgba(18, 22, 38, 0.28)",
        );
      } else {
        root.style.removeProperty("--glass-wallpaper");
        root.style.removeProperty("--glass-scrim");
      }
    };

    if (
      themeChanged &&
      typeof document !== "undefined" &&
      typeof document.startViewTransition === "function" &&
      motion.tier !== "lite" &&
      !motion.reduced
    ) {
      document.startViewTransition(() => {
        apply();
      });
    } else {
      apply();
    }
  });

  // The Photo Clock's settings used to stay in this browser; hand them to
  // the server the first time it has none, so Settings anywhere can see them.
  let legacyChecked = false;
  $effect(() => {
    const view = connection?.view;
    if (legacyChecked || isPreview || !view) return;
    legacyChecked = true;
    if (view.photo_clock) return;
    const legacy = takeLegacyPhotoClock();
    if (legacy) void client.updateDisplay({ photo_clock: legacy });
  });

  // Tell the server how this screen draws itself, for the phone menu's live
  // miniature (lib/preview). Again whenever any of it changes.
  let lookSent = "";
  $effect(() => {
    if (isPreview || !connection) return;
    const look = {
      clock_face: clockFace.face,
      pi: platform.isPi,
      scale: display.scale,
    };
    const key = JSON.stringify(look);
    if (key === lookSent) return;
    lookSent = key;
    void client.reportLook(look);
  });

  // One-time kiosk provisioning for screens with no touch/mouse input: a
  // launch URL like `/?reduceTransparency=1&motion=standard` seeds the same
  // localStorage the Accessibility/Display settings write to, *before*
  // init*() reads it — so an unreachable screen never needs its toggle
  // flipped by hand. This writes raw storage rather than calling the live
  // setA11y/setMotionChoice setters: those also stamp <html> synchronously,
  // which the boot $effect below would track as a dependency and re-trigger
  // itself over (Svelte throws effect_update_depth_exceeded).
  function seedKioskParams(): void {
    const params = new URLSearchParams(location.search);
    if (params.has("reduceTransparency")) {
      const reduceTransparency = params.get("reduceTransparency") !== "0";
      let saved: Record<string, unknown> = {};
      try {
        saved = JSON.parse(readLocal(A11Y_KEY) ?? "{}");
      } catch {
        saved = {};
      }
      writeLocal(A11Y_KEY, JSON.stringify({ ...saved, reduceTransparency }));
    }
    const motionParam = params.get("motion") as MotionChoice | null;
    if (
      motionParam === "auto" ||
      motionParam === "lite" ||
      motionParam === "standard" ||
      motionParam === "rich"
    ) {
      writeLocal(MOTION_KEY, motionParam);
    }
    const sizeParam = params.get("size") as DisplaySize | null;
    if (
      sizeParam === "auto" ||
      sizeParam === "s" ||
      sizeParam === "m" ||
      sizeParam === "l" ||
      sizeParam === "xl"
    ) {
      writeLocal(DISPLAY_KEY, sizeParam);
    }
    const clockParam = params.get("clock");
    if (isClockFace(clockParam)) {
      writeLocal(CLOCKFACE_KEY, clockParam);
    }
    const diagParam = params.get("diag");
    if (isDiagLevel(diagParam)) writeLocal(DIAG_KEY, diagParam);
    const piParam = params.get("pi");
    if (piParam === "1" || piParam === "0") {
      writeLocal(PLATFORM_KEY, piParam);
    }
  }

  // A kiosk display boots the moment the compositor is up — often a beat before
  // pineda-web is answering requests, or straight through a service restart.
  // The SSE stream reconnects itself; this initial handshake didn't, so one
  // transient "Failed to fetch" used to latch the fatal screen until someone
  // reloaded the browser by hand. Retry with backoff instead, and clear the
  // banner once we're through.
  //
  // `stopped`/`retry`/`attempt` live *inside* the effect (not at component
  // scope) on purpose: initPlatform/initA11y/initDisplay/initMotion each read
  // a bit of reactive state to decide what to stamp on <html>, which makes
  // this effect re-run itself once right after the initial commit (the same
  // mechanism seedKioskParams works around above, just one layer short of the
  // effect_update_depth_exceeded case). A component-scope `stopped` flag would
  // have its cleanup set it true on that extra run and never reset it, so the
  // in-flight connect() from the first run — and every run after — would see
  // stopped=true forever and never call conn.start(). Scoping it per-run means
  // each run's cleanup only ever cancels *that run's* in-flight connect().
  $effect(() => {
    let retry: ReturnType<typeof setTimeout> | undefined;
    let attempt = 0;
    let stopped = false;
    let stopMirror: (() => void) | undefined;
    let stopViewport: (() => void) | undefined;
    let stopTurn: (() => void) | undefined;

    async function connect(): Promise<void> {
      if (stopped) return;
      try {
        const [themeList, config] = await Promise.all([
          client.listThemes(),
          client.getConfig(),
        ]);
        if (stopped) return;
        themes = themeList.themes;
        setupNeeded = !isPreview && !config.setup_complete;
        const conn = new Connection(baseUrl);
        conn.start();
        connection = conn;
        if (isPreview) stopMirror = startMirror(client);
        else stopViewport = reportViewport(client);
        error = undefined;
        attempt = 0;
      } catch (cause) {
        error =
          cause instanceof Error ? cause.message : "Could not reach the server";
        attempt += 1;
        const delay = Math.min(30_000, 1000 * 2 ** Math.min(attempt, 5));
        retryAt = Date.now() + delay;
        retry = setTimeout(() => void connect(), delay);
      }
    }

    // Untracked: the inits read the state they stamp, and the preview's
    // mirror writes that state (Pi mode, scale) on every poll. Tracked, each
    // write re-ran this effect, which reconnected and restarted the mirror in
    // a tight loop that crashed iOS Safari.
    const stopIdle = untrack(() => {
      if (!isPreview) seedKioskParams();
      initPlatform();
      if (platform.isPi && !isPreview) stopTurn = reloadOnTurn();
      initA11y();
      initDisplay();
      initMotion();
      initClockFace();
      startClock();
      void connect();
      return initIdle();
    });
    return () => {
      stopped = true;
      clearTimeout(retry);
      stopMirror?.();
      stopViewport?.();
      stopTurn?.();
      connection?.stop();
      stopClock();
      stopIdle();
    };
  });
</script>

{#if connection?.view && !gameUp}
  <!-- Not under the Photo/night clock: it covers the whole screen, so the
       gradient would repaint every 2 s with nothing of it seen. -->
  {#if drifting && !(sleeping && !settingsOpen)}
    <DriftBackground />
  {/if}
  <!-- No transition: it steps once a minute by ≤ ~0.005, imperceptibly, where
       a transition would repaint the full viewport every frame on the Pi. -->
  <div class="daytint" aria-hidden="true">
    <span class="warm" style:opacity={tints.warm}></span>
    <span class="cool" style:opacity={tints.cool}></span>
  </div>
{/if}

{#if error && !connection}
  <div class="fatal" role="alert">
    <p>Can't reach the display server</p>
    <span
      >{retryIn > 0 ? `Trying again in ${retryIn} s` : "Trying again…"}. Check
      that the server is on and this device is on your home network.</span
    >
  </div>
{:else if setupNeeded && connection}
  {#await setupWizard() then { default: Wizard }}
    <Wizard onDone={() => (setupNeeded = false)} />
  {/await}
{:else if gameUp}
  <!-- GameTakeover is the whole screen. -->
{:else if connection?.view && sleeping && !settingsOpen}
  <NightClock
    font={connection.view.night_clock_font}
    color={connection.view.night_clock_color}
    tint={connection.view.night_clock_tint}
    photoClock={resolvePhotoClock(connection.view.photo_clock)}
    weather={pick<WeatherData>(connection.view, "weather")}
    units={connection.view.units}
    nowPlaying={pick(connection.view, "nowPlaying")}
    timers={pick<TimerEntry[]>(connection.view, "timer") ?? []}
    glance={pick<GlanceItem[]>(connection.view, "glance") ?? null}
    radar={pick(connection.view, "radar") ?? null}
    musicVideos={pick<MusicVideosData>(connection.view, "musicVideos") ?? null}
    paused={padCover}
    covered={padCover}
    photo={connection.view.night_clock_hold &&
      connection.view.night_clock_photo &&
      !smallHours}
    onWake={() => (peekUntil = Date.now() + prefs.peek_s * 1000)}
    held={connection.view.night_clock_hold}
    onLeave={() => {
      // A peek covers the round trip, and the small hours if it's late.
      peekUntil = Date.now() + prefs.peek_s * 1000;
      void client.updateDisplay({ night_clock_hold: false });
    }}
    onSettings={connection.view.locked || isPreview
      ? undefined
      : () => (settingsOpen = true)}
  />
  <Overlay
    brightness={connection.view.brightness}
    blackout={connection.view.blackout}
  />
{:else if connection?.view}
  <div class="stage-wrap" in:fade={{ duration: 360 }}>
    {#if connection.view.shape === "circle"}
      <RoundStage view={connection.view} />
    {:else if connection.view.alternate && !isPreview}
      <Alternate view={connection.view} />
    {:else}
      <Stage view={connection.view} />
    {/if}
  </div>
  <Overlay
    brightness={connection.view.brightness}
    blackout={connection.view.blackout}
  />
  {#if !connection.view.locked && !isPreview}
    <button
      type="button"
      class="gear"
      aria-label="Settings"
      aria-haspopup="dialog"
      onclick={() => (settingsOpen = true)}
      ><span aria-hidden="true">⚙</span></button
    >
  {/if}
  {#if !isPreview}<StatusPill
      status={connection.status}
      since={connection.view?.generated_at}
    />{/if}
  {#if a11y.announceUpdates}
    <div class="visually-hidden" role="status" aria-live="polite">
      {announcement}
    </div>
  {/if}
  {#if settingsOpen}
    {#await settingsSheet() then { default: Settings }}
      <Settings
        canEditLayout={!connection.view.locked}
        onEditLayout={() => {
          const v = connection?.view;
          if (!v) return;
          const hero = v.hero.kind === "card" ? (v.hero.card ?? null) : null;
          enterEdit(
            hero,
            v.cards.map((c) => c.id),
          );
          settingsOpen = false;
        }}
        onClose={() => (settingsOpen = false)}
        onRunSetup={() => {
          resetWizard();
          settingsOpen = false;
          setupNeeded = true;
        }}
      />
    {/await}
  {/if}
{:else}
  <div class="loading" role="status">
    <div class="loading-pulse" aria-hidden="true">
      <span class="loading-ring"></span>
      <span class="loading-dot"></span>
    </div>
    <span>Connecting…</span>
  </div>
{/if}

{#if padSeen && connection?.view}
  {#await padLayer() then { default: PadLayer }}
    <PadLayer
      active={takeover?.card.kind !== "game" && !settingsOpen && !setupNeeded}
      touchpad={touchpadPresses}
      oncover={(on) => (padCover = on)}
    />
  {/await}
{/if}

{#if takeover && !settingsOpen && !setupNeeded}
  {#key takeover.shown_at}
    {#if takeover.card.kind === "camera"}
      <CameraTakeover {takeover} />
    {:else if takeover.card.kind === "alarm"}
      <AlarmTakeover {takeover} />
    {:else if takeover.card.kind === "image_search"}
      {#await imageCollage() then { default: ImageCollage }}
        <ImageCollage {takeover} />
      {/await}
    {:else if takeover.card.kind === "recipe_choices"}
      {#await recipeChoices() then { default: RecipeChoices }}
        <RecipeChoices {takeover} />
      {/await}
    {:else if takeover.card.kind === "map"}
      {#await placeMap() then { default: PlaceMap }}
        <PlaceMap {takeover} />
      {/await}
    {:else if takeover.card.kind === "chart"}
      {#await chart() then { default: Chart }}
        <Chart {takeover} />
      {/await}
    {:else if takeover.card.kind === "tv_show"}
      {#await tvShow() then { default: TvShow }}
        <TvShow {takeover} />
      {/await}
    {:else if takeover.card.kind === "movie"}
      {#await movie() then { default: Movie }}
        <Movie {takeover} />
      {/await}
    {:else if takeover.card.kind === "showtimes"}
      {#await showtimes() then { default: Showtimes }}
        <Showtimes {takeover} />
      {/await}
    {:else if takeover.card.kind === "person"}
      {#await person() then { default: Person }}
        <Person {takeover} />
      {/await}
    {:else if takeover.card.kind === "coming_soon"}
      {#await comingSoon() then { default: ComingSoon }}
        <ComingSoon {takeover} />
      {/await}
    {:else if takeover.card.kind === "profile"}
      {#await profile() then { default: Profile }}
        <Profile {takeover} />
      {/await}
    {:else if takeover.card.kind === "voice_training"}
      {#await voiceTraining() then { default: VoiceTraining }}
        <VoiceTraining {takeover} level={connection?.voiceLevel ?? null} />
      {/await}
    {:else if takeover.card.kind === "game"}
      {#await game() then { default: Game }}
        <Game {takeover} touchpad={touchpadPresses} />
      {/await}
    {:else}
      <Takeover {takeover} />
    {/if}
  {/key}
{/if}

<!-- The pairing code Antigua was asked for (pinedaview.pairing). -->
{#if connection?.pairCode}
  {#await pairCode() then { default: PairCode }}
    <PairCode
      event={connection.pairCode}
      onDone={() => {
        if (connection) connection.pairCode = null;
      }}
    />
  {/await}
{/if}

<!-- Not for "checking": the timer checks every 5 min; only a real update takes the screen. -->
{#if connection?.updateStatus && connection.updateStatus.state !== "idle" && connection.updateStatus.state !== "checking"}
  {#await updateOverlay() then { default: UpdateOverlay }}
    <UpdateOverlay
      status={connection.updateStatus}
      onDismiss={() => {
        const wasSuccess = connection?.updateStatus?.state === "success";
        connection?.dismissUpdate();
        if (wasSuccess) {
          window.location.reload();
        }
      }}
    />
  {/await}
{/if}

<style>
  /* Under the controller's menu or help (opaque, z-index 40 over every card):
     not drawn at all, so the Pi only composites the menu. */
  :global(:root[data-pad-cover] #app > :not(.pad-page, .pad-pill)) {
    visibility: hidden;
  }
  /* Above the wallpaper (canvas background), below all positioned chrome. */
  .stage-wrap {
    height: 100%;
    width: 100%;
  }
  .daytint {
    position: fixed;
    inset: 0;
    z-index: -1;
    pointer-events: none;
  }
  .daytint span {
    position: absolute;
    inset: 0;
  }
  .daytint .warm {
    background: #ff9459; /* dawn/dusk amber */
  }
  .daytint .cool {
    background: #1b2152; /* moonlit indigo */
  }
  .fatal,
  .loading {
    display: flex;
    flex-direction: column;
    align-items: center;
    justify-content: center;
    gap: var(--space-2);
    height: 100%;
    color: var(--on-stage-soft);
    font-size: var(--type-md);
  }
  .fatal p {
    color: var(--on-stage);
  }
  .fatal span,
  .loading span {
    font-size: var(--type-sm);
  }
  .loading-pulse {
    position: relative;
    width: calc(2.4rem * var(--ui-scale));
    height: calc(2.4rem * var(--ui-scale));
    display: grid;
    place-items: center;
  }
  .loading-ring {
    position: absolute;
    inset: 0;
    border-radius: 50%;
    border: 2px solid color-mix(in srgb, var(--accent) 40%, transparent);
    animation: ring-pulse 2s cubic-bezier(0.16, 1, 0.3, 1) infinite;
  }
  .loading-dot {
    width: calc(0.6rem * var(--ui-scale));
    height: calc(0.6rem * var(--ui-scale));
    border-radius: 50%;
    background: var(--accent);
    box-shadow: 0 0 14px var(--accent);
    animation: dot-breathe 2s ease-in-out infinite;
  }
  @keyframes ring-pulse {
    0% {
      transform: scale(0.6);
      opacity: 0.8;
    }
    100% {
      transform: scale(1.6);
      opacity: 0;
    }
  }
  @keyframes dot-breathe {
    0%,
    100% {
      transform: scale(0.85);
      opacity: 0.6;
    }
    50% {
      transform: scale(1.15);
      opacity: 1;
    }
  }
  @media (prefers-reduced-motion: reduce) {
    .loading-ring,
    .loading-dot {
      animation: none;
    }
  }
  .gear {
    position: fixed;
    top: calc(
      max(var(--space-2), env(safe-area-inset-top)) + var(--frame-y, 0px)
    );
    right: calc(
      max(var(--space-2), env(safe-area-inset-right)) + var(--frame-x, 0px)
    );
    width: var(--icon-tap);
    height: var(--icon-tap);
    display: grid;
    place-items: center;
    border: none;
    border-radius: 50%;
    background: color-mix(in srgb, var(--on-stage) 10%, transparent);
    color: var(--on-stage-soft);
    font-size: calc(1rem * var(--ui-scale));
    cursor: pointer;
    opacity: 0.5;
    z-index: 12;
  }
  .gear:hover,
  .gear:focus-visible {
    opacity: 1;
  }
  @media (prefers-reduced-motion: no-preference) {
    .gear {
      transition: opacity var(--dur-fast) linear;
    }
  }
</style>

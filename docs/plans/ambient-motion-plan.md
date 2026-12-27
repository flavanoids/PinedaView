# Ambient motion plan — settled values, the minute rule, the day-part tint

**Status (2026-10-02):** work items A–F implemented on `development`
(uncommitted); client `check` gate green. §5's `void el.offsetHeight` question
was sidestepped with `el.getBoundingClientRect()`. Remaining: on-hardware
eyeball (§4), tint tuning, and the kiosk motion-tier check (§5).

## 0. The three approved ideas

- **#3 Value settles** — when a displayed value changes (temp 71°→72°, humidity,
  AQI, commute ETA), the new figure eases up into place (small translate + fade,
  ~260 ms, once) instead of snapping. Generalizes the clock's `swap-in` pattern
  into a shared action.
- **#4 The clock ticks** — the stack face's `.rule` separator becomes a minute
  hand: it snaps back to empty as the minutes swap, then a single composited
  `scaleX` transition refills it across the minute. Time visibly passing at a
  glance-proof pace. (The "colon dip" sub-idea is moot: the stack face has no
  colon — HH stacked over MM — and NightClock already breathes its colon via a
  transition. The rule _is_ the equivalent element.)
- **#6 Day-part tint** — two solid full-viewport colour washes under the cards:
  an amber flare that peaks through the hour around sunrise and sunset, an
  indigo wash that covers the night and drains away with dawn. The room feels
  the time of day without a single moving pixel.

Explicitly out of scope (agreed): particles, rain overlays, parallax, animated
gradients, glow pulses — continuous paint / per-frame work the Pi can't afford.
Idea #2 (check/pin the kiosk's motion tier) was **not** picked but is flagged in
§5 because it may be free aliveness.

## 1. Ground rules found in the code (these shape every design below)

1. **Idle pauses animations, never transitions.** `lib/idle.svelte.ts` stamps
   `data-idle="true"` after 60 s with no input (or while hidden);
   `packages/tokens/src/tokens.css:144` pauses **all** CSS _animations_ under it.
   A kiosk sits idle ~all day → aliveness must be built as **transitions tied to
   state changes** (data arrivals, minute rollovers), not infinite loops.
   `NightClock.svelte` already uses exactly this trick for its breathing colon
   (comment: "a transition, not a CSS animation, so the idle rule … doesn't
   freeze it mid-fade").
2. **Latent bug in that idle rule:** one-shot keyframes with
   `animation-fill-mode: both` (`swap-in`, `flip-down` in
   `web/src/cards/ClockFaces.svelte`) that mount _while idle_ freeze at their
   `from` frame (`opacity: 0`) → on a Standard/Rich tablet idle >60 s, the minute
   rollover can leave the clock digits **invisible until touched**. (The Pi is
   unaffected only because lite tier sets `animation: none`.) Work item A fixes
   this class of bug.
3. **Motion tiers:** `lib/tier.svelte.ts` — lite/standard/rich, `detectMotionTier()`
   hard-floors a detected Pi to **lite** (`platform.isPi`); a kiosk URL can seed
   `?motion=standard` via `App.svelte seedKioskParams()`. At lite today, the
   Cycler crossfades, clock swap-ins and the eq bars are all dark.
   **`Photo.svelte:184` precedent:** a composited opacity blend is cheap enough
   to keep on the Pi — only `prefers-reduced-motion` kills the photo fade.
4. **The true infinite loops in the tree** (what idle _should_ pause): eq bars
   (`NowPlaying.svelte`), alert flash (`Countdown.svelte` `.alerting`,
   `Timer.svelte` `.timer.done .time`). Everything else animated is one-shot.
5. **Sun data is already client-side:** the weather store's
   `forecast[0].sunrise/sunset` arrive as "7:13 AM"-style strings
   (`cards/types.ts WeatherDay`); `Weather.svelte` has a local parser
   (`minutesOf`, ~line 59) worth promoting to `lib/format.ts`. The server
   _additionally_ already flips every theme to its `<name>_night` twin at the
   exact sun moments (SunScheduler, commit `7b463b1`) — the tint is the
   **gradual wash between those binary switches**, so keep it modest so it
   doesn't fight the twins or the glass `--glass-scrim` (which already darkens
   a wallpaper after dark).
6. **`Metric.svelte`** is the shared label+value component (used by AirQuality,
   IndoorClimate). Weather's big temp and stat values are inline in the card.
7. Stack/z-order for the tint: body's background (wallpaper) propagates to the
   canvas; a `position: fixed; z-index: -1` element paints **above the canvas
   background but below all positioned chrome** (Stage is `position: relative`,
   NightClock is opaque `z-index: 11`, Overlay is 25/30). Glass cards'
   `backdrop-filter` samples it → cards pick up the ambient warmth for free
   (except on the Pi, where glass blur is off by design).

## 2. Work items

### A. Idle → `[data-ambient]` opt-in (foundation, fixes the §1.2 bug)

`packages/tokens/src/tokens.css` — replace the blanket pause:

```css
:root[data-idle="true"] [data-ambient],
:root[data-idle="true"] [data-ambient] *,
:root[data-idle="true"] [data-ambient]::before,
:root[data-idle="true"] [data-ambient]::after,
:root[data-idle="true"] [data-ambient] *::before,
:root[data-idle="true"] [data-ambient] *::after {
    animation-play-state: paused !important;
}
```

Rewrite the comment: ambient = opted-in loops (eq bars, alert flashes) that
should freeze when the screen is untouched; one-shot change feedback (digit
swap-ins, value settles) keeps playing — pausing _those_ mid-flight used to hold
`both`-filled keyframes at their invisible first frame.

Add `data-ambient` to exactly three elements:
`NowPlaying.svelte` `<span class="eq">`, `Countdown.svelte`
`<div class="countdown">` (the flashing one), `Timer.svelte` `<span class="time">`.
`animation-play-state` isn't inherited, hence the `*` / pseudo variants in the
selector covering the eq `<i>` bars.

### B. `parseClockTime` in `lib/format.ts`

Promote Weather's `minutesOf` verbatim (same regex/semantics) as:

```ts
/** "7:13 AM" → minutes after midnight, or null when missing/malformed — the
    inverse of the clock faces' "h:mm" labels, for sunrise/sunset times the
    weather provider sends as preformatted strings. */
export function parseClockTime(time: string | undefined | null): number | null;
```

`Weather.svelte` drops its local copy and imports it. Tests into
`format.test.ts` (cases: "7:13 AM"→433, "12:00 PM"→720, "12:05 AM"→5,
undefined→null, garbage→null).

### C. `lib/daypart.ts` — pure tint math (+ `daypart.test.ts`)

Everything is minutes-past-midnight so it's unit-testable without Dates; App
derives the minute from the 1 s clock. Piecewise-linear targets:

```ts
export const DEFAULT_SUNRISE = 6 * 60 + 45; // until the weather store answers
export const DEFAULT_SUNSET = 18 * 60 + 15;
export interface DayTints {
    warm: number;
    cool: number;
} // 0–1 layer opacities
export function dayTints(
    minuteOfDay: number,
    sunriseMin: number | null,
    sunsetMin: number | null,
): DayTints;
```

- **warm** = max of two triangles: peak `0.18` at sunrise, peak `0.15` at
  sunset, half-width 45 min each.
- **cool** = `0.14 × max(morning, evening)` where
  `morning = 1 − ramp(t, rise−60, rise+15)` and `evening = ramp(t, set−15, set+60)`
  (`ramp` = clamped linear 0→1; handle the degenerate `from===to`). Night drains
  away across the dawn hour and rebuilds across dusk, cross-fading under the
  warm flare at both transitions.
- Constants live together at the top — they're the one thing that will want
  on-hardware tuning.

Test cases: deep night (cool = 0.14, warm 0); at sunrise (warm ≈ 0.18, cool ≈
0.028); midday (both 0); at sunset (warm 0.15); after `set+60` (cool 0.14);
nulls fall back to the defaults; outputs bounded [0, peak].

### D. Day tint layers in `App.svelte`

Script: derive `rise`/`set` minutes from
`pick<WeatherData>(view, "weather")?.forecast?.[0]` + `parseClockTime`, then
`const tints = $derived(dayTints(minuteOfDay, rise, set))` where `minuteOfDay`
is derived per-minute from `clock.now` (a primitive derived so the 1 s tick
doesn't re-run anything downstream).

Markup, hoisted **before** the main `{#if error…}` ladder, guarded by
`{#if connection?.view}` (NightClock's opaque black covers it; the Wizard sits
above it harmlessly):

```svelte
<div class="daytint" aria-hidden="true">
  <span class="warm" style:opacity={tints.warm}></span>
  <span class="cool" style:opacity={tints.cool}></span>
</div>
```

CSS (App-scoped):

```css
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
    background: #ff9459;
} /* dawn/dusk amber */
.daytint .cool {
    background: #1b2152;
} /* moonlit indigo */
```

**Deliberate: NO CSS transition on these layers.** The values recompute once a
minute and change by ≤ ~0.005/step — the crossfade is imperceptible stepping,
which costs one tiny solid-colour repaint a minute. A CSS transition would hold
a full-viewport repaint every frame for minutes on end — the exact Pi cost this
project keeps refusing (solid-colour quads, no `will-change`, no promotion).

A11y: add `.daytint { display: none; }` to both `[data-reduce-transparency]`
blocks in `tokens.css` (the toggle + the `@media prefers-reduced-transparency`
floor). It's colour, not motion — no motion-tier gating.

### E. `lib/settle.ts` — changed-value settle action

A transition (not an animation), so it plays on an idle screen and can't be
frozen mid-flight. Inline styles keep it self-contained (no per-card CSS
needed):

```ts
import { effectiveTier, motion } from "./tier.svelte";
const DUR = 260;

export function settle(node: HTMLElement, value: string) {
    let prev = value,
        timer: ReturnType<typeof setTimeout> | undefined;
    function play() {
        if (motion.reduced || effectiveTier() === "lite") return;
        clearTimeout(timer);
        // Park at the pre-state with no transition, commit it, then let a
        // transition ease back to the element's natural state.
        node.style.transition = "none";
        node.style.opacity = "0";
        node.style.transform = "translateY(0.35em)";
        void node.offsetHeight; // ← see open question in §5
        node.style.transition = `opacity ${DUR}ms ease, transform ${DUR}ms cubic-bezier(0.2, 0.9, 0.3, 1.2)`;
        node.style.opacity = "";
        node.style.transform = "";
        timer = setTimeout(() => (node.style.transition = ""), DUR);
    }
    return {
        update(v: string) {
            if (v !== prev) {
                prev = v;
                play();
            }
        },
        destroy() {
            clearTimeout(timer);
        },
    };
}
```

The `prev`-value guard makes it robust to either Svelte-5 action-update
semantic (update-at-mount vs update-on-change) and skips same-value re-renders
(matters inside the Cycler, which renders _both_ layers continuously).

Wire-ups:

- `components/Metric.svelte` — `use:settle={value}` on the `.value` span
  (covers AirQuality + IndoorClimate).
- `cards/Weather.svelte` — `use:settle={formatTemp(current.tempC, units)}` on
  `.temp`, `use:settle={s.value}` on each stat `dd`.

### F. Stack-face rule minute-fill (`cards/ClockFaces.svelte`)

```svelte
<span class="rule" bind:this={ruleEl}></span>
```

```ts
import { untrack } from "svelte";
import { effectiveTier, motion } from "../lib/tier.svelte";

let ruleEl = $state<HTMLSpanElement>();
// A primitive: only changes on the minute, so the effect doesn't re-run per tick.
const minuteStamp = $derived(now.getHours() * 60 + now.getMinutes());
$effect(() => {
    void minuteStamp;
    const el = ruleEl;
    if (!el) return;
    if (motion.reduced || effectiveTier() === "lite") {
        el.style.transition = "";
        el.style.transform = ""; // natural state = full-width rule
        return;
    }
    const seconds = untrack(() => now.getSeconds());
    el.style.transition = "none";
    el.style.transform = `scaleX(${seconds / 60})`;
    void el.offsetHeight; // commit the snap before the long transition
    el.style.transition = `transform ${(60 - seconds) * 1000}ms linear`;
    el.style.transform = "scaleX(1)";
});
```

CSS: add `transform-origin: 0 50%;` to `.stack .rule` (it's 2.2ch × 2px between
figures and date). The snap-to-empty lands with the `{#key parts.mm}` swap-in,
so the reset reads as part of the minute change. Runs in `ClockFacePreview`
too — fine/charming. No `will-change` (memory on the Pi).

**Tier call: standard+ only** (unlike the photo fade). A 60 s transform forces
active compositing every frame; at lite the kiosk's steady state is fully
static rendering and that's worth keeping. Consequence: the kiosk sees this
only if it pins `?motion=standard` — see §5.

## 3. Planned diffs, file by file

| File                               | Change                                                                                               |
| ---------------------------------- | ---------------------------------------------------------------------------------------------------- |
| `packages/tokens/src/tokens.css`   | idle rule → `[data-ambient]` opt-in (A); `.daytint` hidden under both reduce-transparency blocks (D) |
| `web/src/lib/format.ts`            | add `parseClockTime` (B)                                                                             |
| `web/src/lib/format.test.ts`       | parser tests (B)                                                                                     |
| `web/src/lib/daypart.ts`           | NEW — tint math + constants (C)                                                                      |
| `web/src/lib/daypart.test.ts`      | NEW — tests (C)                                                                                      |
| `web/src/lib/settle.ts`            | NEW — action (E)                                                                                     |
| `web/src/components/Metric.svelte` | `use:settle={value}` (E)                                                                             |
| `web/src/cards/Weather.svelte`     | import `parseClockTime`, drop local `minutesOf`; `use:settle` on `.temp` + stat `dd` (B, E)          |
| `web/src/cards/ClockFaces.svelte`  | rule minute-fill effect + `transform-origin` (F)                                                     |
| `web/src/App.svelte`               | tint layers + minute derivation + styles (D)                                                         |
| `web/src/cards/NowPlaying.svelte`  | `data-ambient` on `.eq` (A)                                                                          |
| `web/src/cards/Countdown.svelte`   | `data-ambient` on `.countdown` (A)                                                                   |
| `web/src/cards/Timer.svelte`       | `data-ambient` on `.time` (A)                                                                        |

## 4. Verification plan

- Gate: `pnpm --filter @pineda-web/client check` (lint + prettier + svelte-check
    - vitest + build + size-limit).
- On-hardware eyeball list: tint at dusk on the kiosk (against the wallpaper
  _and_ a solid-stage theme), settles on a weather refresh, rule fill on the
  hero clock, `[data-ambient]` freezing eq/flash while idle, nothing regressed
  at lite (rule sits full-width, settles are instant).
- Kiosk deploy reminders: the kiosk caches the bundle in both the Service
  Worker _and_ `~/.cache/chromium/Default/Cache`; see the kiosk-safety
  notes before touching it (one Chromium per GPU, kill -9 if hung).

## 5. Open questions / decisions to revisit

- **`void el.offsetHeight` under lint:** `js.configs.recommended` enables
  `no-unused-expressions`; whether `void <expr>` statements pass it was the
  one check in flight when this session stopped. If it trips, use
  `el.getBoundingClientRect()` or assign to a discarded `_` const (the
  eslint config ignores `_`-prefixed vars).
- **Kiosk motion tier (idea #2, unpicked):** if the kiosk URL doesn't seed
  `?motion=standard`, _everything_ animated in the cards is dark on the Pi
  today — Cycler rolodex fades, clock digit swap-ins, eq bars. One URL param,
  zero code. Worth checking before shipping F, since F is lite-gated by
  design.
- **Tint strength:** constants in `lib/daypart.ts` are guesses from taste;
  tune against the real wallpaper + night twins (D's whole point is that
  tuning is one place).
- **`[data-ambient]` scope:** if future cards add looping animations, they must
  opt in or idle won't pause them — note it wherever card animation is
  documented.

## 6. Session log (2026-10-02)

Exploration only: read `Cycler`, `Flip`, `Card`, `Metric`, `Stage`, `NightClock`,
`Photo`, `Weather`, `ClockFaces`, `Clock`, `NowPlaying`, `Countdown`, `Timer`,
`App`, `Stage`, `tokens.css` (packages/tokens), `tier.svelte.ts`,
`platform.svelte.ts`, `idle.svelte.ts`, `time.svelte.ts`, `cards/types.ts`,
`PHASE_03.md`, web `package.json`/eslint config. One tool call rejected by the
user (a lint-behaviour probe via node) — the question it asked is recorded in
§5. No edits, no commits; `development` was clean before and after.

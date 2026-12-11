# Phase 03 — Web client shell + first layout

Companion notes to the roadmap entry. Covers the weakest-device spike and the
motion-tier budget it produced.

## The weakest-device spike

**Target hardware** (the reason this project exists): a Lenovo Tab M7 / similar
cheap 7-inch Android tablet — ~2 GB RAM, a low-end MediaTek SoC, Android 9–11.
The **browser engine is fine** — Play Store keeps Android System WebView and
Chrome current even on old Android — so modern ES2020, `EventSource`, container
queries, `ResizeObserver`, CSS custom properties, `backdrop-filter` all parse and
run. The constraint is the **GPU and main-thread budget**, not API support.

**What that means for the build:**

| Decision                                                          | Rationale                                                                                                                                  |
| ----------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------ |
| `build.target = "es2020"`                                         | WebView on Android 9 is Chromium ≥ 90 in practice; no legacy transpile needed. Revisit only if a real iOS 12 iPad must be supported.       |
| DOM + CSS for everything                                          | No Canvas/WebGL in Phase 03. Text stays crisp, layout is cheap, and the GPU only composites.                                               |
| `backdrop-filter` is **Rich-tier only**                           | It is the single most expensive common effect on these GPUs. `--card-blur` is `0px` at Standard and Lite.                                  |
| Animations are `transform` / `opacity` only, and CSS-driven       | They run off the main thread. `--dur-*` and `--ease-spring` collapse to near-zero at Lite.                                                 |
| Fonts: full Aileron weights, unsubsetted (~112 KB total, 4 files) | Under budget and simplest. Per-language subsetting of the CJK/Arabic phrase faces is a Phase 10 perf task — those faces aren't loaded yet. |
| JS budget: **≤ 100 KB gzip** on the critical path                 | Current: **~21 KB gzip**. Svelte compiles away; there's plenty of headroom for the card SDK.                                               |

## Motion tiers

`--data-motion` on `<html>`, one of `lite` / `standard` / `rich`. Auto-picked by
`detectMotionTier()` from `navigator.hardwareConcurrency` + `deviceMemory`;
`prefers-reduced-motion` forces `lite` and is a hard floor. A one-frame rAF
benchmark and a user override in settings are **Phase 07** (they belong with the
settings sheet).

| Tier         | Enables                                                                                          |
| ------------ | ------------------------------------------------------------------------------------------------ |
| **lite**     | nothing — instant swaps, solid cards, no blur. `--dur-*` ≈ 0. The default on the 7-inch tablets. |
| **standard** | CSS transitions on cards, the phrase-card language rotation, spring easing                       |
| **rich**     | + `backdrop-filter` blur, and (later) card flips, photo crossfade, bubble physics                |

## Open items carried forward

- **Real-device visual pass.** The build, typecheck and 19 unit tests are green
  and the live API payload matches what the components read, but nothing has
  rendered on an actual 7-inch tablet yet. First task whenever hardware is on
  hand; compare against `PinedaDisplay/smoke_screenshots/`.
- **Lighthouse PWA audit** — run once `web/dist` is served by the core process
  (Phase 09) so it's tested in its real deployment shape.
- **Playwright smoke** against a mock server — deferred; needs browser binaries
  in CI. Unit coverage of the pure logic (format, tier, layout, time, view
  helpers) stands in for now.

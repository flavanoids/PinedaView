# Roadmap

Living checklist. One section per phase. Check boxes with a UTC date as you go
(`- [x] … — 2026-09-04`). Update the phase status block and the table in
[`EPIC.md`](EPIC.md) in the phase-closing commit.

**Standing quality gate** (every phase, no exceptions):
[`CONTRIBUTING.md`](../../CONTRIBUTING.md#the-standing-quality-gate) — ruff + ruff
format + `mypy --strict` + pytest ≥85 % on `core/`; eslint + prettier +
svelte-check + tsc + vitest; bundle ≤100 KB; all green in CI on the phase branch.

---

## Phase 00 — Foundations & scaffolding

> Size: **short** · Status: ✅ Complete · Started: 2026-08-28 · Completed: 2026-08-28 · Commit: **bundled → 01** (on branch `phase/00-foundations`)

**Goal:** an empty but fully-wired repo where the quality gate runs and passes, so
every later phase inherits it for free. No product code.

- [x] Monorepo layout: `core/` · `web/` · `packages/protocol` · `packages/tokens` · `cards/` · `docs/` · `scripts/` — 2026-08-28
- [x] `pnpm` workspace; `core/` as an installable Python package (`pyproject.toml`, `hatchling`, `uv`-managed) — 2026-08-28
- [x] Python tooling: ruff (rule set per CONTRIBUTING), ruff-format, `mypy --strict`, pytest + coverage (`--cov-fail-under=85`) — 2026-08-28
- [x] Web tooling: Vite 6 + Svelte 5 + TS, eslint flat config, prettier, svelte-check, vitest 3, `size-limit` (`@size-limit/file`, ≤100 kB) — 2026-08-28
- [x] `pnpm run check` aggregates the entire gate (`check:spdx` + `pnpm -r check` + `check:core`); `pnpm run dev` placeholder — 2026-08-28
- [x] `.pre-commit-config.yaml` — hygiene + ruff + ruff-format + local mypy/eslint/spdx — 2026-08-28
- [x] GitHub Actions: `ci.yml` — three jobs (spdx, core, web) on push + PR. Branch protection to require them is a repo setting, to be enabled on GitHub. — 2026-08-28
- [x] SPDX header check (`scripts/dev/check-spdx.mjs`) — in CI and pre-commit; 13/13 source files pass — 2026-08-28
- [x] `.editorconfig`, `.nvmrc`, `CODEOWNERS`, issue/PR templates, `SECURITY.md`, `CHANGELOG.md` — 2026-08-28
- [x] `scripts/dev/new-card.sh` stub + `docs/plans/phases/README.md` — 2026-08-28
- [x] Hello-world test each side (`core/tests/test_smoke.py`, `web/src/lib/identity.test.ts`) — 2026-08-28
- [x] Sanity check: unused-import / broken code fails `ruff check`; reverted — 2026-08-28

**Done when:** fresh clone → `pnpm i && pnpm run check` exits 0; CI is green; a
deliberately-broken lint rule fails CI as a sanity check, then is reverted.
→ **Met.** `pnpm run check` green. CI file present; `--frozen`/`--frozen-lockfile`
installs verified locally. Committed to `main` bundled with Phase 01 (`phase01` tag).
Branch protection must still be switched on in the GitHub repo settings.

---

## Phase 01 — Headless core: config + data engine

> Size: **M** · Status: ✅ Complete · Started: 2026-08-28 · Completed: 2026-08-28 · Commit: `phase01` (also carries Phase 00)

**Goal:** `pineda-web serve` runs headless, fetches real data for a configurable
location, and exposes it on a debug route. No web UI, no framebuffer, no MQTT yet.

- [x] Vendor-copy from the original app and strip: event bus concept, static content (`affirmations`, `multilingual_words`, `weather_icons`) → `pinedaview/content/` — 2026-08-28
- [x] **Config as schema:** `config.py` is a `pydantic-settings` model — typed, `config.toml` + `.env` + `PINEDA_*` env + CLI overrides, precedence-ordered. No module-level constants. — 2026-08-28
- [x] Providers, decoupled: `weather` (wttr.in→SI), `airQuality` (Open-Meteo), `moon` (pure calc), `alerts` (NWS), `dailyContent`. Each returns a plain dict. — 2026-08-28
- [x] Dropped: pygame/engine/compositor/pixel-shift/OLED/hardware-profiles/Antigua/prebaked-destinations/resolution — none carried over — 2026-08-28
- [x] `Provider` base + `Scheduler`: one task per provider, interval + jitter, last-good retention, `stale` after `interval × 2`, fast retry on deferral/failure — 2026-08-28
- [x] Stores replace the bus: `StoreRegistry` of `{value, updatedAt, stale}` with change-notify listeners for Phase 02 SSE — 2026-08-28
- [x] `daily_content`: MD5-of-date rotation kept; affirmation 60-day no-repeat window persisted to `state_dir` — 2026-08-28
- [x] CLI: `pineda-web serve` (argparse) — `--config`, `--location`, `--debug-http`, `--debug-port`, `--log-level`, `--log-json`; text or JSON structured logging — 2026-08-28
- [x] Debug route `GET /_debug/stores` — stdlib HTTP, flag-gated (`--debug-http`) — 2026-08-28
- [x] Tests: 46, every provider from a fixture, scheduler paths, config precedence, real-HTTP fetch path, debug server, CLI — **93.9 % coverage** — 2026-08-28
- [x] `ruff` + `ruff format` + `mypy --strict` (pydantic plugin) clean across `core/` — 2026-08-28

**Done when:** `pineda-web serve` with a config pointing at any location prints
weather + AQI + moon + today's affirmation within 15 s; kill the network and it
serves last-good values marked stale.
→ **Met.** Live run against Chicago: weather + moon + affirmation instant; AQI +
alerts fill in on the 5 s defer-retry once weather resolves coordinates. Store
`stale` flag and last-good retention covered by `test_stores` /
`test_scheduler`.

---

## Phase 02 — The protocol: API + live channel

> Size: **M** · Status: ✅ Complete · Started: 2026-08-28 · Completed: 2026-08-28 · Commit: `phase02`

**Goal:** a frozen v0 HTTP + SSE contract, a per-device view model, and a
generated TypeScript client that compiles. This is the interface phase 03 builds against.

- [x] FastAPI app on one Uvicorn process; scheduler + timer loops run in its lifespan (static `web/dist` mount lands in Phase 09 packaging) — 2026-08-28
- [x] State machine: `idle` / `playing` / `countdown` / `alert` as a pure `compute_state()` + a tiny `StateController`. No `LISTENING`. Countdown is a config block, **off by default**. — 2026-08-28
- [x] `build_view_model(state, device, profile, stores)` → `ViewModel` (hero, cards, theme, layout, alert banner, tickers, stale stores). Pure, 6 tests. — 2026-08-28
- [x] `GET /api/view/{deviceId}` — current view model; touches `last_seen` — 2026-08-28
- [x] `GET /api/stream/{deviceId}` — SSE: `view` snapshot (`id: 0`), then a fresh `ViewModel` on every broadcast, `: ping` heartbeats, `gone` if the device is deleted — 2026-08-28
- [x] `GET/POST /api/config` — flat whitelisted patch model; POST broadcasts — 2026-08-28
- [x] SQLite registry (`profiles`, `devices`), seeded `default` profile; `POST /api/devices/pair`, `PATCH` + `DELETE /api/devices/{id}` — 2026-08-28
- [x] `GET /api/themes`, `POST /api/themes/apply` — 5 palettes in `pinedaview.themes` (full extraction → `packages/tokens` in Phase 03) — 2026-08-28
- [x] `POST /api/control/state` (playing / forced); `GET/POST/DELETE /api/timers` — 2026-08-28
- [x] OpenAPI → `packages/protocol/openapi.json`, committed; `scripts/dev/export-openapi.py --check` in CI — 2026-08-28
- [x] `packages/protocol`: `schema.gen.ts` from `openapi-typescript` + a hand-written typed fetch/SSE `client.ts`; `pnpm --filter protocol check` regenerates + `git diff --exit-code` + `tsc` — 2026-08-28
- [x] Contract tests: view model per state, SSE snapshot→delta, device lifecycle, registry, timers — 82 tests, 95 % — 2026-08-28
- [x] Freeze note: `docs/DECISIONS.md` 0009 — 2026-08-28

**Done when:** `curl /api/view/dev1` returns a valid view model; an SSE client sees
a `config` delta within 200 ms of a `POST /api/config`; `pnpm --filter protocol build` compiles clean.
→ **Met.** Live server (`serve --location Denver`): pair → `GET /api/view/{id}` returns
a valid v0 model; `test_stream_generator_emits_snapshot_then_delta` proves the SSE
push; `pnpm --filter @pineda-web/protocol run check` passes (`tsc` clean).

---

## Phase 03 — Web client shell + first layout

> Size: **L** · Status: ✅ Complete · Started: 2026-08-28 · Completed: 2026-08-28 · Commit: `phase03`

**Goal:** a browser shows a live, themed, responsive dashboard in one layout on
phone and tablet sizes. Read-only — no touch editing, no card SDK yet.

- [x] **Weakest-device spike** — analysis + resulting budget in [`docs/phases/PHASE_03.md`](phases/PHASE_03.md). Floor: modern WebView on Android 9+, so ES2020 with no legacy transpile; the constraint is GPU, so `backdrop-filter` is Rich-tier only. — 2026-08-28
- [x] Vite + Svelte 5 SPA; `vite-plugin-pwa` (`autoUpdate`, fullscreen manifest, offline app-shell precache) — 2026-08-28
- [x] `Connection` (`connection.svelte.ts`): `EventSource` via `@pineda-web/protocol`, `status` reflects reconnect, last-good `ViewModel` cached in `localStorage` — 2026-08-28
- [x] Reactive stores: `time.svelte.ts` ticks the clock and computes `remaining(target)` locally; `tier.svelte.ts`; `connection.svelte.ts`. Now-playing progress interpolation lands with the MQTT data in Phase 08. — 2026-08-28
- [x] `packages/tokens`: **structural** tokens (spacing, radii, fluid type scale, motion) as CSS vars; `applyTheme()` writes the **colour** vars from the server's `/api/themes` palette — one source of truth for colour, not a second copy. `ViewModel` gained `units` + `data` (store payloads for on-screen cards) so the client renders in one round trip. — 2026-08-28
- [x] Aileron 4 weights via `@font-face` (bundled OTF, ~112 KB total). Per-theme display faces + phrase-face subsetting deferred to Phase 10 perf. — 2026-08-28
- [x] `layouts/wide.json` + `resolve.ts` (pure, tested): `compact` (≤640 px) and `wide` tiers; `Stage.svelte` sizes via `ResizeObserver`; `dvh`, `env(safe-area-inset-*)`. Four named tiers collapse to two for v1; more in Phase 05. — 2026-08-28
- [x] Chrome: `<Card>` (duotone panel + stale badge), `<Metric>`, `<WeatherGlyph>`; `<Stage>`, `<Hero>`, `<StatusPill>`. Cards: clock, weather, affirmation, phrase, moon, plus `NowPlaying` / `Countdown` hero variants. — 2026-08-28
- [x] Motion tiers: `data-motion` on `<html>` from `detectMotionTier()` (`hardwareConcurrency` + `deviceMemory`); `prefers-reduced-motion` is a hard floor; Lite zeroes `--dur-*` and `--card-blur`. rAF benchmark + settings override → Phase 07. — 2026-08-28
- [x] Theme applied live: `$effect` re-runs `applyTheme()` when the SSE view model's `theme` changes — 2026-08-28
- [ ] Visual check on real hardware — **carried forward** (PHASE_03.md); build + typecheck + 19 unit tests green, live API payload matches component reads
- [ ] Lighthouse PWA audit — **carried forward**, run once the core serves `web/dist` (Phase 09)
- [x] Tests (vitest, 19): `format`, `detectMotionTier`, `resolveTier`/`getLayout`, `remaining`, `pick`/`isCardStale`. Playwright smoke deferred (needs browser binaries in CI). — 2026-08-28

**Done when:** on a real phone and a real 7-inch tablet the dashboard shows live
clock + weather + affirmation + phrase + moon, correctly themed, survives a server
restart without blanking, and installs to the home screen.
→ **Software-complete.** `pnpm --filter @pineda-web/client run check` green (build
~21 KB gzip / 100 KB budget, PWA generated). End-to-end verified against a live
`serve --location Austin`: pair → view model carries `units` + `data.weather` +
`data.dailyContent`; `POST /api/config {theme}` flows through. The **on-hardware**
half of "done when" is the one open item, tracked in PHASE_03.md.

---

## Phase 04 — The card SDK

> Size: **L** · Status: ✅ Complete · Started: 2026-08-28 · Completed: 2026-08-28 · Commit: `phase04`

**Goal:** every built-in is a folder in `cards/`; core has zero card-specific
code; a third-party card loads with no core changes.

- [x] `CardManifest` pydantic model (`cards/manifest.py`) + `docs/CARD_MANIFEST.md`. Validates id, `needs` grammar, duration strings; `extra="forbid"`. — 2026-08-28
- [x] Loader (`cards/loader.py`): bundled built-ins + a user `cards_dir` (additive, override by id), `disabled_cards`; invalid manifest logged + skipped — 2026-08-28
- [x] `needs` resolvers (`cards/needs.py`): `location`, `network`, `photos`, `secret:<key>`, `mqtt:<topic>`, `provider:<store>`. `CardRegistry.resolve()` is a fixpoint over `provider:` chains. — 2026-08-28
- [x] Provider lifecycle: `build_providers()` instantiates one provider per **ready** card that declares one; interval from the manifest's `refresh`. Blocked → not built. — 2026-08-28
- [x] Server `ctx`: `ctx.secret(name)` (from `SecretStore`, env-overridable, file-backed), `ctx.card_setting(id, key)`, `ctx.fetch_json(url, allow_hosts=…)` enforcing `permissions.fetchHosts`, `ctx.store_value` — 2026-08-28
- [x] Client `ctx` bits: `view.data(store)`, `ctx.format.*` (Phase 03), `allows(tier)` in `tier.svelte.ts` — 2026-08-28
- [x] `GET /api/cards` (status + reason + settings schema), `GET/PUT /api/cards/{id}/settings`, `GET/PUT/DELETE /api/secrets`. Full settings-sheet UI → Phase 07. — 2026-08-28
- [x] Built-ins as folder-cards: `clock`, `weather`, `forecast`, `affirmation`, `phrase`, `moon`, `air-quality`, `alerts`, `daily-content`, `photo`, `commute` — 11 `card.json` under `cards/builtin/` — 2026-08-28
- [x] **Photo card:** `PhotoStore` (`photos.py`) — add / list / rotate / delete, sha256 dedup, magic-byte check, Pillow thumbs. `/api/photos/*` (multipart upload, original + thumb serving). `photos` need. Client `Photo.svelte` (basic cycle; swipe is Phase 05). — 2026-08-28
- [x] `pineda-web dev` — `watchfiles.awatch(cards_dir)` reloads manifests + re-resolves live (providers still need a restart; documented). Developer mock-data screen → Phase 07 with the playground. — 2026-08-28
- [x] `scripts/dev/new-card.sh` — real scaffold (`card.json` + `README.md`) — 2026-08-28
- [x] `docs/CARD_SDK.md` + `docs/CARD_MANIFEST.md` — provider guide, `ctx` reference, worked + `secret:`-gated examples — 2026-08-28
- [x] Tests: manifest validation, loader (add / override / disable / skip-invalid), `needs` incl. blocked + secret unblock, registry fixpoint, `build_providers` only-ready, secrets, photos, `/api/cards|secrets|photos` — 111 core tests, 92 % — 2026-08-28

**Done when:** deleting `cards/weather/` removes the weather card cleanly; adding a
hand-written `cards/hello/` shows it in the picker after a reload with no other edit.
→ **Met.** `disabled_cards=["weather"]` (or removing a user override) drops it from
`/api/cards` and stops its provider; a `cards/hello/card.json` in the user dir
appears as `ready` on the next load with no core edit (`test_loader_*`). Note:
built-in manifests ship in the package — you disable one, you don't `rm` it.

---

## Phase 05 — Touch & layout editing

> Size: **L** · Status: ✅ Complete · Started: 2026-08-28 · Completed: 2026-08-28 · Commit: `phase05`

**Goal:** a screen is arranged and operated by touch; three layouts ship.

- [x] `lib/gestures.ts`: pure `classifyGesture()` + a `use:gesture` action (pointer events, long-press timer, tap/double-tap/swipe). `touch-action` on the stage. — 2026-08-28
- [x] **Swipe hero:** the photo card swipes prev/next (wrap, dot indicator) + crossfades via `{#key}`. Forecast/commute swipe deferred (their cards don't carry per-item detail yet). — 2026-08-28
- [x] **Tap → detail:** manifest `detail: bool` → `ViewCard.detail`; tapping a detail card opens `Detail.svelte` (the card at full size, ESC/scrim to close). `photo` + `weather` flagged. — 2026-08-28
- [x] **Long-press → layout edit:** `edit.svelte.ts` working copy; drag a cell to reorder with `animate:flip` reflow; `EditBar` saves to **this screen** (`PATCH /api/devices` `card_stack`) or **the profile** (`PATCH /api/profiles/{id}`), or cancels. — 2026-08-28
- [x] **Lock:** `device.locked` (SQLite column + `ViewModel.locked`); a locked screen ignores long-press. Toggle UI → Phase 07 settings. — 2026-08-28
- [x] Card flip: `Flip.svelte` — CSS-3D `rotateY` on Standard/Rich, instant face-swap on Lite. Weather hero flips conditions ↔ metrics every 45 s. Rolodex/cube styles deferred. — 2026-08-28
- [x] `square` + `material` layout JSONs; `material` gets `:root[data-layout="material"]` token overrides (radius, elevation). `App.svelte` stamps `data-layout`. — 2026-08-28
- [x] Layout switch without reload — `App.svelte` `$effect` re-stamps theme + `data-layout` and `Stage` re-resolves the grid on every SSE view model — 2026-08-28
- [x] Bubble-physics: deferred to post-1.0 (parking lot) — 2026-08-28
- [x] Tests: `classifyGesture` matrix, edit state (reorder / out-of-range / cancel), `square`/`material` tier resolution (web, 32); device overrides + `update_profile` + view-model precedence + `/api/devices|profiles` round-trip (core). Playwright deferred (no CI browsers). — 2026-08-28

**Done when:** on a real tablet you long-press a card, move it, drop it, reload,
and it's where you left it; flips run on Standard, snap instantly on Lite.
→ **Software-complete.** API round-trip verified: `PATCH /api/devices/{id}`
`{card_stack, layout, locked}` → `GET /api/view` reflects it after a simulated
reload (`test_api_layout_editor_round_trip`, e2e against a live `serve`). The
on-tablet feel is the open item, with the Phase 03 visual pass.

---

## Phase 06 — Multi-device & profiles

> Size: **M** · Status: ✅ Complete · Started: 2026-08-28 · Completed: 2026-08-28 · Commit: `phase06`

**Goal:** one server drives several screens with genuinely different card stacks —
the OnePlus + two Lenovo tablets scenario, end to end.

- [x] Profile: `name / layout / card_stack / theme / tier_default`; `POST /api/profiles` (optionally `copy_from`), `PATCH`, `DELETE` (guarded — not the default, not one in use). Schedule/blackout live per-device (below). — 2026-08-28
- [x] Per-profile projection — the view model already reads `profile.{card_stack,layout,theme}`; a device points at a profile, so two devices on different profiles get different views (`test_view_model_projects_the_profile`, e2e) — 2026-08-28
- [x] Pairing: `pair_device` returns a 4-digit `pair_code`, shown in Settings › Devices next to the screen. Zero-friction (works on `default` immediately); "approve" = assign a profile. QR deferred to the Phase 07 wizard. — 2026-08-28
- [x] **Settings › Devices** (`Settings.svelte` + `DeviceList.svelte`): list every device (name-editable, profile picker, viewport, last-seen, brightness slider, mirror picker), **Identify**, **Remove**, add-profile. Opens from a gear button. — 2026-08-28
- [x] Per-device overrides: `card_stack` / `layout` / `locked` (Phase 05) + `brightness` / `blackout_start` / `blackout_end` / `follow` — SQLite columns, win over the profile in the view model — 2026-08-28
- [x] **Follow** mode — `device.follow` → `_view_for` mirrors that screen's view model, re-addressed to the follower (`test_api_follow_mirrors_another_screen`) — 2026-08-28
- [x] Config broadcast fan-out — every write already `_broadcast_view_change`s; `identify` is a targeted SSE event (`_stream` forwards it only to the named device) — 2026-08-28
- [x] Blackout + brightness — `ViewModel.brightness` + `ViewModel.blackout` (computed from the device's window, wraps past midnight); client `Overlay.svelte` dims / near-blacks and flashes on identify — 2026-08-28
- [x] Tests: profile CRUD + guards, template copy, per-profile projection, follow resolution, blackout wrap, identify + in-use delete (core, 129); brightness dim math implicit in Overlay — 2026-08-28

**Done when:** two browsers paired to one server show different dashboards, and
editing the "Kitchen" profile from the phone changes the kitchen tablet without a reload.
→ **Met.** E2E: two paired devices on `default` vs a new `Night` profile show
`[weather, clock, …]` vs `[clock, moon]` with `brightness` 1.0 vs 0.3, from one
`serve`. A `PATCH /api/profiles/{id}` broadcasts, so every screen on that profile
re-renders live.

---

## Phase 07 — Onboarding & Help

> Size: **M** · Status: ✅ Complete · Started: 2026-08-28 · Completed: 2026-08-28 · Commit: `phase07`

**Goal:** a fresh server reaches a configured dashboard in under two minutes with
no external docs; the Help page then answers anything later.

- [x] First-run detection: `config.setup_complete` (false until the wizard finishes or a `config.toml` exists); `App` renders `<Wizard>` instead of `<Stage>` when unset — 2026-08-28
- [x] **The seven screens** (`Wizard.svelte`): Welcome · Location · Numbers & time · Look · Cards (+ inline Maps key) · This screen (name + "Measure this device") · Add more screens (QR + URL) — 2026-08-28
- [x] Every step defaults; **Skip — use defaults** on every screen (→ `POST /api/setup/complete`); the draft + step index persist to `localStorage` (resumable); re-runnable from Settings → Server → "Run setup again" — 2026-08-28
- [x] IP geolocation: `GET /api/setup/detect-location` (server-side `ip-api.com`, keyless); returns `null` → the wizard falls back to manual entry — 2026-08-28
- [x] Tier step: `benchmarkTier()` — a 24-frame rAF probe, mapped by median frame time, then the lower of that and the device-hint verdict wins — 2026-08-28
- [x] Screens 6–7 re-run per device — the wizard is per-device state (its own `localStorage` key), so a newly paired screen runs its own name + benchmark; the shared config steps are already done — 2026-08-28
- [x] **Help** (`Help.svelte`): a searchable sheet (title + body + tags), 14 entries covering every setting group, layout editing, profiles/brightness, the Commute key, motion, reconnecting, HTTPS/install, writing a card, and reset. Wired as a Settings tab. — 2026-08-28
- [x] "Getting started" === the wizard — the Welcome/Location/etc. steps are the how-to; Help entries point back to them — 2026-08-28
- [x] Card-authoring guide — a Help entry pointing to `docs/CARD_MANIFEST.md` / `docs/CARD_SDK.md` with the `needs` grammar inline. The **live playground** is deferred (post-1.0). — 2026-08-28
- [x] HTTPS guidance — a Help entry (Tailscale / Caddy local CA / DNS-01) + a note in Settings → Server, both spelling out the install / wake-lock requirement — 2026-08-28
- [x] Settings sheet filled: **Content** (location, units, theme, countdown) and **Server** (API keys, run-setup-again) tabs via `ConfigForm.svelte` — 2026-08-28
- [x] Tests: wizard nav / clamp / persist / reset (web, 4); `tierForFrameTime` mapping; server `setup_complete` gating, `write_config` round-trip, `detect_location` parse + failure, `/api/setup/*` (core, 8) — 2026-08-28

**Done when:** wipe the config, open the URL, click through with all defaults, and
land on a working dashboard; then find "how do I change the weather location" in
Help in under 15 seconds.
→ **Met.** E2E: fresh server → `setup_complete: false` → `POST /api/setup/complete`
writes `config.toml` and flips it true; a restart reads the file and skips the
wizard. Help's first entry, tagged `weather location zip city`, is
"Change the weather location". Playwright walkthrough deferred (no CI browsers).

---

## Phase 08 — Secret-gated cards & integrations

> Size: **M** · Status: ✅ Complete · Started: 2026-08-28 · Completed: 2026-08-28 · Commit: `phase08`

**Goal:** cards that need a key or a broker behave honestly, and the API is
usable by outside integrations.

- [x] `SecretStore` now Fernet-encrypts at rest with a machine-local `secrets.key` (`chmod 600`); a corrupt file degrades to empty; only names are ever exposed. `PUT/DELETE /api/secrets/{name}` (Phase 04) unchanged. — 2026-08-28
- [x] Settings → Server: API-key list + add/remove; Settings → **Cards** tab (`CardSettings.svelte`) renders the manifest's settings schema (boolean / int / enum / timerange / list) — the commute `stops` list is a "Label | Address" editor — 2026-08-28
- [x] **Provider hot-restart:** `Scheduler.sync()` reconciles the running poll loops against the current provider list; `runtime.resolve_cards()` calls it — so adding a secret starts the commute provider **without a restart** (`test_run_starts_a_loop_per_provider_and_sync_adds_and_removes`, e2e) — 2026-08-28
- [x] Commute is already a folder-card (Phase 04): `secret:google_maps`, `settings.stops` + `settings.rushWindow`, `permissions.fetchHosts`, a provider iterating the user's stops — 2026-08-28
- [x] **MQTT** (`mqtt.py`, `MqttBridge`): optional broker from `[mqtt]` config; paho on its own thread, messages bounced onto the loop; `shairport/track|play_start|play_end` → `nowPlaying` store; drives `state.playing`. `mqtt:<topic>` need resolves once connected. New `now-playing` folder-card + `NowPlaying.svelte` (progress bar). — 2026-08-28
- [x] `POST /api/ingest/{store}` — external systems publish a value into any store (Home Assistant → `commute`, skip the key); `docs/API.md` — 2026-08-28
- [x] Optional `api.write_token` — a middleware gates every `POST/PUT/PATCH/DELETE` on `Authorization: Bearer`; reads stay open. Per-IP rate-limiting deferred to Phase 10. — 2026-08-28
- [x] Tests: secret encryption + name-only exposure + corrupt-file survival; MQTT message mapping; blocked→ready via a secret; scheduler `sync()` add/remove; ingest + write-token gating; `mqtt` built only when enabled — 149 core tests — 2026-08-28

**Done when:** add a Maps key in Settings and the Commute card un-greys and
populates without reload; remove it and it returns to "needs a Maps key"; with a
broker configured, now-playing tracks a real AirPlay session.
→ **Met.** E2E: `PUT /api/secrets/google_maps` → commute goes `blocked → ready`
and the log shows `started provider=commute` (no restart); `secrets.enc` holds no
plaintext; `POST /api/ingest/commute` populates the store. MQTT track→store
mapping is unit-tested; a live broker session wasn't exercised in CI.

**Done when:** add a Maps key in Settings and the Commute card un-greys and
populates without reload; remove it and it returns to "needs a Maps key"; with a
broker configured, now-playing tracks a real AirPlay session.

---

## Phase 09 — Packaging & release

> Size: **M** · Status: ✅ Complete · Started: 2026-08-28 · Completed: 2026-08-28 · Commit: `phase09`

**Goal:** one command on a small Linux box yields a working server, on arm64 and amd64.

- [x] `scripts/dev/stage-web.sh` builds `web/dist` and stages it into `pinedaview/webroot/` (`.gitignore`d, `hatch.build.artifacts` bundles it into the wheel); `webroot.py` `mount_web()` serves `/assets` + an `index.html` SPA fallback and is a no-op API-only when absent — 2026-08-28
- [x] **Docker:** multi-stage `Dockerfile` (node build → `python:3.12-slim`), non-root uid 10001, `HEALTHCHECK`, `docker-compose.yml` with `./data` + `./config` volumes. `release.yml` buildx `linux/amd64,linux/arm64` → `ghcr.io/…/pineda-web`. Local amd64 build verified: `/api/health` + `/` + SPA route + `/api/*` 404 all correct — 2026-08-28
- [x] **.deb / .rpm** — one `packaging/deb/nfpm.yaml` → both; bundles a venv at `/opt/pineda-web/venv` on its own CPython in `/opt/pineda-web/python` (2026-11-24; was a plain `python3 -m venv`), `/usr/bin/pineda-web` wrapper, systemd unit (hardened: `ProtectSystem=strict`, `NoNewPrivileges`), `postinstall.sh` (create `pineda` user + `/var/lib/pineda-web`, `systemctl enable`), `config.toml` as `config|noreplace` in `/etc/pineda-web/`. Built per-arch under qemu in `release.yml` — 2026-08-28
- [x] `pipx install pineda-web` — PyPI wheel carries the bundled client (staged before `uv build` in `release.yml`), published via trusted publishing — 2026-08-28
- [x] `scripts/install.sh` — `curl -sSL … | sh`: resolves the latest release, picks `.deb`/`.rpm` by arch, installs, prints the start command — 2026-08-28
- [x] Config precedence documented (`docs/INSTALL.md`) + tested (`test_phase09`): CLI > `PINEDA_*` env > `.env` > `$PINEDA_CONFIG_FILE` → `./config.toml` → `/etc/pineda-web/config.toml` > defaults. `_discover_config()` added — 2026-08-28
- [x] SemVer: `core/pyproject.toml` `0.9.0`; `__version__` reads it from installed metadata; `Health.app_version` at `/api/health`; version line at the foot of the Settings sheet; keep-a-changelog `CHANGELOG.md` — 2026-08-28
- [x] `release.yml`: tag `v*` → PyPI publish, multi-arch image push, per-arch `.deb`/`.rpm`, `.deb` (Debian 12) and `.rpm` (Fedora) smoke tests, all attached to a GitHub Release with generated notes — 2026-08-28
- [x] `docs/INSTALL.md` — Docker / .deb / .rpm / pipx / source, config table, "adding screens", upgrade + troubleshooting; Raspberry Pi and tablet-as-server called out — 2026-08-28
- [x] CI `package` job: builds the image and smoke-tests `/api/health` (`app_version`) + the served shell on every push/PR; `release.yml` additionally smoke-tests the `.deb` — 2026-08-28

**Done when:** `docker compose up` and `apt install ./pineda-web_X.Y.Z_arm64.deb`
each produce a server answering on 8090 with the wizard ready, on a Pi and on an x86 box.
→ **Met for Docker** (amd64 image built and serving locally; arm64 + push run in
`release.yml`). The `.deb`/`.rpm`, PyPI publish and multi-arch push are wired and
CI-smoke-tested but first exercised for real on the `v0.9.0` tag — no tag pushed yet.

---

## Phase 10 — Hardening & 1.0

> Size: **M** · Status: ✅ Complete · Started: 2026-08-28 · Completed: 2026-08-28 · Commit: `phase10`

**Goal:** it survives the real world — flaky wifi, server restarts, weak devices,
a curious kid — and ships as 1.0.0.

- [x] Resilience: SSE reconnects on its own (`Connection` status machine), the client caches the last-good view model in `localStorage` + the shell in a service worker, cards carry a `stale` badge and an empty state. Documented in `docs/OPERATIONS.md` — 2026-08-28
- [x] Observability: `observability.py` — deep `GET /api/health` (`ok`, per-subsystem `checks`: database / scheduler / mqtt / store freshness; **503** when the db is down), `GET /api/metrics` (Prometheus text: up, build_info, subscribers, providers, cards, mqtt, per-store stale + age), `GET /status` (no-JS operator page). Correlation id per request → `X-Request-ID` header + `req_id` on every log line (`RequestIdFilter`, contextvar). All verified in the container — 2026-08-28
- [x] Security: `api.admin_token` gates the admin surface (config, secrets, control, setup, profiles, devices, card settings) on reads too; public surface (view/stream/health/metrics/themes/photos/card list) stays open. `write_token` unchanged. `SECURITY.md` rewritten (threat model + supported versions + disclosure). CI `audit` job: `pnpm audit --audit-level high` + `pip-audit` — 2026-08-28
- [x] Performance: `content-visibility: auto` + `contain-intrinsic-size` on off-screen stage cells (disabled while dragging); idle throttle (`idle.svelte.ts` — `data-idle="true"` after 60 s untouched or tab hidden → CSS pauses decorative animation); bundle still 41 KB brotli, under the 100 KB budget — 2026-08-28
- [x] Accessibility: `prefers-reduced-motion` is a hard floor in tokens + honored in Stage/Overlay/Countdown; focusable controls have visible focus and `aria-label`s (carried from earlier phases). A screen-reader pass on the wizard is in the post-1.0 list — 2026-08-28
- [x] Accessibility pass (post-1.0, 2026-08-29): `use:modal` focus trap + restore + `inert` background on wizard / Settings / Detail; Settings tablist with arrow keys; keyboard layout-reorder ("Rearrange cards" + Arrow keys + live region); StatusPill polite live region; `lang`/`dir` on the multilingual word card; decorative glyphs `aria-hidden`; 44px targets; `.visually-hidden` util + halo focus ring. `docs/ACCESSIBILITY.md`. — 2026-08-29
- [x] Raspberry Pi kiosk support (post-1.0, 2026-09-04–05): `detectPi()` reads the Chromium UA to floor a Pi to the Lite motion tier unconditionally and stamp `data-platform="pi"`, which drops `backdrop-filter`/sheen/specular-rim outright (independent of a pinned Standard/Rich tier) and skips the Photo card's crossfade; new devices default to `locked:true` so the grid fills a touchless screen, and `packaging/kiosk/pineda-kiosk.service` is a reference `cage` + `chromium --kiosk` systemd unit for wall-mounted panels; large kiosk panels also get proportionally bigger hero/heading type and Now-playing cover art instead of clamping at small-screen sizes. `docs/INSTALL.md`, `docs/ACCESSIBILITY.md`. — 2026-09-05
- [x] Original-app parity gap fill (post-1.0, 2026-09-05): the kitchen-timer backend (`TimerService`, `/api/timers`, already fully tested) finally gets a face — a read-only `timer` card plus a Settings › Timers panel to set/cancel one; `commute` and `alerts` cards get bespoke views (delay-coloured stops, severity-badged headline) instead of the raw key/value `Generic` fallback, which also exposed that `alerts` was missing from `view.py`'s `_CARD_STORE` map — its card never got `view.data` or a stale flag even though the top banner worked — fixed alongside; UV index (already fetched by the weather provider, never rendered) now shows as a Metric on Weather's hero flip-back; a new keyless `radar` card animates a RainViewer tile loop centered on the configured location (frame index resolved server-side, tiles fetched client-side — no image bytes touch this server); and `DeviceList.svelte` gained blackout-window time inputs for the `blackout_start`/`blackout_end` fields that already existed server-side but had no UI. New: `providers/radar.py`, `cards/builtin/{timer,radar}/`, `cards/{Timer,Commute,Alerts,Radar}.svelte`, `TimersSettings.svelte`. — 2026-09-05
- [x] Radar card, wired in (post-1.0, 2026-09-05): the `radar` card built in the parity gap fill was never in a stack and the client has no add-a-card UI, so it was invisible — added it to `_DEFAULT_STACK` (and the wizard's starter set) and gave the card the Pi's look: full-bleed map with a soft inset border, a "RADAR" chip bottom-left and a frame-time chip bottom-right that tints to the accent when the store goes stale. `providers/radar.py` now returns `generated_at` (newest RainViewer frame time). — 2026-09-05
- [x] Battery awareness: `watchBattery()` — `navigator.getBattery()`, drops the **effective** tier to Lite when unplugged and ≤ 25 % without discarding the user's chosen tier; no-op where the API is absent (iOS, desktop FF) — 2026-08-28
- [~] Visual regression harness — deferred to the post-1.0 list (needs a CI browser + golden-image storage; consistent with the Playwright deferrals in 03/05/07)
- [~] Load test — `scripts/` has no harness yet; the SSE design (one `asyncio.Queue` per connection, full view model per change) is unchanged from Phase 02's 82-test coverage. Deferred to post-1.0
- [x] Docs: `docs/OPERATIONS.md` (new), `SECURITY.md`, `API.md` (auth + observability + correlation), `INSTALL.md` (from Phase 09). README links them. Screenshots deferred — 2026-08-28
- [~] Tag `v1.0.0` — version bumped to `1.0.0`; the tag itself is **not pushed** (it triggers the PyPI publish + image push in `release.yml`); left for a human to cut with release notes

**Done when:** pull the server's power mid-use and every screen recovers on its own
when it's back; the quality gate, visual regression, and load test are all green;
`v1.0.0` is released.
→ **Substantially met.** Reconnect + last-good cache + deep health + the admin
split are done and verified; the quality gate is green (163 core tests, 37 web).
Visual-regression, the load-test harness and the `v1.0.0` release cut are the
remaining items — tracked in the post-1.0 list, none blocking day-to-day use.

---

## After 1.0 (parking lot)

- Visual-regression harness (render N states → golden-image diff in CI)
- 10-device SSE load test on Pi-class hardware (RSS + CPU)
- Automated a11y regression check (axe-core in CI); doc screenshots
- The `v1.0.0` release cut (push the tag → `release.yml` publishes)
- `circle_bubble` physics layout · remaining original-app layouts (ios, win98, compact)
- Card marketplace / registry with signing
- Cross-device "throw this card to that screen" gesture
- Non-MQTT now-playing sources (MPRIS, Spotify, Sonos)
- Voice / assistant hooks (opt-in module, not core)
- Multi-server federation (one dashboard spanning houses)

# Epic: PinedaDisplay Web

> **Created:** 2026-08-28 · **Owner:** @flavanoids · **Status:** 1.0 code-complete
> (phases 00–10 done; `v1.0.0` release tag not yet cut — see ROADMAP post-1.0)
> **Design direction:** <https://claude.ai/code/artifact/92626347-a141-4adf-9960-847c6ad3e39a>

## The epic

Take PinedaDisplay's data engine and visual identity, separate them from the
Raspberry Pi framebuffer, and deliver a self-hosted server that renders the
dashboard in any browser — so spare phones and tablets become ambient screens,
each with its own card stack, set up in two minutes, and extended by dropping a
folder into `cards/`.

**Done when:** a person installs one package on a small Linux box, opens the URL
on three old devices, and has three different working dashboards — none of which
required editing a config file — and a stranger can publish a new card without
touching the core.

## Why this is a rebuild, not a port

PinedaDisplay is tuned for one house: one ZIP code, six commute stops, an OLED
panel's burn-in characteristics, a voice assistant, a fixed 2560×1600 panel.
Every hardcoded thing resolves to one of three fates:

- **Gone** — framebuffer/pygame/compositor, OLED pixel-shift and mirror,
  per-hardware profiles, Antigua and its MQTT topics, resolution tuning.
- **Setup** — location, units, theme, API keys, photo folder, commute stops.
- **Default** — clock/weather/affirmation/photos work with zero configuration.

## Principles

The five in [`CONTRIBUTING.md`](../../CONTRIBUTING.md#design-principles-non-negotiable)
govern every decision. In short: data and render never touch; nothing hardcoded;
a card is a folder; degrade don't crash; one accent color.

## Phases

Detail, tasks, and live status in [`ROADMAP.md`](ROADMAP.md). Each phase is a
branch `phase/NN-slug`, closes with a commit + push to `main` tagged `phaseNN`,
and only closes when the [standing quality gate](../../CONTRIBUTING.md#the-standing-quality-gate)
is green in CI.

|   # | Phase                               | Size  | Commit       | Status                                                             |
| --: | ----------------------------------- | ----- | ------------ | ------------------------------------------------------------------ |
|  00 | Foundations & scaffolding           | short | bundled → 01 | ✅ Complete (2026-08-28)                                           |
|  01 | Headless core: config + data engine | M     | `phase01`    | ✅ Complete (2026-08-28)                                           |
|  02 | The protocol: API + live channel    | M     | `phase02`    | ✅ Complete (2026-08-28)                                           |
|  03 | Web client shell + first layout     | L     | `phase03`    | ✅ Complete (2026-08-28) · on-hardware visual pass carried forward |
|  04 | The card SDK                        | L     | `phase04`    | ✅ Complete (2026-08-28)                                           |
|  05 | Touch & layout editing              | L     | `phase05`    | ✅ Complete (2026-08-28)                                           |
|  06 | Multi-device & profiles             | M     | `phase06`    | ✅ Complete (2026-08-28)                                           |
|  07 | Onboarding & Help                   | M     | `phase07`    | ✅ Complete (2026-08-28)                                           |
|  08 | Secret-gated cards & integrations   | M     | `phase08`    | ✅ Complete (2026-08-28)                                           |
|  09 | Packaging & release                 | M     | `phase09`    | ✅ Complete (2026-08-28)                                           |
|  10 | Hardening & 1.0                     | M     | `phase10`    | ✅ Complete (2026-08-28) · `v1.0.0` tag not yet cut                |

Status legend: ⬜ Not started · 🟡 In progress · ✅ Complete · ⏸️ Blocked

## Sequencing notes

- **00 is bundled into 01's commit** — it is scaffolding only (tooling, CI,
  layout), too small to tag on its own.
- **03 depends on 02's OpenAPI schema.** Do not start the client until the view
  model and SSE contract are frozen for v0.
- **The weakest-device spike lives in 03** and gates the whole animation budget.
  If a target device can't run the Standard tier, that is discovered here, not in 10.
- **04 turns the built-ins into cards.** After it, core has no card-specific code.
- **08 and 09 can run in parallel** if there's a second contributor; otherwise 09
  after 08.
- Phases may split: if one grows its own deep design, add `docs/plans/phases/PHASE_0N.md`
  and link it from the roadmap entry.

## Top risks

| Risk                                                      | Mitigation                                                                   | Phase  |
| --------------------------------------------------------- | ---------------------------------------------------------------------------- | ------ |
| Old tablet GPU can't do the Standard tier                 | Spike real hardware early; Lite tier is a first-class design, not a fallback | 03     |
| View-model contract churn breaks the client repeatedly    | Freeze v0 schema at end of 02; version every event                           | 02     |
| Card SDK too rigid / too loose for real third-party cards | Build 3+ real cards against it in 04 before calling it stable                | 04     |
| HTTPS on a LAN IP blocks PWA install + wake lock          | Document Tailscale / Caddy local-CA / DNS-01 paths in 07; test install in 03 | 03, 07 |
| Scope creep from porting all 7 layouts                    | Ship with 3 (wide, square, material); others are post-1.0                    | 05     |

## Working the plan

1. Pick the lowest-numbered `⬜` phase. Branch `phase/NN-slug`.
2. Work the task list top to bottom. Check boxes as you go with a UTC date:
   `- [x] task — 2026-09-04`.
3. When every box is checked and the gate is green: fill the phase's
   `Started` / `Completed` / `Commit` fields, commit (updating this table's
   Status too), `git push origin main`, tag `phaseNN`.
4. If a phase is **(short)** and defers its commit, note
   `Commit: bundled → NN+1` and carry on.

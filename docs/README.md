<!-- SPDX-License-Identifier: Apache-2.0 -->

# Docs

**Using it**

- [INSTALL.md](INSTALL.md): the installer, every install method, uninstalling,
  configuration, screens, kiosk, calendar, upgrades
- [OPERATIONS.md](OPERATIONS.md): health, metrics, logs, the kiosk in
  production, split-host control, standby/failover, the auto-updater
- [NOW_PLAYING.md](NOW_PLAYING.md): the AirPlay → MQTT now-playing pipeline
- [ACCESSIBILITY.md](ACCESSIBILITY.md): keyboard, contrast, motion tiers

**Building on it**

- [API.md](API.md): HTTP + SSE endpoints (schema:
  [`packages/protocol/openapi.json`](../packages/protocol/openapi.json))
- [MCP.md](MCP.md): the display as an MCP server
- [CARD_SDK.md](CARD_SDK.md) · [CARD_MANIFEST.md](CARD_MANIFEST.md): writing
  cards

**Why it is the way it is**

- [DECISIONS.md](DECISIONS.md): architecture decision records, newest first
- [plans/](plans/): the original epic, roadmap, phase specs and design plans
  (history; kept for context)

Repo layout: [`scripts/README.md`](../scripts/README.md) ·
[`packaging/README.md`](../packaging/README.md) ·
[`core/README.md`](../core/README.md) · [`web/README.md`](../web/README.md).

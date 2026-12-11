# pineda-web (core)

The headless server: config, data providers, state machine, view model, HTTP +
SSE API. Serves the built `web/` client as static files — one process, no nginx.

```bash
uv sync

# run the API server (data engine + HTTP + SSE, one process)
uv run pineda-web serve --location "Chicago"

curl -s localhost:8090/api/health
curl -s localhost:8090/api/display | python -m json.tool   # its settings
curl -s localhost:8090/api/view | python -m json.tool      # what it shows
curl -sN localhost:8090/api/stream                         # live view model

# config: copy config.example.toml → config.toml, or use PINEDA_* env vars
uv run pineda-web serve --config config.toml

# the gate
uv run ruff check . && uv run ruff format --check . && uv run mypy . && uv run pytest
```

Stores behind the view model: `weather` · `airQuality` · `alerts` · `moon` ·
`dailyContent` · `commute` · `radar` · `indoorClimate` · `calendar` · `onThisDay` ·
`trafficCams` · `nowPlaying` (via MQTT) · `photos` · `timers` · `sun` · `musicVideos` · `glance`
(the Photo Clock's glance line, core `glance.py`). Each holds
`{value, updatedAt, stale}`; a provider keeps its last good value and the store
flags it stale after two missed refreshes. Outside systems can also publish
arbitrary store payloads via `POST /api/ingest/{store}`.

Where the HTTP side lives: `api.py` builds the app (lifespan, middleware,
which routers it includes); `routes/<area>.py` holds one area's endpoints and
models (photos, display, control, calendar, ...), with what they share in
`routes/deps.py`; the self-contained phone pages (menu, upload, pairing) are
plain HTML/CSS/JS files in `pages/`, inlined into one response at import.

The API is the v0 wire contract — schema in
[`../packages/protocol/openapi.json`](../packages/protocol/openapi.json),
regenerate with `uv run --project . python ../scripts/dev/export-openapi.py`.

## Module map

`src/pinedaview/` is deliberately flat. Installed hosts run modules by name
(`python -m pinedaview.video_mirror`, the `pineda-airplay-bridge` entry point),
and the updater copies these files over an installed venv, so a module keeps
its name once it ships. Group new code by the areas below, and give each
module a docstring whose first line says what it is for.

| Area                      | Modules                                                                                                                                                                                                          |
| ------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| **Process & config**      | `cli` (entry point) · `service` (runs the server) · `runtime` (the live object graph) · `config` (typed settings) · `setup` (first-run wizard) · `logging_config` · `observability` (health, metrics, `/status`) |
| **HTTP surface**          | `api` (HTTP + SSE routes) · `broadcast` (SSE fan-out) · `webroot` (serves the built client) · `mcp_server` (`/mcp`, see docs/MCP.md)                                                                             |
| **Screens & view model**  | `registry` (devices + profiles, SQLite) · `state` · `view` (the view model) · `now_showing` · `takeover` (full-screen takeovers) · `themes` · `sun` · `wallpaper`                                                |
| **Data**                  | `stores` · `providers/` (one per data source + `scheduler`) · `cards/` (card SDK: manifests, needs, loader, `builtin/`) · `content/` (vendored text)                                                             |
| **Household features**    | `alarms` · `timers` · `recipes` · `household` · `glance` (Photo Clock glance line) · `photos` · `image_proxy`                                                                                                    |
| **Media**                 | `music_videos` · `backfill` (`pineda-web map-music-videos`) · `video_mirror` (runs on the kiosk) · `mqtt` · `airplay_bridge` (runs on the kiosk) · `cameras`                                                     |
| **Connections & secrets** | `connect` (Settings › Connect) · `connections` · `secrets` · `google_oauth` · `caldav_client` · `calendar_links`                                                                                                 |
| **Phone pages**           | `menu_page` (the phone menu) · `connect_page` · `upload_page`                                                                                                                                                    |
| **Kiosk & fleet**         | `control` (restart / turn the kiosk) · `system` (load, disk, temperature) · `updates` (update status) · `standby` · `voice_fallback`                                                                             |

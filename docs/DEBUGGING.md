# Debugging

Every way to see what the server and the screens are doing: whether each
one is on by default, what it costs, and how to turn it on or off. The rule
behind the defaults is that a healthy house writes almost nothing and sends
almost nothing. What's always on is cheap and answers "is it working?".
Anything heavier is off until you're looking, and comes back off afterwards.

| Tool                                              | Where                                    | Default                                 | Cost when on                               | Switch                                            |
| ------------------------------------------------- | ---------------------------------------- | --------------------------------------- | ------------------------------------------ | ------------------------------------------------- |
| [Server log](#server-log)                         | `journalctl -u pineda-web`               | INFO                                    | a line per notable event                   | `PINEDA_LOG_LEVEL`, `--log-level`                 |
| [Access log](#access-log)                         | same                                     | errors and writes; routine reads hidden | a line per request                         | `PINEDA_LOG_LEVEL=DEBUG` shows every request      |
| [Request IDs](#request-ids)                       | `X-Request-ID`, `req_id` in logs         | on                                      | nothing                                    | —                                                 |
| [Health, metrics, status](#health-metrics-status) | `/api/health`, `/api/metrics`, `/status` | on, answered on request                 | nothing until asked                        | —                                                 |
| [Stores](#stores)                                 | `GET /api/debug/stores`                  | on, answered on request                 | nothing until asked                        | —                                                 |
| [Motion reports](#motion-reports)                 | `GET /api/now-showing/motion`            | first few after a load, then anomalies  | one small POST per report                  | `?diag=all` / `anomalies` / `off` on the screen   |
| [Kiosk screenshots](#kiosk-screenshots)           | `GET /api/control/snapshot`, grim        | on, taken on request                    | ~0.3 s of Pi CPU per capture               | —                                                 |
| [MCP audit](#mcp-audit)                           | `/var/lib/pineda-web/mcp_audit.db`       | on                                      | a row per tool call, 30 days kept          | —                                                 |
| [Browser debugger (CDP)](#browser-debugger-cdp)   | Chromium on the kiosk                    | **off**                                 | a debug port; Playwright attached slows it | a flag in the kiosk's `ExecStart`, then remove it |

## Server log

`journalctl -u pineda-web --since "-1 hour"` (always bound a journal query on
the kiosk: see [OPERATIONS.md](OPERATIONS.md#debugging-on-the-kiosk-device)).

- **Level:** `INFO` by default. `PINEDA_LOG_LEVEL=DEBUG` (or
  `--log-level DEBUG`, or `log_level = "DEBUG"` in `config.toml`) adds the
  modules' debug lines (glance, music videos, stores, the scheduler, photos,
  updates), every access line and httpx's request lines. Set it back
  afterwards: at DEBUG a kiosk alone writes several lines a second.
- **Format:** plain text; `log_json = true` (`PINEDA_LOG_JSON=true`,
  `--log-json`) for JSON, one object per line, with `req_id` when there is one.
- **Bounded:** the journal size is capped by `journald.conf.d/pineda.conf`
  (see [OPERATIONS.md](OPERATIONS.md#preventing-log--journal-overflow)).

## Access log

uvicorn logs each request. At INFO, `logging_config.AccessLogFilter` leaves
out the routine ones when they succeed (2xx or 304), because a kiosk makes
several a second at times and they say nothing:

- health probes: `GET /api/health`;
- the app shell and its files: `/`, `/sw.js`, `/assets/*`, the PWA files
  (but not the entry bundle, `/assets/index-*.js`: fetched once per screen
  load, it's how to tell a screen loaded a new build);
- what screens show: photos (`/api/photos/{name}` and its `display`, `subject`, `mask`, `thumb`,
  `motion` versions), the music
  clips and their list (`/api/music-videos…`), the album cover, camera
  stills, takeover images;
- polls: `GET /api/system/update`, `GET /api/now-showing…`;
- screens reporting: `POST /api/now-showing`, `…/look`, `…/motion`,
  `PUT /api/display/viewport`.

Everything else is logged, and so is any of these when it fails. The list is
`_ROUTINE` in `core/src/pinedaview/logging_config.py`. At DEBUG the filter
isn't installed.

## Request IDs

Every response carries `X-Request-ID`, and every log line written while
handling it carries the same `req_id`. Send your own `X-Request-ID` to follow
one call through the server's log. MCP calls also carry a W3C `traceparent`,
kept in the MCP audit.

## Health, metrics, status

- `GET /api/health`: version, providers, cards, per-subsystem checks; 503
  when the database is down. The kiosks, the standby's witness and Gatus poll
  it.
- `GET /api/metrics`: Prometheus text.
- `/status`: a page for a person, no JavaScript.
- `GET /api/system`: the server's and the kiosk Pi's load, memory,
  temperature and uptime.

## Stores

`GET /api/debug/stores`: what every store holds right now (weather, now
playing, the glance line…), as the screens get it. Use it when a card shows
something unexpected, to tell whether the data or the card is wrong.

## Motion reports

A kiosk can't have a debugger attached without slowing it (see below), so it
times its own animations and reports them to `POST /api/now-showing/motion`.
The server keeps the last 200 (in memory, gone on restart). Read them with
`GET /api/now-showing/motion` (`?device_id=` for one screen).

```bash
curl -s http://127.0.0.1:8090/api/now-showing/motion | python3 -c 'import json,sys
for m in json.load(sys.stdin): print(m["at"][11:19], m["what"], m["fps"], m["p50"], m["p95"], m["worst"], m["detail"])'
```

**What's sent, and when** (`web/src/lib/diagnostics.ts`). Each kind is sent
for the first few times after a screen loads (enough to check a deploy), then
only when it's an anomaly:

| `what`           | From                                                                         | First after a load | Anomaly                                                    |
| ---------------- | ---------------------------------------------------------------------------- | ------------------ | ---------------------------------------------------------- |
| `melt`           | the Photo Clock's minute turn                                                | 5                  | under 40 fps                                               |
| `idle`, `redraw` | after a melt: 30 frames with nothing drawn, and with the still glass redrawn | 3 pairs            | — (never sent after)                                       |
| `clips`          | the music display, per 30 s                                                  | 4                  | the dropped-frame guard trips                              |
| `clock-video`    | the Photo Clock's video, every 10 min: frames, and `dropped=` in `detail`    | —                  | it stopped, and why (see [CLOCK_VIDEO.md](CLOCK_VIDEO.md)) |
| `game`           | a NES game, per 30 s of play                                                 | 4                  | under 55 fps                                               |

The screen's `?diag=` launch flag changes this, and the screen remembers it
(like `?pi=`): `?diag=all` sends every report, `?diag=off` sends none,
`?diag=anomalies` goes back to the default. Anomalies are logged at INFO
(`motion melt on 3f862842: 21.0 fps …`), the rest only at DEBUG.

**Reading a melt.** `fps`, `p50`, `p95`, `worst` are over the frames of one
turn (`p50` 16.7 ms is the screen's 60 Hz pace). `detail` holds:

- `1:20>1:21`: the turn;
- `gates`, `share`: how many figures changed and how much of the glass they
  cover;
- `worst@N`: which frame was the slowest;
- `ahead`, or `bake=Nms`: whether the shape was baked ahead or at the turn;
- `scale`: the resolution the pouring figures were shaded at (it drops to 0.5
  after two slow melts);
- `flow=Nms` or `no`: whether the strokes travelled along a flow, and how
  long the worker took over it;
- `tier`, `W×H`: the screen's motion tier and the glass's size.

`idle` and `redraw` are what the screen can do at all: if `idle` isn't near
60, the slowness isn't the melt's.

**Reading clips.** `frames` is how many frames both players decoded in the
window, `fps` that per second; `detail` has `dropped=N/M (P%)`, the mode,
the dissolve's length (0 when cutting), whether the guard has switched to
cuts, and the tier.

**Reading a game.** `fps`, `p50`, `p95`, `worst` are over the frame gaps
while it's playing (not paused or counting in); `detail` has the game, the
canvas and its on-screen size, and `slow=` frames over 25 ms. The first
report after a load includes the resume's one long frame.

**After a deploy, check the screen is on the new code first.** The kiosk's
service worker and HTTP cache keep the old bundle across restarts: clear them
as [OPERATIONS.md](OPERATIONS.md#clearing-the-kiosks-cache-after-a-web-client-deploy)
says, then confirm the kiosk fetched the new `index-*.js`
(`journalctl -u pineda-web --since "-2 min" | grep <kiosk IP> | grep index-`).
Reports from before that are of the old code.

## Kiosk screenshots

What the kiosk shows right now, without a second browser: `GET
/api/control/snapshot` (a small JPEG, shared by phones asking within a few
seconds) or `scripts/ops/screenshot-kiosk.sh <kiosk> out.png` (full size). Both
use grim on the kiosk. A restart from the menu saves one first, in
`/var/lib/pineda-web/diagnostics/` (the last 10). See
[OPERATIONS.md](OPERATIONS.md#visual-troubleshooting-with-grim-screenshots).

## MCP audit

Every MCP tool call (from Antigua and other agents) is a row in
`/var/lib/pineda-web/mcp_audit.db`: when, which client, the tool, how long it
took, and the caller's `traceparent`. Kept 30 days.

## Browser debugger (CDP)

Off, and it should stay off except while measuring something the motion
reports can't show (long tasks, layout, paint). Turning it on means adding
`--remote-debugging-port=9222` to Chromium in the kiosk's `ExecStart`,
reaching it with `ssh -L 9223:127.0.0.1:9222 <kiosk>`, and attaching
Playwright with `connect_over_cdp`. A client attached to the port slows the
kiosk, so take the flag out again afterwards. The full recipe and its
pitfalls are in [OPERATIONS.md](OPERATIONS.md#turning-the-kiosks-screen).
Never start a second or headless Chromium on the kiosk: it shares the one
GPU with the screen.

## Off on purpose

- DEBUG logging, `?diag=all` and the CDP port: on only while looking.
- The `debug_http` / `debug_port` settings were never wired to anything and
  were removed; a `config.toml` that still sets them is fine (unknown keys
  are ignored).

<!-- SPDX-License-Identifier: Apache-2.0 -->

# Running it in production

There is no screen on the server, so it tells you how it's doing three ways.

## `/status` — a page for a human

`http://<host>:8090/status` — a no-JS page: version, uptime, each health check,
and every data store with its freshness. Bookmark it.

## `GET /api/health` — a check for a machine

```json
{
    "ok": true,
    "status": "ok",
    "app_version": "1.0.0",
    "uptime_s": 4210.6,
    "providers": ["weather", "moon", "..."],
    "subscribers": 3,
    "cards_ready": 9,
    "cards_total": 12,
    "checks": {
        "database": "ok",
        "scheduler": "ok",
        "mqtt": "connected",
        "stores": "8/9 fresh",
        "stale_stores": "airQuality"
    }
}
```

Returns **503** when a check the server genuinely needs fails (the database). A
stale provider or a disconnected optional broker is reported in `checks` but
stays `200` / `ok: true`. This is the Docker `HEALTHCHECK` and what a load
balancer or `systemd` watchdog should poll.

If the MQTT broker rejects the connection outright (wrong password, not
authorized, a banned client id) rather than being merely unreachable, `mqtt`
names it: `"configured, not connected (Not authorized)"`. A plain `"configured,
not connected"` with no parenthetical means the TCP connect itself never
completed — check the host/port and any firewall between the two boxes.

## `GET /api/metrics` — Prometheus

Standard text exposition. Useful series:

| Metric                                      |                                      |
| ------------------------------------------- | ------------------------------------ |
| `pineda_up`                                 | always `1` while responding          |
| `pineda_build_info{version=}`               | release                              |
| `pineda_sse_subscribers`                    | connected screens                    |
| `pineda_providers_running`                  | scheduler poll loops                 |
| `pineda_cards_ready` / `pineda_cards_total` |                                      |
| `pineda_mqtt_connected`                     | 0/1 (only if a broker is configured) |
| `pineda_store_stale{store=}`                | 0/1 per store                        |
| `pineda_store_age_seconds{store=}`          | seconds since last good value        |

Scrape config:

```yaml
scrape_configs:
    - job_name: pineda-web
      static_configs: [{ targets: ["pineda.local:8090"] }]
```

## Logging & Diagnostics Strategy

Every diagnostic in one place, with its default, its cost and its switch:
[DEBUGGING.md](DEBUGGING.md).

PinedaView follows an **efficient, modular, and bounded** logging and diagnostic strategy designed to prevent filesystem and journal overflow on both the host server and edge kiosk screens, while ensuring rich verbosity when troubleshooting.

### Logs & Structured Output

- **Terminal & Services**: Plain text for interactive debugging; pass `--log-json` (or `PINEDA_LOG_JSON=true`) for machine-readable JSON in production systemd and Docker environments.
- **Request Tracing**: Every inbound request receives a correlation ID—returned in the `X-Request-ID` response header and stamped as `req_id` on every log record produced during that turn. Send your own `X-Request-ID` to trace a request across hosts.
- **Cross-Service MCP Traces**: MCP tool calls from Antigua (or other agents) include a W3C `traceparent` (in `_meta`). These are recorded in `/var/lib/pineda-web/mcp_audit.db` alongside execution latency (`ms`), tool name, and client identity, linking voice assistant turns directly to display actions.

```bash
journalctl -u pineda-web -f          # .deb / .rpm
docker logs -f pineda-web            # Docker
```

### Preventing Log & Journal Overflow

Wall-mounted screens and automated pollers generate continuous traffic. PinedaView uses active protections to avoid disk and journal bloat:

1. **Access Log Polling Noise Suppression**:
   Kiosk devices poll `/api/health` every 5 seconds (~17,280 requests/day per screen), and fetch photos, clips and the app's files several times a second at times. In default `INFO` logging, these routine requests are left out of the `uvicorn.access` log when they succeed (the list is in [DEBUGGING.md](DEBUGGING.md#access-log)). Every failure, and every other request (writes, `/api/control/...`, `/mcp/`), is still logged. Set `PINEDA_LOG_LEVEL=DEBUG` when you need every access line.
2. **Systemd Journal Sizing**:
   Bound journal growth on both server host and kiosk by configuring `/etc/systemd/journald.conf.d/pineda.conf`:
    ```ini
    [Journal]
    SystemMaxUse=500M
    RuntimeMaxUse=100M
    ```
3. **Audit Database Retention**:
   The MCP audit database (`/var/lib/pineda-web/mcp_audit.db`) maintains a rolling 30-day window (`DELETE FROM calls WHERE ts < ...`), keeping SQLite write volume small via WAL mode and batched asynchronous background commits.

## Visual Troubleshooting with Grim Screenshots

When troubleshooting a wall-mounted screen, text logs alone rarely reveal if a display has frozen, suffered WebGL context loss, rendered a blank white screen, or hit a CSS animation glitch.

PinedaView uses [grim](https://github.com/emersion/grim) on Wayland (`cage`) for safe, lightweight screen captures.

### Why Grim (Single-GPU Kiosk Safety)

On resource-constrained hardware like a Raspberry Pi, **never** use headless browser automation (Puppeteer, Playwright, or `chromium --headless`) against a live kiosk. Spawning a second Chromium process or extra GPU context contends for the single shared GPU and will freeze or crash the live compositor.

`grim` asks the `cage` compositor directly to copy its already-composited output buffer over the `wlr-screencopy` protocol:

- **Zero browser overhead**: No second browser process or DOM tree.
- **Lightweight**: Fast (~0.3s Pi CPU time for a compressed buffer copy).
- **Safe**: Non-intrusive to the running Chromium session.

### Using Grim Screenshots for Troubleshooting

1. **On-Demand Developer Capture (CLI)**:
   Grab a full-resolution PNG of what the kiosk is currently displaying:

    ```bash
    scripts/ops/screenshot-kiosk.sh kiosk kiosk.png
    ```

    Requires `grim` installed on the kiosk device (`sudo apt install grim`).

2. **Remote Phone Menu / API**:
   The phone menu (`/menu`) and `GET /api/control/snapshot` endpoint run `pineda-snapshot` over the dedicated SSH control key via `packaging/kiosk/pineda-control-wrapper.sh`, thumbnailing the frame on the server to a lightweight ~60 KB JPEG.

3. **Pre-Restart & Crash Visual Post-Mortem**:
   Before executing a display restart (`POST /api/control/restart-display`) or system reboot (`POST /api/control/restart-system`), the server automatically captures a pre-restart diagnostic snapshot into `/var/lib/pineda-web/diagnostics/kiosk-restart-<timestamp>.jpg`.
    - Preserves what was on the screen immediately before the restart occurred (e.g., error banners, frozen clocks, or blank renderers).
    - Automatically maintains a bounded FIFO ring buffer (maximum 10 snapshots, ~1 MB total), ensuring visual post-mortems are available without filling disk space.

## Debugging on the kiosk device

The kiosk box (a Raspberry Pi in the common case) is resource-constrained on
purpose — see "Running the server on a different box" below for why. Two
rules for anything run there over SSH while chasing a problem, both learned
the hard way:

- **Bound every log query.** `journalctl` with no `--since`/`-n` walks the
  _entire_ journal — on a box with days of history this can run for many
  minutes, burning real CPU on hardware you're specifically trying to keep
  light, exactly while you're trying to measure whether it's under load.
  Always pass `--since "-1 hour"` (or similar) or `-n 200`. If you do start
  an unbounded one anyway (or chain several in one shell script — killing
  the first child leaves the rest of the script running and starts the
  next), track down and kill the whole script's PID, not just the `journalctl`
  child, and confirm with `ps aux | grep journalctl` that nothing's still
  running before trusting any load measurement you take afterward.
- **Never run a second Chromium/headless-browser process** against a
  single-GPU kiosk — see "Screenshotting a kiosk" above.

## Keeping kiosk CPU load down

Two things quietly cost real CPU on a kiosk box for no benefit, both already
fixed in `packaging/kiosk/pineda-kiosk.service` — worth knowing about so a future
edit doesn't undo them:

- **`/usr/bin/chromium` is a wrapper, not the binary**, on Debian/Raspberry
  Pi OS (`file /usr/bin/chromium` shows it's a shell script). It
  unconditionally injects `--force-renderer-accessibility` (rebuilds the
  full accessibility tree on every layout change — continuous cost, no
  screen reader ever attached to a kiosk) and auto-loads whatever's in
  `/usr/share/chromium/extensions` plus the profile's installed extensions
  (ad blockers etc. — dead weight against one trusted local URL). The unit
  invokes `/usr/lib/chromium/chromium` directly instead, passing the useful
  flags the wrapper would have added (`--enable-gpu-rasterization`,
  `--use-angle=gles`) explicitly plus `--disable-extensions`. Confirm it stuck: `ps aux | grep
force-renderer-accessibility` should find nothing.
- **No `--disable-dev-shm-usage`**, even though the wrapper adds it. It moves
  Chromium's shared memory (decoded images, raster tiles) from `/dev/shm`
  (RAM) to `/tmp`, and on Raspberry Pi OS `/tmp` is on the SD card, not a
  tmpfs. On the kiosk Pi that was ~6 MB/s of renderer writes, mostly photo
  decodes. That I/O competes with Antigua and wears out the card. Removing the flag
  took total SD writes from ~1.9 MB/s to ~0.4 MB/s (2026-09-23). The flag is
  meant for Docker's 64 MB `/dev/shm`; a Pi's is ~900 MB. Check with
  `df -h /dev/shm`: Chromium should be using tens of MB there.
- **A desktop session under the kiosk.** Raspberry Pi OS's display manager
  logs in to the labwc desktop at boot unless it's disabled (INSTALL.md,
  "Wall-mounted / touchless kiosk"; DECISIONS 0053). Nobody sees it under cage,
  but on the kiosk Pi its taskbar had grown to 664 MB and filled swap in under
  six days. Check with `pgrep -fa 'labwc|wf-panel'`: there should be nothing,
  and `ls /run/user/$UID/wayland-*` should show only cage's `wayland-0`.
- **A redundant local `pineda-web.service`** left running on a kiosk device
  after moving the server elsewhere (see "Running the server on a different
  box" below) polls every provider into stores nobody reads, for nothing.

## Kiosk cursor suppression

Wall-mounted dashboards and touch kiosks must never display an idle or wandering
mouse arrow, hand pointer, or text caret. PinedaView enforces this at multiple
layers on the Raspberry Pi:

- **Application-Level CSS:** When running on a Pi (`data-platform="pi"` stamped on
  `<html>`), `:root[data-platform="pi"]:not([data-preview]) *` forces `cursor: none !important`
  across all DOM elements and pseudo-elements. Under Wayland, when the focused fullscreen
  surface sets an empty/null cursor, Chromium instructs the compositor (`cage`) to unmap
  the cursor buffer, hiding the pointer across the entire display even during touch
  interactions or mouse movement.
- **Immediate First-Paint Stamping:** An inline script in `web/index.html` inspects
  `location.search` (`?pi=1`), `localStorage` (`pineda.platformPi`), or the User-Agent
  synchronously before HTML/CSS rendering starts, preventing any initial flicker of a
  cursor during cold boots.
- **Reference Kiosk Unit:** `packaging/kiosk/pineda-kiosk.service` seeds this explicitly via
  `http://<hostname>.local:8090/?pi=1`.
- **Compositor Blank Theme (Optional Safeguard):** In the rare event that an attached
  hardware driver causes Cage to display a default pointer before Chromium initializes,
  Cage respects standard Xcursor themes. Setting a transparent cursor theme (e.g. in
  `~/.icons/default/index.theme`) ensures Wayland renders transparent pixels even on
  unhandled compositor layers.

Cards cost CPU too, and one card can dominate. Measured on the kiosk Pi (Pi 4,
2 GB, also running Antigua's audio satellite) on 2026-09-23:

| Kiosk card stack                                                         | Chromium CPU (steady state) | 1-min load avg |
| ------------------------------------------------------------------------ | --------------------------- | -------------- |
| All cards, incl. radar + video                                           | ~52% of one core            | up to ~6.7     |
| Radar + video removed                                                    | ~16% of one core            | ~0.8           |
| Radar back as a still image + storm tracks, no `--disable-dev-shm-usage` | ~21% of one core            | ~0.8           |
| Current stack, 2026-10-14 (kiosk up 1 h 47 m)                            | ~10% of one core            | ~0.3           |

Memory on the same sample (PSS, so shared pages count once): Chromium + cage
≈ 620 MB of the Pi's 1.8 GB, ~150 MB of it the dashboard's renderer; 940 MB
available, 67 MB of swap in use, no swapping in or out. The page's own JS is
~235 kB uncompressed, a rounding error next to that, which is why the bundle
budget is a tripwire rather than a target (CONTRIBUTING.md). Measure memory
with `awk '/^Pss:/' /proc/<pid>/smaps_rollup` over the same PIDs; repeat a day
after a kiosk restart to see whether the renderer grows.

- **Radar** was ~70% of the kiosk's CPU on its own: it steps a frame every
  130 ms with a 160 ms opacity cross-fade, so it never goes idle, and every
  frame is a tile mosaic laid out at 300% of the card. It's **off the kiosk**
  (0023). It has since been rebuilt as a still image with NEXRAD storm-track
  arrows and no loop (DECISIONS 0024).
- **Video** (YouTube) already cost ~nothing on a Pi — `allowOnPi: false`
  keeps it from ever mounting there — but it's out of every stack for now.
  The card's code stays in the repo.

The display's cards change with `PATCH /api/display` (`card_stack`).
Confirm with a screenshot.

To measure a change: diff `utime+stime` (fields 14+15 of `/proc/<pid>/stat`)
summed over the `chromium`/`cage` PIDs across 90–120 s. That's long enough to
cover a full card-rotation cycle, and it doesn't add a second browser.

Diagnosing load on the device itself: `cat /proc/loadavg` is a _smoothed_
metric (~1-minute decay) — it lags a recent burst of activity (a restart, a
redeploy, your own SSH commands) by a couple of minutes, so check `ps aux
--sort=-%cpu` for the instantaneous picture rather than trusting a
still-elevated load average right after doing something. See "Debugging on
the kiosk device" above for the #1 way to _add_ CPU load while investigating.

## Resilience

- The client caches the last-good view model in `localStorage` and the app shell
  in a service worker — a screen keeps showing the last state through a server
  restart or a wifi drop, and the SSE stream reconnects on its own.
- Cards carry a **stale** badge when their data is old and a designed **empty**
  state when there's nothing yet; a provider failure greys a card in the picker,
  it never blanks the screen.
- Pull the server's power mid-use: when it's back, every screen reconnects and
  repopulates with no interaction.

## Updates (git-based install)

A box that runs pineda-web from a git checkout (not the .deb/.rpm/Docker
image) updates itself with `pineda-update` (DECISIONS 0039):

- `pineda-update-check.timer` looks for a new `main` every 5 minutes and only
  reports it; `pineda-update.timer` installs at 03:30, and **Install** in the
  menu runs the same thing at once. `journalctl -u pineda-update` has the log.
- An install fetches, rebuilds the web client, copies `pinedaview` into the
  venv, raises its packages to at least `core/uv.lock` with uv (never lowers
  one; rembg's `depth` extra only where rembg is installed; yt-dlp always
  latest), restarts and health-checks. A failure at any step puts back the
  previous code, web build and packages (`ERR_BUILD_FAILED`,
  `ERR_DEPS_FAILED`, `ERR_HEALTHCHECK_TIMEOUT`).
- The installed runner, `/usr/local/bin/pineda-update`, replaces itself with
  the repo's `scripts/ops/pineda-update.sh` whenever they differ. Install it by
  hand only once, on a new box (top of `packaging/server/pineda-update.service`).
- Then the [standby and kiosk](#standby-server) listed in
  `/etc/pineda-web/followers` are brought to the same commit.

## Keeping it on the LAN

pineda-web is a LAN appliance. It must be reachable from the LAN (and wg0),
able to fetch its data from the internet, and **never reachable from outside
the LAN**. No tunnel ingress, port-forward or reverse proxy may point at it.
Most of the API has no auth (see [SECURITY.md](../SECURITY.md)), so a public
route hands out photos, the calendar, the config backup and write access.

`pineda-web-guard.service` enforces this with its own nftables table,
`inet pineda_web_guard` (`/etc/pineda-web/guard.nft`, from
`packaging/server/pineda-web-guard.nft`). The .deb/.rpm installs and enables it.

- **Inbound:** `:8090` accepts loopback, `wg0` and private source addresses
  (10/8, 172.16/12, 192.168/16, fe80::/10, fc00::/7). Anything else, such as a
  router port-forward or a public IPv6 address, is dropped and logged with the
  prefix `pineda-web-guard:`.
- **Tunnels:** a tunnel reaches the app over loopback, the same way the kiosk
  and Antigua do, so the inbound rule can't tell them apart. The guard
  rejects connections to `:8090` from any process in a tunnel unit's cgroup
  instead. A drop-in (`packaging/server/cloudflared-pineda-web-guard.conf` →
  `/etc/systemd/system/cloudflared.service.d/pineda-web-guard.conf`) has
  systemd add cloudflared's cgroup to the `@tunnel_units` set each time it
  starts. Whatever the tunnel's ingress says, a request for the dashboard
  gets a 502. Add the same drop-in to any other tunnel or proxy unit
  (ngrok, a Tailscale Funnel proxy, nginx with a public listener).
- **Outbound:** fetching weather, news, calendars and so on is unaffected.
  Only the output rule for tunnel cgroups names `:8090`.
- **Docker:** published container ports go through DNAT and the forward
  chain, not `input`, so the guard doesn't cover the Docker install. Publish
  on the LAN address only (`-p <lan-ip>:8090:8090`) and keep tunnels off it.

Check it:

```sh
sudo nft list table inet pineda_web_guard           # rules, counters, tunnel cgroups
journalctl -k | grep pineda-web-guard               # blocked non-LAN hits
# a process in a tunnel's cgroup must get 000, your shell 200:
sudo systemd-run --quiet -p NFTSet=cgroup:inet:pineda_web_guard:tunnel_units \
    --wait --pipe curl -s -o /dev/null -w '%{http_code}\n' http://127.0.0.1:8090/api/health
```

A server installed from a wheel or package built before the guard existed
doesn't have it. Copy the three `packaging/` files into place by hand
(`guard.nft` → `/etc/pineda-web/`, the `.service` →
`/etc/systemd/system/`, the cloudflared drop-in →
`/etc/systemd/system/cloudflared.service.d/pineda-web-guard.conf`), then
`systemctl daemon-reload && systemctl enable --now pineda-web-guard`.

If the port isn't 8090, change it in `guard.nft` and run
`systemctl reload pineda-web-guard`. A reload empties `@tunnel_units`, and
the unit re-adds a running cloudflared. Restart any other tunnel unit after a
reload.

## Paired browsers

With `[api] pairing = true`, only browsers that were connected once can open
anything (`pinedaview.pairing`, DECISIONS 0048). A phone that opens `/menu`
lands on `/pair`, taps **Show a code on the screen**, and types the six digits
the display shows for 3 minutes. Scanning the QR in the corner of the photos
pairs it in one step. Paired browsers are listed, and removed, on the menu's
**Device** page.

- **The kiosk must reach the server over a trusted network.** Loopback and
  `[api] trusted_networks` skip pairing. On the split-host setup that means
  the kiosk's failover proxy points at the WireGuard addresses, not the LAN
  ones (`PINEDA_PRIMARY=10.77.0.1:8090`, `PINEDA_STANDBY=10.77.0.3:8090` in
  `pineda-failover.service`), and both servers set
  `trusted_networks = ["10.77.0.0/24"]`, plus `public_url` (each server's own
  LAN address) so the QR doesn't name a tunnel address phones can't reach. Set this _before_ turning pairing on,
  or the screen shows the pairing page.
- **State** is `<state_dir>/browsers.json` (`600`): the QR's secret and each
  browser's SHA-256, name and dates. The standby sync copies it. Delete it to
  disconnect every browser and change the QR.
- **The standby is a different address**, so a phone paired on the primary is
  a stranger there. During a failover the QR names the standby, and scanning
  it pairs there too.
- **Health checks** should use `/api/health`, which stays open; `/` now
  redirects strangers to `/pair`.
- A cleared browser, a private tab, or an iPhone home-screen app (its own
  cookie jar) needs pairing again.

### HTTPS for phones

The kiosk's traffic is already encrypted (WireGuard). For phones, put a
reverse proxy with a real certificate on the primary and name it in
`public_url`:

```caddyfile
display.example.net {
	tls /etc/caddy/certs/wildcard.crt /etc/caddy/certs/wildcard.key
	header Strict-Transport-Security "max-age=31536000"
	reverse_proxy 127.0.0.1:8090 192.168.1.21:8090 {   # primary, then standby
		lb_policy first
		lb_try_duration 5s
		fail_duration 20s
	}
}
```

```toml
[api]
public_url = "https://display.example.net"
```

- **The name must resolve to the LAN address** for phones: a DNS-only public
  record pointing at the private IP (a certificate from DNS-01 needs no open
  port), and/or a local DNS override.
- **An `https://` `public_url` sends plain-http page loads there** (307), so a
  bookmarked `http://…:8090/menu` or an old QR still lands on https. API calls
  aren't redirected; the kiosk and loopback never are.
- **Cookies are `Secure`** whenever the request came over https (the scheme
  uvicorn takes from the proxy on loopback, or `X-Forwarded-Proto` on the
  standby the proxy fails over to).
- **Who the proxy is speaking for:** uvicorn trusts `X-Forwarded-For` from
  `127.0.0.1` only, so a phone behind the proxy is still a phone. If a
  loopback request carries forwarding headers uvicorn didn't unwrap, the gate
  won't count it as loopback either.
- **Browsers paired over plain http** are a different origin from the https
  name and pair again once.
- Leave the standby's `public_url` on plain http: if the primary box is down,
  so is the proxy, and phones need an address that still answers.

## Running the server on a different box than the kiosk

The server and the screen don't have to be the same machine — see
[INSTALL.md](INSTALL.md), "One server renders the dashboard; every screen is
just a browser pointed at it." This is worth doing when the kiosk device is
resource-constrained (a Raspberry Pi also running AirPlay/shairport-sync and
other appliance duties) and a bigger always-on box is available on the same
LAN: install `pineda-web` there instead, point the kiosk's Chromium URL at
it, and the Pi goes back to only running the kiosk browser and whatever
device-local services it needs.

To move an existing install:

1. Install `pineda-web` on the new host (any method from INSTALL.md).
2. Stop the server on the kiosk device, then copy its state directory
   (photos, `pineda.db`, `secrets.key`/`secrets.enc`, `card_settings.json`,
   `affirmation_history.json`) to the new host's state dir, owned by
   whichever account runs the service there.
3. Point `[mqtt].host` in the new host's config at the kiosk device's IP if
   an MQTT broker (e.g. for Now-playing) still lives there — nothing about
   moving the _server_ moves the broker or shairport-sync.
4. Update the kiosk unit ([`pineda-kiosk.service`](../packaging/kiosk/pineda-kiosk.service))
   to point `ExecStart`'s Chromium URL, and `ExecStartPre`'s health-check
   curl, at the new host's LAN address instead of `localhost`/its own IP.
   Drop `After=`/`Wants=pineda-web.service` from `[Unit]` — there's no local
   unit to order against anymore.
5. Stop and disable `pineda-web.service` on the kiosk device:
   `sudo systemctl disable --now pineda-web.service`, then confirm with
   `systemctl is-enabled pineda-web.service` (expect `disabled`). **This step
   is easy to do the migration without and forget** — the kiosk works fine
   either way since its Chromium never points at the local instance, so
   nothing visibly breaks. The leftover process just sits there polling
   every provider (weather, radar, commute, …) into a store nobody reads,
   burning CPU/RAM/network calls for nothing on the box you moved the server
   _off of_ to relieve. Don't rely on remembering to check for it later —
   do this step as part of the same migration, not as a follow-up.

Use a static LAN IP or a hostname both boxes can already resolve for every
cross-host reference — don't assume mDNS (`*.local`) works between them; test
`ping <name>.local` from each side first.

### Verifying which host you're actually redeploying

Once split-host, "the server" is not necessarily the box you're SSH'd into —
a kiosk device can keep an old, disabled-but-still-installed local
`pineda-web` around (see step 5 above) that responds on `localhost:8090` and
looks exactly like a working server if you don't check further. Before
rebuilding/redeploying, confirm which host the kiosk's Chromium is actually
pointed at — don't assume it's the box you're already on:

```bash
ssh <kiosk-host> 'ps aux | grep -- "-- /usr/lib/chromium\|-- /usr/bin/chromium"'
# the URL in that ExecStart / process argv is the real target
```

Rebuilding and reinstalling on the wrong host produces no error at all — the
service restarts cleanly, health checks stay green, and the kiosk simply
never shows the change. After deploying, always verify the _served_ asset
hash changed before touching the kiosk:

```bash
curl -s http://<server-host>:8090/ | grep -o 'assets/index-[A-Za-z0-9_-]*\.\(js\|css\)'
```

### Turning the kiosk's screen

The kiosk's direction (wide, tall, or either flipped over) is kept on the
kiosk itself, in `~/.config/pineda/rotation`, and set with
`PUT /api/control/rotation` (the phone menu's Turned row, or the voice
assistant's `screen_turn` MCP tool). It needs two pieces on the kiosk:

```bash
sudo install -m 755 packaging/kiosk/pineda-control-wrapper.sh /usr/local/bin/pineda-control-wrapper.sh
sudo install -m 755 packaging/kiosk/pineda-kiosk-launch.sh /usr/local/bin/pineda-kiosk-launch
```

and `pineda-kiosk-launch` ahead of Chromium in the unit's (or its drop-in's)
`ExecStart`: `cage -- /usr/local/bin/pineda-kiosk-launch /usr/lib/chromium/chromium ...`.
cage resets the output on every start; the launcher puts the saved
direction back with `wlr-randr` before the browser opens.

When a Pi kiosk changes between wide and tall it fades out and reloads, so
the Photo Clock and the cards lay out afresh. A turn within the same shape
(a flip) needs no reload.

On a Raspberry Pi 4 the display hardware can only flip 180°, so a 90° turn
is done by the GPU on every frame. Measured 2026-10-26 on a Pi 4 driving a
2048×1280 panel (Photo Clock, 3 min each, rAF timing over Chromium's
DevTools port):

| Setup                                              | Photo swipe              | Still  |
| -------------------------------------------------- | ------------------------ | ------ |
| Wide, liquid glass                                 | ~39 fps, 17% slow frames | 60 fps |
| Tall, liquid glass                                 | ~32 fps, 52% slow frames | 60 fps |
| Tall, flat glass                                   | ~31 fps                  | 60 fps |
| Tall, fade instead of swipe                        | ~21 fps                  | 60 fps |
| Tall, only the new photo sliding (tried, reverted) | ~29 fps                  | 60 fps |

So the gap is the turn itself, not the glass or how many layers move.

To measure again: add `--remote-debugging-port=9222` to Chromium in the
kiosk's `ExecStart` (it listens on the kiosk's 127.0.0.1 only), reach it
with `ssh -L 9223:127.0.0.1:9222 <kiosk>`, attach with Playwright's
`connect_over_cdp`, and record `requestAnimationFrame` gaps plus
`longtask` entries. Take the flag out again afterwards. Restart the kiosk
once and let it come up before restarting again: a Chromium still shutting
down can hold `systemctl restart` for the full 90 s stop timeout, with the
screen black throughout.

### Clearing the kiosk's cache after a web-client deploy

A new `web/dist` build needs the kiosk's Chromium to actually fetch it.
Two _separate_ caches can each independently keep serving the old bundle,
and clearing only one of them looks like the deploy silently didn't work:

```bash
ssh <kiosk-host> '
  sudo systemctl stop pineda-kiosk.service
  rm -rf ~/.config/chromium/Default/"Service Worker" \
         ~/.cache/chromium/Default/Cache \
         ~/.cache/chromium/Default/"Code Cache"
  sudo systemctl start pineda-kiosk.service
'
```

**With failover (two upstreams in the kiosk's nginx), wait for the primary
first.** Restarting `pineda-web` on the primary makes nginx mark it down for
`fail_timeout` (10 s) and send everything to the backup. A kiosk that reloads
in that window gets the _backup's_ bundle, which may be older, and its service
worker then keeps serving that bundle across further restarts. The data and
SSE stream come from the primary again, so the screen looks live but lacks
the new UI. Before clearing the kiosk's caches, wait until the kiosk sees the
primary's bundle:

```bash
want=$(curl -s http://<primary>:8090/ | grep -o 'assets/index-[^"]*js')
ssh <kiosk-host> "until curl -s 127.0.0.1:8090/ | grep -q '$want'; do sleep 2; done"
```

- `~/.config/chromium/Default/Service Worker` — the PWA's service worker
  (vite-pwa `generateSW`) and its Cache Storage precache. This is the one
  most people remember.
- `~/.cache/chromium/Default/Cache` (note: `.cache`, not `.config`) — plain
  HTTP disk cache, unrelated to the service worker. `index.html` isn't
  content-hashed like `assets/*.js`/`*.css` are, so a stale cached response
  for `/` here can keep pointing the browser at yesterday's hashed bundle
  even with an empty service-worker cache and a **fully restarted Chromium
  process** — a plain `systemctl restart` does not touch it, because it
  lives on disk, not in the process. Missing this is the single most common
  reason a verified-working fix "isn't showing up" on the kiosk.

### Split-host control

The kiosk's QR-menu **Restart display** / **Restart Raspberry Pi** buttons
(`POST /api/control/restart-display`, `POST /api/control/restart-system`,
implemented in `core/src/pinedaview/control.py`) must always act on the
_kiosk device_, never on whatever machine happens to be running
`pineda-web`. With the single-host setup they're the same box, so a plain
local `systemctl restart`/`systemctl reboot` (via the polkit rule in
`packaging/server/pineda-restart.rules`) is correct. Once the server moves
elsewhere, those same local commands would restart/reboot the _server's_
host instead — the `[control]` config section redirects them over SSH to
the real kiosk device instead:

```toml
[control]
host = "192.168.1.11"        # the kiosk device's LAN IP (or a hostname
                                # this host can resolve — see the mDNS note
                                # above; don't rely on an ssh_config alias,
                                # the service account won't have one)
user = "pi"                 # an account on the kiosk device authorized
                                # by its polkit rule for these two actions
ssh_key = "/var/lib/pineda-web/control_ed25519"  # dedicated key, restricted
                                                  # on the kiosk side — see below
```

Leaving `[control]` unset (the default) keeps the original local-systemctl
behavior — nothing to change for a single-host install.

`pin = "123456"` under `[control]` makes the phone menu ask for those digits
before either restart, so a guest who scanned the QR can't reboot the screen
unannounced. The server checks it (`X-Control-Pin`), and five wrong tries in
a row lock restarts for a minute. It never leaves the server, but treat it as a
speed bump, not a secret.

Setting this up needs a dedicated SSH keypair, generated on the server host
and restricted on the kiosk device to _only_ the two exact commands the
buttons issue — never a general-purpose login key:

```bash
# On the server host, as (or for) the account running pineda-web:
ssh-keygen -t ed25519 -N "" -f /var/lib/pineda-web/control_ed25519

# On the kiosk device, install a forced-command wrapper:
sudo install -m 755 packaging/kiosk/pineda-control-wrapper.sh \
  /usr/local/bin/pineda-control-wrapper.sh

# ...and authorize the new public key restricted to that wrapper, e.g. in
# ~/.ssh/authorized_keys for the [control].user account on the kiosk device:
command="/usr/local/bin/pineda-control-wrapper.sh",no-agent-forwarding,no-X11-forwarding,no-port-forwarding,no-pty ssh-ed25519 AAAA...
```

The wrapper (`packaging/kiosk/pineda-control-wrapper.sh`) pattern-matches
`$SSH_ORIGINAL_COMMAND` against exactly `systemctl restart --no-block
pineda-kiosk.service`, `systemctl reboot --no-block`, `pineda-snapshot` (the
phone menu's picture of the screen), `pineda-rotation` and
`pineda-rotate normal|90|180|270` (see "Turning the kiosk's screen"),
rejecting anything else — so even a fully compromised server process can
only ever do those few things on the kiosk device, nothing more. The kiosk device's existing
polkit rule (`packaging/server/pineda-restart.rules`) still does the actual
privilege escalation from `[control].user` to systemd/logind; the SSH
wrapper just gets the request there from a different host.

A service account with `ProtectHome=true` (the packaged `.deb`'s `pineda`
user) has no readable `$HOME`, so `ssh` needs everything spelled out rather
than falling back to `~/.ssh/*`: `control.py` invokes it with `-F /dev/null`
and an explicit `UserKnownHostsFile` next to the key
(`<ssh_key's directory>/known_hosts`) — seed that file once with
`ssh-keyscan -H <kiosk-ip> >> /var/lib/pineda-web/known_hosts`.

## Standby server

A split-host kiosk depends on one server box. To survive that box going down,
run a second pineda-web as a warm standby and let the kiosk fail over between
them, the same pattern Antigua uses for its voice server.

- **Standby**: install pineda-web on the second box as usual, seed its state
  dir from the primary (step 2 of the move above). There is one display
  (DECISIONS 0047), one row in the synced database, so the kiosk keeps its
  layout on either server.
- **Kiosk**: `scripts/ops/install-kiosk-failover.sh user@kiosk` sets up nginx on
  `127.0.0.1:8090`, installs `pineda-failover.sh`, and points Chromium at the
  local proxy. The
  watchdog polls the primary's `/api/health` every 5 s. After 2 misses it
  switches to the standby (only if the standby is healthy). After 3 hits it
  switches back. A switch reloads nginx, which cuts the SSE stream, and the
  client reconnects to the new server without a page reload. Check which
  server is live with `journalctl -u pineda-failover`.
- **Standby mode**: on the standby, also set `[standby] primary =
"http://<primary>:8090"`. While the primary is healthy, `/menu`, `/upload`
  and `/layout` redirect there and `/api/menu-url` names it, so phones always
  change the box whose state is kept. The photo card re-asks for the menu
  address every minute, so after a failover its QR code names whichever
  server is serving. Anything saved on the standby touches
  `standby-changed` in its state dir.
- **Sync**: `scripts/ops/sync-standby.sh`, run on the primary every minute by
  `packaging/pineda-standby-sync.{service,timer}` (install notes in the
  unit). While the primary is up it pushes everything in the state dir
  (photos with `.cache/metadata.json` and the display copies, custom themes,
  card settings, layouts, wallpaper, keys, the database; not each box's own
  `update_status.json` or `mcp_audit.db`, which change every few minutes and
  restarted the standby each time) and restarts the
  standby's pineda-web when anything that matters changed, because the
  standby loads most of it at startup. If the standby has `standby-changed`,
  it pulls the standby's state back first and restarts the primary's
  pineda-web, so changes made during an outage carry over. A pull that would
  delete more than 25 files here is refused and logged. It also copies
  Antigua's camera snapshots (`PINEDA_CAMS_DIR`). Logs:
  `journalctl -u pineda-standby-sync`.
- **Code updates**: list the standby (and a kiosk that runs the AirPlay
  bridge or video mirror from its own venv) in `/etc/pineda-web/followers` on
  the primary, one per line: `ssh-target venv-path service[,service]
[ssh-key]`. After each install run, `pineda-update` brings every follower
  whose `<venv>/.pineda-commit` isn't the primary's commit to it
  (`scripts/ops/pineda-push-followers.sh`): one wheel with the web client, packages
  raised to `core/uv.lock` (never lowered; rembg only where it's installed),
  services restarted and health-checked, and a rollback on that follower if
  they don't come up. A follower that's down catches up on the next run.
  Non-root ssh users need passwordless `sudo systemctl`.
- **Alarms** live in Antigua. Set `[antigua] url` to this box's Antigua and
  `fallback_url` to the other box's: the fallback answers only while it's
  standing in for the primary, and hands its alarms (and memories and lists,
  if they changed) back when the primary returns. Whichever Antigua is in
  charge sends the alarm list to both pineda-webs, so the standby's screen
  shows them and takes over when one goes off.
- **Cameras**: the standby's `[cameras] go2rtc` should point at the
  primary's go2rtc. Live video works during a failover only while that box
  is still up (HA pushes the streams there), and new snapshots stop while
  the primary's Antigua is down.
- The **indoor-climate** card reads `ac-data-server` on the primary's box, so
  it goes stale during a failover. Every other provider polls the internet
  directly and keeps working.

### Rolling back past the one-display fold (DECISIONS 0047)

A build from before 0047's Phase 4 reads the old `devices` and `profiles`
tables. Since 2026-12-10 startup drops them (and the `_retired_*` copies an
earlier release kept), so such a build needs a database from before the fold.
On each server, with pineda-web stopped and the standby sync timer off,
restore a backup taken before the fold over `/var/lib/pineda-web/pineda.db`,
then install the older build and start pineda-web. Settings changed since are
lost. A build from before 0047 itself also wants the kiosk's id back on its
URL (`&device=<id>` in
`/etc/systemd/system/pineda-kiosk.service.d/failover.conf` on the kiosk).

### Local survival voice fallback (ReSpeaker Lite & kiosk)

If both the primary Antigua instance (the primary, `settings.antigua.url`) and the
standby fallback instance (`settings.antigua.fallback_url`) are down (or the network
is completely disconnected), the kiosk can run in autonomous survival mode for kitchen
tasks.

1. **Architecture & Scope**:
    - The Pi with ReSpeaker Lite intercepts voice commands or intents locally.
    - Without an external LLM or cloud connection, it handles:
        - Timers: "set a timer for 10 minutes", "5 minute timer", "pasta timer for 8 minutes", "cancel timer".
        - Alarms: "set an alarm for 7:30 am", "alarm for 6 am".
        - Time checks: "what time is it", "tell me the time".
        - Ringing dismissals: "stop", "dismiss", "silence".
        - Unhandled commands: plays a gentle 2-beep advisory chime and explains Antigua is offline.
    - Timers and alarms are immediately committed to the local `TimerService` via `pineda-web`'s REST API and displayed on all connected screens (in Alternate mode and daytime stage).

2. **Standalone Daemon (`pineda-voice-fallback.py`)**:
    - Packaged in `packaging/kiosk/pineda-voice-fallback.py` as a zero-dependency Python script.
    - Monitored by `packaging/kiosk/pineda-voice-fallback.service`.
    - Generates 16kHz WAV tones dynamically via pure-Python sine wave math with cosine envelopes, sending playback directly to the ReSpeaker Lite audio out via `aplay -q -`.

3. **Service Installation on Kiosk**:
    ```bash
    sudo install -m 755 packaging/kiosk/pineda-voice-fallback.py /usr/local/bin/pineda-voice-fallback.py
    sudo install -m 644 packaging/kiosk/pineda-voice-fallback.service /etc/systemd/system/pineda-voice-fallback.service
    sudo systemctl daemon-reload
    sudo systemctl enable --now pineda-voice-fallback.service
    ```
    Check status and logs with `systemctl status pineda-voice-fallback` and `journalctl -u pineda-voice-fallback -f`.

### Music videos: hot cache and archive

The clips (core `music_videos.py`) live in `[music_videos] hot_dir` on the
server, owned by the service user. An archive (`cold_dir`) is optional: an NFS
export mounted with `noauto,x-systemd.automount,soft,timeo=50,_netdev`, so an
unreachable archive counts as empty and never hangs the server. The NFS
server's firewall must allow the pineda-web host on TCP 2049. Without an
archive, artists past the hot limit are deleted instead (fetched again next
time they play). 5 GB of disk is always left free on the hot cache's disk.

Which artists stay hot is decided by `heat` in each `index.json`: every play
adds 1 and the total halves every 14 days (`HEAT_HALF_LIFE_S`). Every 15 min,
when hot is over its limit or the disk is under 5 GB free, the coldest move to
the archive until hot is under 90% of the limit; a cold artist that plays is
copied back. Fetch-ahead and backfilled artists start at 0, so they go first.
Folders from before heat existed count `plays - 1` (a fetch used to count as
a play). Pinned artists (phone menu: tap an artist → Pin) never move, but
their space still counts against the limit; Archive / Bring back move one by
hand. The menu's Most played list and the storage bars show the same numbers.

Up next: with `music_assistant_url` and `music_assistant_token_file` set, the
server asks Music Assistant every 20 s while music plays who's next on
`music_assistant_player`. An archived artist is copied back to hot then, and an
unknown one is fetched right after the playing artist, so the next song
starts with its clips ready. The next artist is never archived meanwhile. The
token file is `MUSIC_ASSISTANT_TOKEN=...`, mode 600, owned by the service user.

Bot check: when every fetch fails with "Sign in to confirm you're not a bot",
YouTube has flagged the server's IP (a bulk backfill does it). Set `proxy`
(e.g. `"socks5h://127.0.0.1:1080"`) to send yt-dlp out another way. Keep bulk
backfills off a shared exit. If the proxy gets challenged too, set
`cookies_file` to a Netscape cookies.txt from a throwaway Google account,
writable by the service user. To see whether the home IP is clear again, run
`python -m yt_dlp --simulate --print "%(title)s" <id>` without the proxy.
yt-dlp always waits 1 s between requests and uses node for YouTube's
JavaScript when it's installed.

Not music: a podcast, an audiobook, Apple News or a YouTube video's audio
shows the normal album-art view, never a fetch. A genre or name that says so
(podcast, audiobook, news, talk, spoken…) or a track over 25 minutes is
skipped at once. Before an unknown artist is fetched, the server asks Deezer's
public catalogue: an act with 100k+ fans counts, a smaller one only if the
title is among their tracks. Each verdict is logged once ("isn't music we
know"); when Deezer can't be reached the fetch goes ahead as before. Up next
ignores queue items that aren't tracks.

The packaged unit mounts `/home` read-only (`ProtectHome`), so a `hot_dir`
there needs a drop-in, e.g. `/etc/systemd/system/pineda-web.service.d/20-music-videos.conf`:

```ini
[Service]
ReadWritePaths=/home/pineda-media
```

**Kiosk copy.** On the kiosk, `pineda-video-mirror.service`
(`python -m pinedaview.video_mirror`) copies the clips of the most recently
played artists to `/var/lib/pineda-videos`, within a size cap, a download rate
cap and a minimum of free disk (`--max-gb`, `--rate-mbps`, `--keep-free-gb`;
defaults in `video_mirror.py`, the unit sets the cap), and the kiosk's nginx (`pineda-failover.nginx.conf`)
serves a clip from there first (response header `X-Pineda-Clip: local`),
from the server otherwise. Clips then play without the Wi-Fi, even on a standby
without clips; the mirror never prunes from a server that has none. It only
copies while no music is playing (SD card writes stall the clip reads nginx
is serving, which showed as freezes), so a new artist's first play comes from
the server. An artist
is copied again when it is refetched or its clips are re-encoded in place
(same names, new total size). After re-encoding clips on the server, bump
`CLIP_REV` in `music_videos.py` so screens fetch them anew instead of playing
their cached copies. Install
steps are at the top of `packaging/kiosk/pineda-video-mirror.service`; check it with
`journalctl -u pineda-video-mirror`.

**When fetches fail.** YouTube changes regularly break older yt-dlp releases.
Every install run of `pineda-update` (the nightly timer, or Install in the
menu) upgrades yt-dlp in `/opt/pineda-web/venv` (override with `PINEDA_VENV`)
with pip, or uv when the venv has no pip, even when PinedaView has no
update; it shows as `yt-dlp updated: A -> B` in `journalctl -u pineda-update`.
No restart is needed: each fetch runs yt-dlp afresh. A failed search or
download is retried after two hours (`RETRY_AFTER_S`) and keeps the clips that
already arrived; only an artist with no usable videos waits 30 days. The
latest failure shows in the phone menu under the fetch queue, and as
`last_error` in `GET /api/music-videos`. To retry an artist at once, use
Fetch these in the menu. To upgrade by hand:

```
sudo /opt/pineda-web/venv/bin/python -m pip install -U yt-dlp
```

**Backfilling clip-to-source maps.** Existing library folders cut before song
tracking can be backfilled offline using `scripts/music_videos_map_songs.py` or
`pineda-web map-music-videos`:

```bash
# Preview changes without modifying files:
python3 scripts/music_videos_map_songs.py --dry-run

# Run backfill as the library owner:
su -s /bin/bash pineda -c "python3 scripts/music_videos_map_songs.py"
```

Folders where clip numbers form contiguous blocks of 3 per source in order are
mapped and backed up to `index.json.bak-<date>`. Folders with non-contiguous or
gapped clip numbers are listed as "needs refetch", which can be triggered via
`POST /api/music-videos/{slug}/refetch`.

**On-demand song video fetching.** When an audible song plays for 30 seconds and
its artist is cached in hot storage without clips from that song's video,
`MusicVideoService` queues an on-demand song fetch (`VideoFetcher.fetch_song`).
If yt-dlp finds an official video whose title matches the playing song via
`same_song()`, clips are cut and mapped, and the screen transitions mid-track.
If no matching video exists, the song key (`slug::song_slug`) is recorded in
`music_videos_none.json` for 30 days to avoid repeat searches.

## Games

NES games on the kiosk (ADR 0051): Antigua puts one up with the MCP tool
`game_play`, and the kiosk runs it in Chromium with a Bluetooth controller
paired to the Pi. Audio is Chromium's own stream on the Pi's default sink —
the same speakers as AirPlay — and Antigua's satellite ducks it on the wake
word like the AirPlay stream.

**Set up (server).**

```bash
sudo packaging/server/fetch-game-core.sh /var/lib/pineda-web/games-core
sudo install -d -o pineda /var/lib/pineda-web/roms   # then copy your own *.nes in
```

```toml
[games]
rom_dir = "/var/lib/pineda-web/roms"
core_dir = "/var/lib/pineda-web/games-core"
```

Restart pineda-web; `curl :8090/api/games` lists them. Save states are
`state_dir/games/<slug>.state` (a few KB each). The standby has no `[games]`,
so during a failover `game_play` answers `games_off`.

**Set up (kiosk).** The unit needs `--autoplay-policy=no-user-gesture-required`
(in `packaging/kiosk/pineda-kiosk.service`; on a failover kiosk also in
`/etc/systemd/system/pineda-kiosk.service.d/failover.conf`), or the game is
silent. Pair the controller once, from an SSH session on the Pi with the
controller in pairing mode:

```bash
bluetoothctl
  scan on            # wait for the controller's address
  pair XX:XX:...
  trust XX:XX:...    # so it reconnects by itself when switched on
  connect XX:XX:...
```

Chromium sees it once a button is pressed; the game shows "Turn on the
controller to play" until then. For two players pair a second controller the
same way: the first one switched on is player 1, the next player 2 (pick
2 PLAYER on the title screen).

**In a game.** The picture is the screen's full height with square pixels
(240×224: the border a TV hid is cropped), and nothing is drawn under it.
Buttons follow the standard layout (Xbox-style; a PS4 pad comes through the
same): bottom/left face (✕ □) = NES B, right/top face (○ △) = NES A,
OPTIONS = Start, SHARE = Select, d-pad or the left stick. A pad Chromium
doesn't know comes through non-standard and needs a table in
`web/src/lib/nesPad.ts`. The touchpad pauses the game under a menu: Resume
(the 3-2-1 count-in) or Exit game (saved, then home: the held Photo Clock).
Games play at 60% of the speaker (`GAME_VOLUME` in
`web/src/components/GameTakeover.svelte`, the emulator's own gain); the Pi's
volumes aren't touched. Smoothness: the `game` motion reports
([DEBUGGING.md](DEBUGGING.md#motion-reports)); about 60 fps on a Pi 4.

**Voice.** "Let's play Tetris" (from the save; "a new game of …" from the
start), "pause/resume the game" (a bare "pause"/"resume"/"quit" while a game
is up), "exit the game" (saved). "Go home" also ends a game (saved) and puts
up the display's home: the Photo Clock held, never the dashboard (Antigua's
clock mode; the dashboard only when asked for by name).

**The controller when no game is up** (ADR 0052; `web/src/lib/padControls.ts`,
`components/PadLayer.svelte`): ✕ play/pause, L1/R1 previous/next song, d-pad
↑/↓ volume (held, it repeats), ←/→ previous/next photo on the Photo Clock,
the touchpad the menu, OPTIONS a help page with the buttons drawn. The menu
is a games shelf (Continue from the save, or New game; starting one pauses
Music Assistant first): ✕ chooses, ○ goes back, △ is help. A small pill
confirms each press. The menu animates like a console's (transforms and
opacity only, so the Pi keeps up; off with reduced motion) and clicks
quietly through the speakers (`UI_SOUNDS` in `web/src/lib/uiSounds.ts`).

The music buttons need `[music_videos] music_assistant_url` and
`music_assistant_token_file` (a `MUSIC_ASSISTANT_TOKEN=` line, readable by
pineda only; the same token as Antigua's); `curl -X POST
:8090/api/media/pause` checks it (`state` back, or 404 `media_off`). Only
Music Assistant's own playback is controlled: "Playing from a phone" means the
speaker is playing something Music Assistant didn't send, and ✕ won't start
the queue over it.

**The touchpad is a mouse on the kiosk.** Linux's hid-playstation driver
gives the PS4 touchpad its own mouse device instead of a gamepad button, so
on the Pi (`?pi=1`) App takes every mouse event as the touchpad: a press is
counted and handed to the menu or the game, and none of it reaches the page.
The kiosk has no other mouse or touchscreen; a real mouse plugged in there
won't click anything. In other browsers button 17 does the same.

**Controllers off.** `pineda-pad-sleep.service` on the kiosk
(`python -m pinedaview.pad_sleep`; install steps at the top of
`packaging/kiosk/pineda-pad-sleep.service`) watches `/api/takeover` every 2 s and,
when a game card goes away for any reason, disconnects each connected
Bluetooth device whose icon is `input-gaming`, which switches the pad off.
Outside a game it also switches off a pad untouched for 10 minutes
(`--idle-min`, 0 never), reading its `/dev/input/jsN` (the unit's user needs
the input and bluetooth groups). The PS (or Xbox) button wakes it and it
reconnects. Other Bluetooth devices are left alone. Check it with
`journalctl -u pineda-pad-sleep` (`game over: switched off <MAC>`,
`untouched 10 min: switched off <MAC>`). The module is copied into the
kiosk's venv like `video_mirror`.

**Troubleshooting.** Silent game: `pactl list sink-inputs` on the Pi should show
`application.name = "Chromium"` uncorked; if not, check the autoplay flag with
`ps -o args= -C chromium | head -1`. Lag or dropped presses: the Pi 4's
Bluetooth shares its radio with 2.4 GHz Wi-Fi — a USB Bluetooth dongle or 5 GHz
Wi-Fi fixes it. Choppy: read its `game` motion reports
([DEBUGGING.md](DEBUGGING.md#motion-reports)). "Couldn't start": `curl :8090/api/games/core/nostalgist.js`
should be 200 (rerun the fetch script).

## Clock video

`pineda-clock-render` and `pineda-clock-prep`, on both servers: what they do,
how to update them (`scripts/ops/install-clock-render.sh`, not `pineda-update`) and
what to look at when the clock isn't moving are in
[CLOCK_VIDEO.md](CLOCK_VIDEO.md). Both can be stopped or restarted at any
time: the display draws its clock live meanwhile.

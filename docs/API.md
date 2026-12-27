# The API

The full contract is [`packages/protocol/openapi.json`](../packages/protocol/openapi.json)
(OpenAPI 3.1) — load it into any client generator. A typed TypeScript client is
`packages/protocol` (`createClient(baseUrl)`).

- **Base:** the same origin that serves the app, e.g. `http://pineda.local:8090`.
- **Version:** every `ViewModel` carries `version: "v0"`. Changes within v0 are
  additive; a breaking change bumps the number.
- **Network:** LAN, wg0 and loopback only, never the internet; enforced by
  `pineda-web-guard` (see [OPERATIONS.md](OPERATIONS.md#keeping-it-on-the-lan)).
- **Auth:** none by default (LAN trust). Two optional bearer gates:
    - `api.write_token` — every `POST` / `PUT` / `PATCH` / `DELETE` (incl.
      `/api/ingest`) needs `Authorization: Bearer <token>`.
    - `api.admin_token` — the admin surface (`/api/config`, `/api/secrets`,
      `/api/control`, `/api/setup`, `/api/display`, card settings)
      needs the token, **on reads too**. The public surface stays open.
- **Correlation:** every response carries `X-Request-ID`; send your own to trace
  a call through the logs (`req_id`).

## The shapes you'll use

### Health & Diagnostics

| Path                    | What                                                                                                                                                                         |
| ----------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `GET /api/health`       | App version, provider list, subscribers, cards, ok status, uptime, and per-subsystem checks (`database`, `scheduler`, `mqtt`, `stores`); returns **503** if database is down |
| `GET /api/metrics`      | Prometheus text exposition                                                                                                                                                   |
| `GET /status`           | A no-JS HTML operator status page                                                                                                                                            |
| `GET /api/debug/stores` | Raw snapshots of all stores (for debugging/integration)                                                                                                                      |
| `GET /api/system`       | The server's and the kiosk Pi's load, memory, temperature and uptime (the Pi's from its last MQTT report; `screen` is null until one arrives)                                |

### Views & Real-time Stream

There is one display ([DECISIONS 0047](DECISIONS.md)). Any browser that opens
the dashboard shows it; only the kiosk (`[control] host`) counts as the
display being on, and only it reports its size and what it shows.

| Path              | What                                                                                                                           |
| ----------------- | ------------------------------------------------------------------------------------------------------------------------------ |
| `GET /api/view`   | The finished `ViewModel` (touches `last_seen` when the kiosk asks; `?touch=false` never)                                       |
| `GET /api/stream` | SSE connection: initial `view` snapshot, deltas on broadcast, `: ping` keepalives, `update_status`, `pair_code`, `voice_level` |

### The display

| Path                            | What                                                                                                                                                                                                                                                           |
| ------------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `GET /api/display`              | Every setting of the display, one object: the look (theme, font, accent, cards, photos, pace) and the screen's own (night clock, dimming, grid, `frame_inset`, size, `last_seen`)                                                                              |
| `PATCH /api/display`            | Change any of them; a missing or `null` field is left alone, `""` puts one back to its default. Covers what `PATCH /api/devices/{id}` and `PATCH /api/profiles/{id}` used to (name, locked, hero card, blackout, stack, shuffle, theme, clock face, …)         |
| `POST /api/display/awake`       | A screen's dashboard is up (a peek past the held clock, Settings); sent every 30 s while it is. Card-only feeds keep their own pace meanwhile and any that idled under the clock poll now (DECISIONS 0054). Any screen, no token: it only paces the feeds. 204 |
| `PUT /api/display/viewport`     | The kiosk reports its size on load and when turned (`w`, `h`); on Mix the layout turns with it. Ignored from any other browser. No token: the kiosk holds none                                                                                                 |
| `PUT /api/display/shows`        | What it shows (`shows`: `photo`, `cards`, `cameras`, `mix`)                                                                                                                                                                                                    |
| `PUT /api/display/grid`         | A hand-placed layout (`grid`), or `null` to go back to the automatic one                                                                                                                                                                                       |
| `GET /api/display/grid/history` | Earlier layouts, newest first, to undo to                                                                                                                                                                                                                      |

All of `/api/devices*` and `/api/profiles*`, and the per-screen
`GET /api/view/{id}` and `GET /api/stream/{id}`, are gone (DECISIONS 0047).

#### Dynamic Shuffle & Ambient Loop

- **`dynamic_shuffle`** (`boolean`): Automatically spotlights cards by rotating each active dashboard card into the hero slot for `shuffle_hold_s` before returning it to its grid tile via 60fps FLIP animation. When enabled, the small photo grid card is omitted (the full-screen Photo Clock handles photography), and the clock serves as the anchor hero.
- **`shuffle_hold_s`** (`integer`, default `15`): Dwell duration in seconds per card (10s, 15s, 30s, or 60s).
- **`ambient_cycle_m`** (`integer`, default `5`): When running the full-screen Photo Clock (`night_clock_photo: true`), automatically wakes the screen into the card dashboard for `peek_s` (e.g. 60s) every N minutes (2m, 5m, 10m, or 15m) before returning to the clock. Unbroken queue progress is remembered in `localStorage` across cycles.

### Cards & Settings

| Path                               | What                                                                                        |
| ---------------------------------- | ------------------------------------------------------------------------------------------- |
| `GET /api/cards`                   | Every discovered card, its manifest, and status (`ready` / `blocked` + missing requirement) |
| `GET /api/cards/{cardId}/settings` | Current setting values for a card                                                           |
| `PUT /api/cards/{cardId}/settings` | Update setting values for a card (persisted to `card_settings.json`)                        |

### Photos & Wallpaper

| Path                                       | What                                                                                                                                                                                                                                                                                                             |
| ------------------------------------------ | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `GET /api/photos`                          | List all photos in the slideshow library; each has `aspect` (width/height as seen, EXIF-upright, before its own `rotation`), which a tall screen uses to show tall photos more often, and `faces` (left, top, width, height as shares of the photo; null until looked for), which the Photo Clock keeps clear of |
| `POST /api/photos`                         | Upload a photo (JPEG/PNG/WebP/ProRAW DNG/Live video). Exempt from `write_token` for LAN guest drops                                                                                                                                                                                                              |
| `DELETE /api/photos/{name}`                | Delete a photo and all versions/derivatives (thumbnails, display render, motion clip, depth cutout)                                                                                                                                                                                                              |
| `POST /api/photos/{name}/rotate`           | Rotate a photo by 90/180/270 degrees                                                                                                                                                                                                                                                                             |
| `POST /api/photos/reorder`                 | Update slideshow display order                                                                                                                                                                                                                                                                                   |
| `POST /api/photos/{name}/use-as-wallpaper` | Set a photo as the Liquid Glass background wallpaper                                                                                                                                                                                                                                                             |
| `GET /api/photos/{name}`                   | Original photo file (`Cache-Control: public, max-age=86400`)                                                                                                                                                                                                                                                     |
| `GET /api/photos/{name}/display`           | Standard display-sized render (`Cache-Control: public, max-age=86400`)                                                                                                                                                                                                                                           |
| `GET /api/photos/{name}/subject`           | Transparent WebP subject cutout (AI extracted, `Cache-Control: public, max-age=86400`)                                                                                                                                                                                                                           |
| `GET /api/photos/{name}/mask`              | The cutout 96 px wide (PNG, alpha kept), made on first ask; 404 without a cutout (same caching)                                                                                                                                                                                                                  |
| `GET /api/photos/{name}/thumb`             | Thumbnail render (`Cache-Control: public, max-age=86400`)                                                                                                                                                                                                                                                        |
| `GET /api/photos/{name}/motion`            | Live Photo motion video clip (`Cache-Control: public, max-age=86400`)                                                                                                                                                                                                                                            |
| `GET /api/wallpaper` / `HEAD`              | Current Liquid Glass background wallpaper image                                                                                                                                                                                                                                                                  |
| `PUT /api/wallpaper`                       | Upload new background wallpaper image                                                                                                                                                                                                                                                                            |
| `DELETE /api/wallpaper`                    | Clear custom background wallpaper (reverts to CSS gradient)                                                                                                                                                                                                                                                      |
| `POST /api/photos/library`                 | The owner's upload from Settings: straight into the slideshow, whatever the guest policy (needs the write token when one is set)                                                                                                                                                                                 |
| `GET /api/photos/pending`                  | Guest photos waiting for approval                                                                                                                                                                                                                                                                                |
| `POST /api/photos/{name}/approve`          | Let a guest photo into the slideshow                                                                                                                                                                                                                                                                             |

### Timers

| Path                            | What                                                                                                       |
| ------------------------------- | ---------------------------------------------------------------------------------------------------------- |
| `GET /api/timers`               | List all active timers                                                                                     |
| `POST /api/timers`              | Create a timer (`seconds`, `label`, optional `kind`, `name`)                                               |
| `PUT /api/timers/sync/{source}` | Mirror timers from another system (e.g. Antigua voice assistant)                                           |
| `GET /api/alarms`               | Alarms and reminders, as Antigua keeps them (`[antigua] url`)                                              |
| `POST /api/alarms`              | Set one: `kind` (`alarm` \| `reminder`), `time` (`H:MM`), optional `date` (`YYYY-MM-DD`), `repeat`, `name` |
| `PATCH /api/alarms/{id}`        | Turn one on or off (`enabled`)                                                                             |
| `DELETE /api/alarms/{id}`       | Delete one                                                                                                 |

A timer's optional `name` is what the user called it ("pasta", or a reminder's
message). The clock view's timer list shows it beside the time, and leaves it
blank when there is none (a voice "3 minute timer" has no name).
| `DELETE /api/timers/{timerId}` | Cancel a running timer |

### Countdowns & the glance line

| Path                          | What                                                                  |
| ----------------------------- | --------------------------------------------------------------------- |
| `GET /api/countdowns`         | Countdowns, soonest first, each with `days` until it (null once past) |
| `POST /api/countdowns`        | Add one (`name`, `date` YYYY-MM-DD, `yearly`, `lead_days`)            |
| `PATCH /api/countdowns/{id}`  | Change any of those fields                                            |
| `DELETE /api/countdowns/{id}` | Remove it                                                             |
| `GET /api/glance`             | What the Photo Clock's glance line may say (a switch per rule)        |
| `PUT /api/glance`             | Replace those settings; the line recomputes at once                   |

The line itself is the `glance` store, sent on every view: a list of
`{kind, key, text, priority, since?, at?}`, most important first. The client
fills `{since}` in `text` with how long ago `since` was ("25 min").

### Music videos

| Path                                    | What                                                                                                                                                           |
| --------------------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `GET /api/music-videos`                 | The cache: artists (each with `tier`, `pinned`, `plays`, `score` = heat now), sizes, totals, `pinned_bytes`, `up_next`, archive reachable, prefs, `last_error` |
| `GET /api/music-videos/prefs`           | `mode` (`album_art`, `video`, `off`), `hot_limit_gb`, `cold_limit_gb`                                                                                          |
| `PUT /api/music-videos/prefs`           | Replace them (0 GB is no limit)                                                                                                                                |
| `GET /api/music-videos/{slug}/{file}`   | A clip (`clip-N.mp4`) or its `poster.jpg`, from either tier                                                                                                    |
| `PATCH /api/music-videos/{slug}`        | `hidden` (the artist), `hidden_clips`, and/or `pinned` (kept hot; pinning an archived artist brings it back)                                                   |
| `DELETE /api/music-videos/{slug}`       | Delete the artist's clips (fetched again next time they play)                                                                                                  |
| `POST /api/music-videos/prefetch`       | Fetch ahead: `{"artists": [...]}`, "Name (search words)", or "Artist - Song"                                                                                   |
| `POST /api/music-videos/{slug}/refetch` | Delete and fetch again                                                                                                                                         |
| `POST /api/music-videos/{slug}/archive` | Move to the archive now and unpin: 204; 409 playing/fetching, 503 archive away                                                                                 |
| `POST /api/music-videos/{slug}/restore` | Bring an archived artist back to the hot cache: 202                                                                                                            |

`last_error` is the latest failed fetch (`artist`, `error`, `at` in Unix
seconds, `permanent`) until a fetch works again. `permanent: true` means the
artist has no usable videos (not tried for 30 days); `false` is a passing
failure such as YouTube refusing or an out-of-date yt-dlp (tried again after
a couple of hours). The listing is reused for up to 5 minutes unless clips
change. The `musicVideos` store the screens get holds `clips` (URLs), `videos`
(the video each clip came from, `""` if unknown), `song` (clips from the
playing track's own video), and `focus` (whether the playing song has matched clips).

The playing artist's clips are the `musicVideos` store:
`{artist, slug, state: "ready"|"fetching"|"none", clips: [urls], videos: [ids], song: [urls], focus: bool}`.
Clip URLs carry `?v=` (a revision plus the fetch time) so a re-encoded or refetched clip
is never served from a browser's cache; the server ignores it.
`POST /api/ingest/{store}` now notifies the store's listeners like a provider
update does.

### Clock video

| Path                                      | What                                                                                                                                              |
| ----------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------- |
| `POST /api/clock-video/screen`            | A display's Photo Clock layout, asked for as video, every 20 s: `enabled`, `job`, and the `minutes` ready (`pieces` byte offsets, `turns` photos) |
| `GET /api/clock-video/screen`             | The layout last asked for and how long ago (`seen_s`), for `clock-render`; 404 when none has been                                                 |
| `GET /api/clock-video/{job}/{minute}.mp4` | A drawn minute, by `Range`; 404 when it isn't drawn or has passed                                                                                 |

See [CLOCK_VIDEO.md](CLOCK_VIDEO.md).

### Connections & Calendars

| Path                                         | What                                                                                                                                                                                             |
| -------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| `GET /connect-calendar`                      | Phone-friendly HTML landing page for Google OAuth setup                                                                                                                                          |
| `GET /api/calendar/oauth/finish`             | OAuth 2.0 redirect callback endpoint                                                                                                                                                             |
| `GET /api/calendar/account`                  | Connected Google Calendar account info and selectable calendars                                                                                                                                  |
| `POST /api/calendar/sources`                 | Save selected Google calendar IDs to display                                                                                                                                                     |
| `POST /api/calendar/disconnect`              | Disconnect Google Calendar account                                                                                                                                                               |
| `GET /connect-apple-calendar`                | Phone-friendly HTML form for Apple ID + app-specific password                                                                                                                                    |
| `POST /api/calendar/apple/connect`           | Authenticate with Apple CalDAV                                                                                                                                                                   |
| `GET /api/calendar/apple/account`            | Connected Apple Calendar account info and selectable calendars                                                                                                                                   |
| `POST /api/calendar/apple/disconnect`        | Disconnect Apple Calendar account                                                                                                                                                                |
| `GET /api/connect`                           | Every connection Settings lists (calendars, home, music, maps): connected or not, who or where to, any problem now (each is checked, up to 3 s), and its non-secret settings to prefill the form |
| `PUT`/`DELETE /api/connect/airplay`          | The MQTT broker AirPlay now-playing comes through (`host`, `port`)                                                                                                                               |
| `PUT`/`DELETE /api/connect/antigua`          | The voice assistant (`url`, optional `fallback_url`)                                                                                                                                             |
| `PUT`/`DELETE /api/connect/home-assistant`   | Home Assistant (`url`, `token`)                                                                                                                                                                  |
| `PUT /api/connect/cameras`                   | The go2rtc server the camera views come from (`go2rtc`)                                                                                                                                          |
| `PUT /api/connect/apple-calendar`            | Sign in to iCloud calendars (`apple_id`, app-specific `password`)                                                                                                                                |
| `GET /api/connect/apple-calendar/calendars`  | The iCloud calendars to choose from                                                                                                                                                              |
| `GET /api/connect/google-calendar/calendars` | The Google calendars to choose from                                                                                                                                                              |
| `GET`/`POST /api/connect/calendar-links`     | Calendar links (ICS URLs): list, or add one (`url`, optional `label`)                                                                                                                            |
| `DELETE /api/connect/calendar-links/{id}`    | Remove a calendar link                                                                                                                                                                           |

### Full-Screen Takeovers

| Path                            | What                                                                                                                                                                                                                       |
| ------------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `PUT /api/takeover`             | Mount a full-screen takeover card across screens (recipe, camera, guide)                                                                                                                                                   |
| `PATCH /api/takeover`           | Update in-place state of an active takeover (step, ingredients, highlight); `seconds` resets its time left                                                                                                                 |
| `DELETE /api/takeover`          | Dismiss active takeover card                                                                                                                                                                                               |
| `GET /api/takeover/images/{id}` | An image search picture (`?size=thumb` or `full`), fetched and shrunk to WebP by the server; 404 unless it's on the collage that's up or when no source works (never 502, which the kiosk's nginx treats as a dead server) |
| `GET /api/takeover`             | The full-screen card up now, or `null`                                                                                                                                                                                     |

### Games

| Path                             | What                                                                                                        |
| -------------------------------- | ----------------------------------------------------------------------------------------------------------- |
| `GET /api/games`                 | The games in `[games] rom_dir`: `[{slug, name, saved_at}]`                                                  |
| `GET /api/games/{slug}/rom`      | The ROM, for the screen that's playing it                                                                   |
| `GET /api/games/core/{file}`     | `fceumm_libretro.js`, `fceumm_libretro.wasm` or `nostalgist.js` from `core_dir`; 404 for anything else      |
| `GET /api/games/{slug}/state`    | The game's save state (bytes), 404 for none                                                                 |
| `PUT /api/games/{slug}/state`    | Replace it (raw body, ≤ 1 MB; the screen saves on pause, each minute of play, and when the card comes down) |
| `DELETE /api/games/{slug}/state` | Forget it: the next play starts from the title screen                                                       |

### Media

| Path                       | What                                                                                                                                                                                                                                                                                                                                                                                   |
| -------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `POST /api/media/{action}` | The kiosk speaker through Music Assistant, for the game controller: `play_pause`, `pause` (only ever pauses), `next`, `previous`, `volume_up`, `volume_down` → `{action, state, volume}`. 404 `media_off` (no `music_assistant_url`); 409 `elsewhere` (a phone is AirPlaying), `nothing` (no queue) or `away` (MA didn't answer; 409, not 502, so the kiosk's nginx doesn't fail over) |

### MCP

| Path         | What                                                                                                                                                                                                              |
| ------------ | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `POST /mcp/` | MCP server (protocol 2026-07-28, stateless Streamable HTTP) for a voice assistant: display, takeover, timer and camera tools. Every call needs a client bearer token with the tool's scope — see [MCP.md](MCP.md) |

### Kiosk, Control & Web Interfaces

| Path                                       | What                                                                                                                                                                                                                         |
| ------------------------------------------ | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `GET /upload`                              | Standalone guest photo upload page (opened by photo card QR)                                                                                                                                                                 |
| `GET /menu`                                | Mobile companion switchboard (themes, settings, photos, alarms, recipes, controls)                                                                                                                                           |
| `GET /api/recipes`                         | The voice assistant's recipe box (from `[antigua] url`): `favorites` and `history`, each recipe whole (ingredients, steps, rating, time, servings, first photo) with its page's `url`; history rows add `at`, `by`, `cooked` |
| `POST`/`DELETE /api/recipes/{id}/favorite` | Set or clear a recipe's favorite heart                                                                                                                                                                                       |
| `POST /api/recipes/{id}/show`              | Antigua opens that recipe and puts its card on the display, ready for "Alexa, I'm ready"                                                                                                                                     |
| `GET /api/menu-url`                        | Resolves the LAN menu URL for the kiosk. With `[api] pairing` on, it's `/join/<ticket>`: the QR that lets a phone in (the ticket changes daily)                                                                              |
| `GET /pair`                                | The page an unpaired browser lands on: ask Antigua to "show the pairing code" (MCP `pair_code_show`), then type it. A paired browser is sent on to `?next=` (same-server paths only)                                         |
| `GET /join/{ticket}`                       | Pairs this browser from the photo QR and opens `/menu`; an out-of-date ticket goes to `/pair?old=1`                                                                                                                          |
| `POST /api/pair/code`                      | Kiosk or paired browsers only: puts a six-digit code along the bottom of the display for 30 s, typeable for 3 min (SSE `pair_code`); the one already up is reused, a new one at most every 10 s (else 429)                   |
| `POST /api/pair`                           | `{code}` → sets the browser cookie (`{result: "ok", name}`) and tells Antigua (MQTT `antigua/display_paired` `{name}`); 400 `wrong` with `tries_left`; 410 `expired` (timed out, or 5 misses burn it) or `used`              |
| `GET /api/browsers`                        | The paired browsers, this one first: `id`, `name` ("Safari on iPhone"), `paired_at`, `last_seen` (dates), `this`                                                                                                             |
| `DELETE /api/browsers/{id}`                | Disconnect a browser; it needs a new code. Removing your own also clears its cookie                                                                                                                                          |
| `GET /manifest.json`                       | Web app manifest for iOS / Android Home Screen standalone mode                                                                                                                                                               |
| `GET /apple-touch-icon.png`                | iOS home screen icon (PWA icon)                                                                                                                                                                                              |
| `GET /apple-touch-icon-precomposed.png`    | Precomposed iOS home screen icon fallback                                                                                                                                                                                    |
| `GET /settings`                            | Mobile-friendly settings sheet (redirects to `/menu#themes`)                                                                                                                                                                 |
| `POST /api/control/state`                  | Override playback / alert states                                                                                                                                                                                             |
| `POST /api/control/restart-display`        | Restart kiosk compositor/browser (local systemd or split-host SSH)                                                                                                                                                           |
| `POST /api/control/restart-system`         | Reboot the kiosk machine (local systemd or split-host SSH)                                                                                                                                                                   |
| `GET /api/control/rotation`                | Which way the kiosk's screen is turned: `{rotation: "normal" \| "90" \| "180" \| "270"}`, read from the kiosk (split-host SSH; 503 without `[control].host`)                                                                 |
| `PUT /api/control/rotation`                | Turn the kiosk's screen (`{rotation}`); saved on the kiosk and reapplied whenever it starts. No PIN. See docs/OPERATIONS.md#turning-the-kiosks-screen                                                                        |
| `GET /api/control`                         | `{pin_required, snapshot}`: whether the controls ask for the PIN, and whether a live snapshot of the kiosk is available                                                                                                      |
| `GET /api/control/snapshot`                | What the kiosk shows right now, as a small JPEG (grim on the kiosk, one capture shared by phones asking within a few seconds)                                                                                                |
| `GET /api/system/update`                   | The updater's state (idle, checking, available, updating, success, failed)                                                                                                                                                   |
| `POST /api/system/update/check`            | Check for an update now                                                                                                                                                                                                      |
| `POST /api/control/update`                 | Install the update now (PIN in `x-control-pin` when one is set)                                                                                                                                                              |

### Media, Cameras & Voice Hooks

| Path                                 | What                                                                                                                                                                                                                                                       |
| ------------------------------------ | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `GET /api/nowplaying/cover`          | Current album art image from shairport-sync/MQTT                                                                                                                                                                                                           |
| `GET /api/cams/{name}`               | Cached live traffic camera JPEG                                                                                                                                                                                                                            |
| `GET /api/home-cams/{name}.jpg`      | A home camera's latest snapshot (the home-cams card; the camera card's loading backdrop)                                                                                                                                                                   |
| `GET /api/cameras/{name}/stream.mp4` | A home camera's live video (fMP4 relayed from go2rtc), only while that camera's card is up                                                                                                                                                                 |
| `GET /api/now-showing`               | What the display has up (photo EXIF, quotes, daily phrase)                                                                                                                                                                                                 |
| `POST /api/now-showing`              | The kiosk reports card item changes (from any other browser: ignored)                                                                                                                                                                                      |
| `POST /api/now-showing/motion`       | A screen reports how an animation ran (the Photo Clock's minute melt, the music clips: fps, p50/p95/worst frame ms, `anomaly`); last 200 kept, logged at INFO only when `anomaly`; no token. What's sent when: [DEBUGGING.md](DEBUGGING.md#motion-reports) |
| `GET /api/now-showing/motion`        | The kept motion reports, newest last                                                                                                                                                                                                                       |
| `POST /api/now-showing/look`         | A screen reports how it draws itself (clock face, Pi mode, text scale), for the phone menu's live miniature. No token                                                                                                                                      |

### Voice & Offline Survival Fallback

| Path                               | What                                                                                                                                                                   |
| ---------------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `GET /api/voice/fallback/status`   | Current health of primary Antigua (`settings.antigua.url`) and secondary standby (`settings.antigua.fallback_url`), and whether local offline survival mode is engaged |
| `POST /api/voice/fallback/command` | Parse and execute spoken commands locally (`set timer`, `cancel timer`, `time query`, `set alarm`, `stop`) with JSON reply and intent breakdown                        |
| `POST /api/voice/fallback/audio`   | Execute spoken command and stream synthesized 16kHz WAV confirmation audio directly for playback on ReSpeaker Lite or kiosk speakers                                   |

### Configuration, Themes & Secrets

| Path                                     | What                                                                                                |
| ---------------------------------------- | --------------------------------------------------------------------------------------------------- |
| `GET /api/config`                        | Read non-sensitive server configuration                                                             |
| `POST /api/config`                       | Update configuration settings and broadcast view update                                             |
| `GET /api/setup/detect-location`         | Auto-detect server location via IP geolocation                                                      |
| `POST /api/setup/complete`               | Complete first-run wizard and persist config                                                        |
| `GET /api/themes`                        | List all available palettes and surface types                                                       |
| `POST /api/themes/apply`                 | Switch active theme                                                                                 |
| `GET /api/secrets`                       | List registered secret names (values are never exposed)                                             |
| `PUT /api/secrets/{name}`                | Store an encrypted secret value                                                                     |
| `DELETE /api/secrets/{name}`             | Remove a stored secret                                                                              |
| `GET /api/config/backup`                 | Everything Settings can change, as one file (photos, keys and the server's own `config.toml` aside) |
| `POST /api/config/restore`               | Put a backup back (a version 1 file's profiles and screens fold into the display)                   |
| `POST /api/config/reset`                 | Put one Settings `section` back to its defaults                                                     |
| `POST /api/themes/custom`                | Save a custom theme from its colours                                                                |
| `PUT`/`DELETE /api/themes/custom/{name}` | Change or delete a custom theme                                                                     |

See [`OPERATIONS.md`](OPERATIONS.md) for health, metrics, logging, and failover details.

## Publishing data from outside

Any external system — Home Assistant, a cron job, another script — can push a
value into a **store**. Cards read stores through `ctx.data(...)`, so this is how
you feed a card without writing a `provider.py`.

```bash
curl -X POST http://pineda.local:8090/api/ingest/commute \
  -H 'content-type: application/json' \
  -d '{"routes":[{"label":"Work","minutes":24,"delayMinutes":6}]}'
# → 202
```

The body is stored verbatim as that store's value and every connected screen
re-renders. The store name must be alphanumeric (`-` and `_` allowed). A card
that `needs: ["provider:commute"]` becomes usable as soon as something — a
built-in provider _or_ an ingest call — publishes to `commute`.

If a write token is configured, add `-H "Authorization: Bearer <token>"`.

## Full-screen takeovers

One card can cover every screen for a while — Antigua puts the recipe it's
reading up this way. A new one replaces the old; it comes down by itself at
`expires_at`, or on `DELETE`. Kept in memory only.

```bash
curl -X PUT http://pineda.local:8090/api/takeover \
  -H 'content-type: application/json' \
  -d '{"seconds":120,"card":{"kind":"recipe","title":"Piña Coladas","source":"Food Network",
       "servings":"makes 2 drinks","total_min":5,
       "ingredients":[{"name":"","items":["1 1/2 cups ice","2 ounces white rum"]}],
       "steps":["Blend until smooth.","Pour into 2 glasses."]}}'
curl -X PATCH http://pineda.local:8090/api/takeover \
  -H 'content-type: application/json' -d '{"current_step":1}'
curl -X DELETE http://pineda.local:8090/api/takeover   # → 204, up or not
```

What's being read is optional, and shows two ways. Before the steps (`stage`
`"ingredients"`) the ingredient list fills the screen beside a preview of
step 1; once they start (`"steps"`) the step being read, `current_step`
(0-based), is drawn as large as it fits between the one before and the one
after. `stage` left out goes by `current_step`: steps once there is one.

Ingredient lines are counted across the groups, in order:
`current_ingredients` are highlighted (the line being checked, or the ones
the current step uses), `checked` are quieter, `skipped` are struck through,
and `swaps` (`[{"index": 2, "use": "coconut milk"}]`) are struck through with
the substitute after them.

```bash
curl -X PATCH http://pineda.local:8090/api/takeover \
  -H 'content-type: application/json' \
  -d '{"stage":"steps","current_step":3,"current_ingredients":[0,6]}'
```

`PATCH` changes only the fields it's sent (`null` clears one) on the card
that's up, keeping its time left. With nothing up it returns `null` and
changes nothing: it never brings back a dismissed or expired card.

`profile` (`{"name", "images", "photos"}`) swaps a people card's photos and
pictures once better ones are chosen after it went up. It applies only while
that person's card is the one showing (someone else's card, or another kind,
is left alone), and the screen crossfades to a new photo rather than starting
the card again.

`seconds` is 1–3600 (default 120). The view model carries it as `takeover`
(`card`, `shown_at`, `expires_at`); the client draws it over the dashboard and
the night clock in the theme's colours and fonts, sizing the text to fit.

An **image search collage card** (`{"kind":"image_search","query":"strawberries","images":[...],"highlight":null}`)
fills the screen with up to eight pictures, each in the tile whose shape crops it least (`aspect_ratio`), the first in the biggest. Each tile shows the picture, its title, its source and a letter badge (A, B, C…) for voice follow-ups, in the theme's colours.
Calling `PATCH /api/takeover` with `{"highlight":"B"}` zooms that picture out of its tile to full screen, whole, with its title and source along the bottom; `{"highlight":null}` zooms it back. Add `"seconds": 30` to any update to keep the card up that long from now (the countdown bar refills); without it the card keeps its time left:

```bash
curl -X PUT http://pineda.local:8090/api/takeover \
  -H 'content-type: application/json' \
  -d '{"seconds":120,"card":{"kind":"image_search","query":"strawberries",
       "images":[{"id":"A","url":"https://example.com/a.jpg","title":"Strawberry","source":"wikimedia.org"}]}}'
curl -X PATCH http://pineda.local:8090/api/takeover \
  -H 'content-type: application/json' -d '{"highlight":"A"}'
```

For a comparison, add `"groups": [{"label": "Fuji apples", "ids": ["A","B","C"]}, {"label": "Honeycrisp apples", "ids": ["D","E","F"]}]`:
the collage shows the sides as labelled columns. Every id must be one of the card's images (422 otherwise).

A **recipe choices card** (`{"kind":"recipe_choices","dish":"chia seed pudding","images":[...],"choices":[...]}`)
puts one to four recipes for a dish side by side (stacked on a portrait
screen), so the cook can pick by the look of it: each column has the
recipe's letter on its first photo, up to three more photos below, and its
title, site, stars and time. A choice is `{"id":"A","title":"…","source":"Allrecipes","rating":4.8,"rating_count":312,"total_min":25,"servings":"serves 4","images":["A1","A2"]}`;
its `images` must be ids of the card's `images` (422 otherwise), served the
same way as a collage's. `{"highlight":"B"}` lights a choice. Antigua puts
the chosen recipe's own card up in its place.

A **map card** (`{"kind":"map","title":"Lowe's near you","pins":[...],"route":[...],"start":[lat,lon]}`)
shows up to eight places as lettered pins (A, B, C…), listed beside the map
with each one's `label`, an optional `detail` line ("Main Street · North
Loop") and an optional `eta` ("9 min", shown big beside its letter), so they
can be asked about by letter. A pin is `{"id":"A","lat":29.76,"lon":-95.36,"label":"Lowe's","detail":"…"}`;
letters are A–H and can't repeat (422 otherwise). `route` (up to 1000
`[lat, lon]` points) draws a drive, and `start` puts a dot where it begins.
The screen picks the zoom that fits every pin, the route and the start, and
draws them over Esri's keyless Dark Gray Canvas tiles with the roads and
place-name layers, the same tiles the radar card uses. The browser loads the
tiles itself, so nothing is proxied. `{"highlight":"B"}` lights a pin.

```bash
curl -X PUT http://pineda.local:8090/api/takeover \
  -H 'content-type: application/json' \
  -d '{"seconds":60,"card":{"kind":"map","title":"Lowe's near you",
       "pins":[{"id":"A","lat":29.76,"lon":-95.36,"label":"Lowe's","detail":"6 min"}]}}'
```

A **chart card** (`{"kind":"chart","title":"This week","takeaway":"Warmest Thursday at 74","unit":"°","x":[...],"series":[...]}`)
draws up to three series over 2–48 labels along the bottom ("Thu", "3 PM").
A series is `{"name":"High","values":[70,74,null,...]}`, one value per label;
`null` leaves a gap. `style` is `"line"` (the default; its axis fits the
values) or `"bar"` (bars stand on zero). `unit` goes on the axis and the
labels: `"$"` before the number, anything else after it (`"°"`, `"%"`,
`"in"`). The high of the first series and the low of the last are printed on
the chart, and `takeaway` (what Antigua said) sits under the title. A series
whose length doesn't match `x`, or that has no values, is refused (422).

```bash
curl -X PUT http://pineda.local:8090/api/takeover \
  -H 'content-type: application/json' \
  -d '{"seconds":60,"card":{"kind":"chart","title":"This week","unit":"°",
       "x":["Wed","Thu","Fri"],"series":[{"name":"High","values":[70,74,66]}]}}'
```

A **TV show card** (`{"kind":"tv_show","title":"Survivor","subtitle":"CBS · Wednesdays at 7 PM",...}`)
is Antigua's "show me" after a TV answer. `images` holds at most one picture,
the poster, with id `"P"`. `headline` is the big block
(`{"label":"Next episode","big":"Tomorrow, 7 PM","detail":"Episode 11 · …"}`),
`season` heads the list, and each of `episodes` (up to 40) is
`{"number":"11","name":"…","date":"Dec 2","state":"aired"|"next"|"upcoming"}`:
aired ones are dimmed and the next one lit. `following` adds a "Following"
line under the poster; `hint` is something to say next. Antigua writes every
line as it should read, so days and times are already in the household's zone.

```bash
curl -X PUT http://pineda.local:8090/api/takeover \
  -H 'content-type: application/json' \
  -d '{"seconds":60,"card":{"kind":"tv_show","title":"Survivor",
       "headline":{"label":"Next episode","big":"Tomorrow, 7 PM"}}}'
```

**Movie cards**, all from Antigua with every line ready to read, pictures
by id through the proxy below:

- `movie`: `title`, `subtitle`, the poster `"P"` and cast photos `"C0"`…
  in `images` (8 at most), up to 3 `scores` (`{"value":"91%","label":"Rotten
Tomatoes"}`), up to 4 `facts` (`{"label":"Digital","value":"Jan 6","dim":false}`),
  up to 6 `cast` (`{"name","role","image"}`), and today's `times`
  (`{"time":"7:00 XD","state":"past"|"next"|"upcoming"}`) under `times_label`,
  with an optional `price` line.
- `showtimes`: a `theater` (with an optional `badge`), day tabs (`days`,
  `{"label","active"}`), and 1–8 `movies`, each with `title`, `meta`, a poster
  id (`"M0"`…) and 1–3 `formats` (`{"name":"XD","times":[...]}`).
- `person`: `name`, `subtitle`, the photo `"P"`, `now` (`{"title","meta","image"}`)
  under `now_label`, and up to 5 `known_for`.
- `coming_soon`: a `title`, up to 5 `theaters` releases (`{"title","meta","date",
"image","watchlist"}`) and up to 6 `digital` (`{"date","title"}`); one of the
  two must have something.
- `profile`: anyone with a Wikipedia article (Antigua's "show me" after "who
  was …"). A `kicker` ("Musician", "Band", "Historical figure"), `name`,
  `subtitle`, a `summary` sentence or two, up to 5 `photos` (image ids, drawn
  full-bleed in turn with a slow crossfade), up to 6 `facts`
  (`{"label","value"}`), and up to 5 `row` items (`{"title","meta","image"}`)
  under `row_label`, drawn as `row_style` `"tiles"` (albums, works, films),
  `"faces"` (a band's members) or `"text"` (offices held).

The screen doesn't load the pictures (or a TV show's or movie card's) from their sites. It asks this server,
by id: `GET /api/takeover/images/B?size=full` (or `size=thumb`). The
server fetches the picture once (falling back from `url` to `thumb_url` when
the site refuses), scales it to 1600 px (`full`) or 480 px (`thumb`) on the
long side, and serves it as WebP from a 64 MB in-memory cache. When a collage
goes up, its pictures are fetched ahead. Pictures from Wikimedia and the Cover
Art Archive (addresses that never change) are also kept on disk in
`state_dir/image_cache` (300 MB, least recently shown dropped first), and
Wikimedia is asked two at a time, with an honest User-Agent, waiting out a 429. Only pictures on the card that's up
(or one a camera has set aside) can be asked for, and only public addresses are
fetched — never the LAN, loopback or link-local, checked again on each redirect.

A camera card (`{"kind":"camera","camera":"front_door"}`) is different in
three ways. It inflates full screen from the bottom-right corner and shrinks
back there when it's done. Put up over another card (a recipe), it sets that
card aside and brings it back, with its time left, when the camera comes
down. And with `[cameras] ha_url` set, this server starts the camera's
livestream in Home Assistant when the card goes up and stops it the moment
the card is gone, to save the battery. Showing the same camera again only
extends it.

### Game takeover

`{"kind": "game", "game": "tetris-zero", "title": "Tetris Zero", "paused": false}`
puts a NES game full screen (`/api/games`; 422 for an unknown slug). The screen
runs it with the kiosk's controller, loads the save state first, and saves it
back. `PATCH {"paused": true}` is the voice pause; `{"paused": false}` resumes
after a 3-2-1 count-in on screen (Start on the controller does the same and
sends the PATCH). After five minutes without a button press the screen saves
and sends `DELETE`; while someone's playing it extends the card with
`PATCH {"seconds": 3600}`. Antigua uses the MCP tools `game_play` and
`game_control` instead of putting the card up itself.

### Voice training takeover

`{"kind": "voice_training", "name": "Alex", "step": {...}}` is Antigua's guided
voice training ("Alexa, train my voice"): one card for the whole session. The
`step` says what's happening: `stage` is `setup` (a question, in `prompt`),
`move` (go to the spot in `prompt`), `wake` or `sentence` (say `prompt` after
the beep), `stopped` or `done` (with `result`: wake words heard per spot). Its
`spots` are the three places (arm's length, 10 feet, across the room) with how
many recordings are planned and done at each. Antigua changes the step with
`PATCH {"voice": <the whole card>}`, so the card never replays its opening;
on any other card that PATCH is ignored. While a step records, the kitchen
bridge's mic level arrives as SSE `voice_level` events
(`{"step", "level", "voiced_s", "left_s"}`, then `{"step", "done", "woke"}`),
relayed from MQTT `antigua/voice_level`; the card fills the words with them.

## MQTT

Set `[mqtt] enabled = true` (host, port, topics) in `config.toml`. The server
subscribes read-only and maps `shairport/track`, `shairport/play_start` and
`shairport/play_end` into the `nowPlaying` store — so the **Now playing** card
works alongside the original app on the same broker. `mqtt:<topic>` needs
resolve once the broker is connected.

# Changelog

All notable changes to this project are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/); this project uses
[Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

## [1.1.0] - 2026-12-26

### Added

- The Photo Clock as video, for a kiosk that can't draw it: photos move in
  depth behind the glass time, drawn a few minutes ahead by a server's GPU
  and played in step with the clock. New photos join by themselves; the live
  clock takes over whenever there's no video. Off until `[clock_video] dir`
  is set. See `docs/CLOCK_VIDEO.md`.
- The Photo Clock keeps the time off people's faces: it slides the photo,
  moves the time across, or drops it to the bottom. Needs the `depth` extra,
  like the people cut out in front of the time.
- Jost, a clean geometric typeface, for the clock and everything else that
  takes a font: a sleeker match for the Christmas glass.
- Christmas looks for the Photo Clock (phone menu and Settings > Night &
  sleep). Glass: red and green, candy cane, or cracked ice with snow on it
  that melts off and settles again as the minute turns.
  String lights round the edge of the screen:
  big bulbs, fairy lights or a fir garland, path traced in Blender
  (`scripts/holiday-lights`), bulbs dimming to an ember one at a time, and
  caught in the glass. All off by
  default; nothing of them is loaded until one is chosen.

### Changed

- Internal cleanup, no behavior change: the view model builder, calendar
  polling, theme file parsing, the connections list, music-video picking,
  and the menu page's alarm form, theme maker and music-video section are
  split into named steps; providers share `ctx.home_point()` (see
  `docs/CARD_SDK.md`) instead of three copies of the same lookup.

### Security

- `parse5` is forced to a patched version (test tooling).

## [1.0.1] - 2026-12-11

### Security

- `pineda-web` gets a sandbox drop-in (`packaging/pineda-web-hardening.conf`,
  installed by the package as `pineda-web.service.d/30-hardening.conf`): no
  capabilities or devices, the system-service syscall set, only IP/Unix/
  netlink sockets. `systemd-analyze security` 8.4 -> 1.8.
- The setup wizard's location guess uses HTTPS (`ipwho.is`) instead of plain
  HTTP.
- `glob` and `minimatch` are forced to patched versions (dev tooling).
- CI fails on any new inline `noqa` / `type: ignore` / `eslint-disable`
  (`scripts/suppressions.py`).

### Changed (internal)

- The API's 132 endpoints moved out of one 1,400-line function in `api.py`
  into `routes/<area>.py` modules; the route table, its matching order and the
  OpenAPI schema are unchanged apart from new endpoint and model descriptions.
- The menu, upload and pairing pages are real HTML/CSS/JS files in
  `pinedaview/pages/`; the bytes served are unchanged.
- Tests never reach the internet, and pytest fails on any warning.
- The Photo Clock's placement maths (where the time and the date stand,
  what a subject hiding the time costs) moved into the tested
  `lib/photoClockGeometry.ts`; the clock places them as before.
- ESLint allows numbers in template strings (CSS lengths, URLs), which takes
  the web lint debt from 1,473 findings to 1,053.
- Startup drops the `_retired_devices` / `_retired_profiles` tables kept since
  the one-display fold (DECISIONS 0047, amended); rolling back past the fold
  now means restoring a database backup.

### Changed

- **Card-only feeds idle under the held Photo Clock** (DECISIONS 0054). While
  the clock is held and no screen shows the dashboard, the traffic, news, home
  cams, air quality, daily content, moon and on-this-day feeds poll hourly.
  The weather, radar, indoor climate, calendar and alerts feeds keep their
  pace. A peek or Settings (`POST /api/display/awake`, every 30 s) brings
  them back, and any feed older than its interval refreshes at once.
- The drifting background isn't drawn under the Photo/night clock, which
  covers it (it repainted the full screen every 2 s unseen).
- The access log leaves out pad-sleep's `GET /api/takeover` checks (every
  2 s, ~90% of the log) and the screens' awake reports.

### Fixed

- A screen could sit on "Reconnecting…" until reloaded: an error response
  on the live stream (the kiosk's nginx answering 502 while it fails over)
  closes an EventSource for good. The client now opens a new one, waiting
  2 s and doubling up to 30 s, until a view arrives.
- The standby restarted every 5 minutes, re-polling every feed each time:
  the standby sync copied the primary's `update_status.json`, which each
  5-minute update check rewrites. It is now left out, like `mcp_audit.db`.

### Added

- **"Train my voice" QR and recording screens**: the `voice_training` card
  gains a `scan` step (a large QR code for the phone page Antigua serves on
  the LAN) and a `take` step (whose voice is being recorded, passage n of N,
  and an amber tally light while the kitchen mic records). The older steps
  are now "improve voice recognition".
- **Voice training card**: a `voice_training` takeover for Antigua's guided
  "train my voice" session. The word to say ("Alexa", or a sentence) fills
  with the accent as the kitchen mic hears it and turns sage once the clip is
  in; the three spots along the bottom show what's recorded. Steps change in
  place (`PATCH {"voice": …}`); the mic level comes from MQTT
  `antigua/voice_level` as the SSE event `voice_level`. A Spanish session
  sends `lang: "es"`, and the card's own words follow it.

- **Better photos while it's up**: `PATCH /api/takeover` (and MCP
  `takeover_update`) takes `profile` — a people card's new photos, for that
  person only — and the card crossfades to them without starting again.
- **People card**: a `profile` takeover for anyone with a Wikipedia article
  (Antigua's "show me" after "who was …"): the photo full-bleed on the right,
  the name, a summary from the article, up to 6 facts, up to 5 photos taking
  turns with a slow crossfade, and one row of members, offices, albums, works
  or films.
- **Marquee motion** on the movie and TV cards: titles, scores, day tabs
  and showtimes flip in tile by tile like a split-flap board; posters slide
  in and the rest rises in behind (`styles/marquee.css`, `FlapText`).
  Transform and opacity only; off under reduced motion.
- **Movie cards**: `movie`, `showtimes`, `person` and `coming_soon`
  takeovers for Antigua's "show me" after a movie answer, in the TV show
  card's style (MediaShell holds the shared frame). Posters, cast photos and
  headshots come through the image proxy.
- **TV show card**: a full-screen `tv_show` takeover for Antigua's "show me"
  after a TV answer: the poster (through the image proxy), the next episode
  big, and the season's episodes with the aired ones dimmed and the next one
  lit. Antigua sends every line ready to read.
- **Game boot intro**: a console-style start-up before every game, about
  6 s while the emulator loads behind it: the PD ring mark (a "p" and a "d"
  sharing one bowl) draws itself on the Blush canvas in step with a
  synthesised swell, chord and deep chime (Web Audio, no samples). It opens
  up from black and goes back down to black with the sound, holds a beat,
  and the game fades up from it. ✕ or Start skips it (a quick fade); reduced
  motion skips it.
- **Controller outside games**: the kiosk's game controller is a remote
  when no game is up: ✕ play/pause, L1/R1 previous/next song, d-pad ↑/↓
  volume (the music Music Assistant plays; a phone AirPlaying is left
  alone), ←/→ previous/next photo on the Photo Clock, the touchpad a menu (a
  games shelf: continue or new game), OPTIONS a help page with PS4
  button icons. A pill confirms each press. `POST /api/media/{action}`;
  `[music_videos] music_assistant_*` now also drives it. The kiosk's
  `pineda-pad-sleep` switches a pad off after 10 untouched minutes outside
  a game (`--idle-min`). The menu is console-style: staggered rise-in, a
  gliding highlight, edge bumps, a launch zoom, sliding help, a clock and
  controller lights, and quiet navigation clicks. On the kiosk the PS4
  touchpad arrives as a mouse (Linux hid-playstation), so the Pi's page takes
  all mouse input as the touchpad and lets none of it through. ADR 0052.

- **Games**: "Antigua, let's play Tetris" puts a NES game full screen on
  the kiosk, played with a Bluetooth controller paired to it. Voice pause;
  resume (or Start) counts 3-2-1 on screen first; "exit the game" saves it,
  and five idle minutes save it and go back. Next time it picks up from the
  save. `[games] rom_dir` (bring your own ROMs) + `core_dir`
  (`packaging/fetch-game-core.sh`), `/api/games…`, MCP `games_list`,
  `game_play`, `game_control`, and a `game` takeover (ADR 0051). The kiosk
  unit now passes `--autoplay-policy=no-user-gesture-required`. Two
  controllers play the game's 2 PLAYER mode (first connected is player 1).
  The picture is the screen's full height with square pixels (240×224, the
  border a TV hid cropped); nothing is drawn under it while it's up, and it
  reports its frame pace as `game` motion reports (docs/DEBUGGING.md).
  In a game the touchpad pauses it under a menu: Resume (3-2-1) or Exit
  game (saved, then home).
  Games play at 60% of the speaker (the emulator's own gain, −13.3 dB:
  60% as PulseAudio counts it); nothing else on the Pi changes.
  On the kiosk, `pineda-pad-sleep.service` (`python -m pinedaview.pad_sleep`)
  switches the controllers off when the game comes down.

- **Vinyl**: a record on the turntable, named by Antigua's kitchen mic,
  shows like any other playback — music videos or the cover, a record icon
  and "Vinyl" on the Now Playing card, "On vinyl" on the music display.
  `…/track` takes `replace: true` to start clean, and music videos ignore
  the AirPlay receiver's "silent" report for `source: "Vinyl"` (ADR 0050).

- **Inter Display font**: Inter at its display optical size (opsz 32,
  all weights, the same Latin set as Inter; 47 KB), the closest open
  font to Apple's SF Pro clock. Pickable wherever fonts are
  (`inter_display`), including the Photo Clock's font.

- **Chart card**: Antigua can graph a few numbers on the screen for "graph
  that" and "graph the temperature this week": the week's highs and lows, a
  stock's month, the house's temperature since yesterday. A `chart` takeover
  (`x` labels, up to three `series`, `line` or `bar`, `unit`, `takeaway`) is
  drawn as plain SVG with the theme's accent colours; no chart library.

- **Map card**: Antigua can put a few places on the screen as lettered pins
  (A, B, C…) with the drive to one of them, for "show it on the map", "show me
  the closest Lowe's on the map" and "show me the route", so "how long to B?"
  works next. A `map` takeover (`pins`, `route`, `start`, `highlight`) fits
  its own zoom and draws on the radar card's keyless Esri tiles (ADR 0049).

- **Menu on phones**: the screen preview scrolls away and only the mode row
  stays pinned (it took 42% of an iPhone screen); Settings has a row of
  shortcuts to its sections; the music-video storage and artist list fold
  under "Storage and artists", with a search (it silently stopped at 60).
  The theme tab is called Themes, as its page is.
- **Pairing code by voice**: the code for a new phone goes up only when
  Antigua is asked ("show the pairing code", MCP `pair_code_show`), which
  also reads it out. It sits along the bottom of the screen for 30 s in a
  card that fades in and out (typeable for 3 min), and Antigua says when the
  phone is in (MQTT `antigua/display_paired`). `/pair` no longer has a
  "Show a code" button.
- **Paired browsers** (`[api] pairing`, DECISIONS 0048): only phones and
  computers connected once can open the menu, photos, cameras or anything
  else; smart devices on the Wi-Fi get nothing. Connect by typing the code the
  display shows (`/pair`) or by scanning the photo QR. The menu's Device page
  lists them under Phones & Computers, with Remove. `trusted_networks` lets
  the kiosk's tunnel skip it.
- **HTTPS for phones**: an `https://` `[api] public_url` (a LAN reverse proxy
  with a real certificate, docs/OPERATIONS.md) sends plain-http page loads
  there, and the pairing cookie is `Secure` over https. uvicorn now takes
  `X-Forwarded-For` only from loopback, and the pairing gate won't treat a
  forwarded loopback request as loopback.

### Changed

- **Kiosk memory**: the Pi kiosk no longer runs a hidden desktop session
  under cage. Its taskbar alone had grown to 664 MB and filled swap; swap
  is now nearly empty and ~0.7 GB is available instead of ~0.4 GB
  (DECISIONS 0053). The kiosk
  user lingers, so audio keeps running when the kiosk restarts.
- **WebGL contexts are released**: the Photo Clock's glass renderers lose
  their WebGL context once their canvas has left the page, instead of
  holding it until garbage collection.
- **Bundle budget**: "Everything" raised to 196 kB for the game boot intro,
  which landed without raising it. The start-up budget is unchanged.
- **Controller menu speed (kiosk)**: while the menu or help is open, the
  screen under it isn't drawn (an opaque backdrop; the photo holds and the
  minute turns without the melt), so the menu holds 60 fps where the Photo
  Clock's glass underneath had cost dozens of dropped frames a move. The
  first opening after the kiosk starts no longer freezes ~1 s (the sounds'
  audio context is made ahead), the games list is ready before it opens,
  and choosing a game starts it at once: no 380 ms wait, the music pause
  not waited for, the game screen, emulator and boot chime readied ahead,
  and the chime's reverb no longer built per launch (~200 ms on the Pi).
  The boot intro now shows ~0.6 s after the press (was ~1.1 s).

- **Photo Clock Liquid glass: hairline rim**: the bevel is 0.028 of the
  font size (was 0.065), with bend 1.3 so the edge still refracts: a thin
  bright rim and short clear bevel round a frosted face, as on iOS 26.
  Panels' rims are measured against a pinned 0.055, so Crystal's and
  Frosted's stay as they were.
- **Photo Clock Liquid glass: frosted face, clear bevel**: as on iOS 26's
  lock screen, the face inside the bevel sees the photo through a heavy
  blur (a 1/8-size blurred copy made once per photo, its colour kept and
  lifted), the bevel outside stays clear and bends, and a line lit on the
  light's side marks where the two meet. The edge wash is lighter now the
  frost carries legibility (readable over bright photos where it nearly
  vanished). The pour's half-res pass reads each photo once (no colour
  split while moving). Crystal stays clear. Size budgets 115 / 182 kB.
- **Photo Clock Liquid glass, closer to Apple's**: the rim is a squircle
  rather than a quarter circle and bends the photo by Snell's law through
  the glass's thickness (index 1.5), so the bending gathers in a narrow
  band at the edge, stronger than before, and the face inside stays
  clear. The wash is Fresnel-weighted (more at the edge, less on the face),
  the dark-photo boost is lighter, and the rim's light takes the colour of
  the photo beside it. During the minute's pour a new figure's lens
  thickens in and the old one's thins out. Liquid's milk 0.4 → 0.33, dome
  0.55 → 0.35, magnify 0.06 → 0.04. Pi half-res pour unchanged (p50 17 ms,
  ~41 fps).
- **`pineda-update` upgrades dependencies**: after copying the new code it
  raises the venv's packages to at least `core/uv.lock` (uv; never lowers a
  newer one, `depth` extra only where rembg is installed, yt-dlp still always
  latest). A failed install or health check now also restores the previous
  packages and the previous code in the venv; before, the rollback rebuilt
  the web client but left the new Python code installed.
- **`pineda-update` installs itself**: after a successful update (or a run
  that finds nothing new) it puts the repo's `scripts/pineda-update.sh` at
  `/usr/local/bin/pineda-update` when they differ, by atomic rename and only
  if it passes `bash -n`. The installed copy no longer goes stale.
- **Followers update with the primary**: `pineda-update` pushes each install
  to the hosts in `/etc/pineda-web/followers` (standby server, kiosk venv) —
  wheel, lock-floor packages, restart, health check, rollback on failure
  (`scripts/pineda-push-followers.sh`, `scripts/pineda-follower-install.sh`).
  The push finds pnpm the way `pineda-update` does (pnpm, `corepack pnpm`,
  npm), since systemd's PATH has no `~/.local/bin`.

### Fixed

- **Image proxy and Wikimedia**: Wikimedia pictures are fetched with an
  honest User-Agent, two at a time, retrying a 429 after 1.5 s and 4 s; a 429
  isn't remembered as a failure; the people card prefetches only the sizes it
  draws.
  Pictures from Wikimedia and the Cover Art Archive are kept on disk
  (`state_dir/image_cache`, up to 300 MB, least recently shown go first), so
  each is downloaded once; the User-Agent carries a contact link as
  Wikimedia's policy asks.
- **Phone-menu snapshot and screen turn reached the hidden desktop**: they
  use the first Wayland socket, which was the desktop's; with cage the only
  compositor they reach the kiosk.
- **Pinning an archived artist sometimes left it archived**: the move back
  to the hot cache started before the pin was written and could race that
  write into the same folder, fail and roll back. It now starts after the
  write. (Caught by a CI run; the test now waits for the service's moves
  instead of polling the disk for one second.)
- **Collage tiles warning**: the image collage registers its tiles with an
  action instead of `bind:this` on a plain object (a Svelte warning on every
  render), and forgets a tile when it unmounts.
- The menu's Alarms tab said "Antigua isn't answering" whenever it loaded:
  it updated a header counter that no longer exists, and the error read as
  Antigua being down.

- **CI audit green again**: vite ≥ 6.4.4 (dev server advisory), Pillow 13
  (several image-decoding CVEs; `pillow>=13,<14`), certifi and
  opentelemetry-api patch updates.
- **.deb/.rpm work on Fedora (and actually start)**: the packages bundle their
  own Python (`/opt/pineda-web/python`) instead of a venv pointing at the build
  image's `/usr/local/bin/python3.12`, which no host has. An upgrade no longer
  stops and disables the server and guard (rpm runs the old preremove after the
  new postinstall), and it restarts the server onto the new code. The .rpm puts
  units in `/usr/lib/systemd/system`, depends on polkit, and opens `8090/tcp` in
  firewalld when it is running. `install.sh` finds the release asset by suffix
  (rpm names carry `-1`). Releases smoke-test the .rpm on Fedora too.

### Changed (breaking)

- **One display** (DECISIONS 0047). Settings for the display are one object at
  `GET`/`PATCH /api/display`, with `/api/display/{viewport,shows,grid,grid/history}`;
  `GET /api/view` and `GET /api/stream` take no id. Any other browser that opens
  the dashboard mirrors the display; only the kiosk counts for its size,
  `last_seen` and what's showing.
- Removed: pairing, profiles (`/api/profiles*`), `/api/devices*` (keep, replace,
  forget, copy-from, identify, list, delete), "New screen!", screen colours,
  per-screen pop-ups, the Screens pages of the phone menu, Settings › Screens &
  profiles (now Settings › Display: name and Settings button), the duplicate
  shuffle and large-card settings, and "Save to profile" in the layout editor.
- `[api] adopt_unknown_devices` and `[mcp] profile` are gone (older config
  files still load; the keys are ignored). MCP `now_showing` ignores
  `device_id`; `display_status.screens` is always 1.
- Config restore takes a file from before: its default profile and first screen
  become the display (`RestoreSummary` is now `{restored}`). Backups are now
  `version: 2` with one `display` object instead of `profiles` and `devices`.
- **0047 Phase 4:** the display's settings are one row of a new `display`
  table. On first start the kiosk's screen row and its profile are folded into
  it and the old tables renamed `_retired_devices` / `_retired_profiles` (kept
  for a rollback; see docs/OPERATIONS.md). `Display` loses `profile_id`,
  `paired_at` and `tier_default`. The routes kept for an older kiosk build are
  removed: `POST /api/devices/pair`, `GET /api/view/{id}`,
  `GET /api/stream/{id}`, `PUT /api/devices/{id}/viewport`. The kiosk URL no
  longer carries `?device=` (`install-kiosk-failover.sh` takes no device id),
  and the standby sync ignores the display's `last_seen` in its new home.

### Added

- **Clips dissolve slowly:** while music plays, each clip fades in over the one
  before for 4 s, and the one before stays fully up beneath it, so the picture
  never dims mid-blend. Each clip is timed so its own fade-out ends before the
  10 s clip would loop. The Pi dissolves too (it decodes both clips in
  hardware); the dropped-frame guard still switches a struggling screen to
  cuts.
- **Bigger cover and track while music plays:** over full-screen clips
  (Background Music Video) the corner card is about 12% larger and its cover
  about 22%; in Album Art the cover is about 8% larger and the title and artist
  about 13%.
- **docs/DEBUGGING.md:** every diagnostic with its default, cost and switch.
  Screens' motion reports are now sent for the first few after a load, then
  only for anomalies; `?diag=all|anomalies|off` changes that, and the
  server logs only anomalies at INFO. Music clips report their dropped frames
  the same way.
- **API docs cover every route:** 44 routes that had no row in docs/API.md
  have one, and `pnpm check` (check:api-docs) fails when a route has no row.

- **Photo Clock minutes pour like liquid glass:** each changing figure now
  pours into the next one instead of blending through it. The new figure
  grows in from its spines while the old one drains away, and the two join as
  one body of glass with a sprung, slightly overshooting landing. Figures go
  right to left, 110 ms apart. The lens, contact shadow and caustic follow the
  moving surface, a highlight runs across it, and the colours split a little
  more while it moves. Works for every clock font and for every look.
- **Strokes travel between digits:** each turn's changing digits get a flow,
  worked out in the background a minute ahead by optimal transport of the old
  digit's ink onto the new one's on a coarse grid. Along the flow the old
  strokes move toward where the new ones are, a 7's stroke curling round into
  the 8's loop, before the pour joins them, so the digit visibly morphs rather
  than one shape showing through another. It works for every font; a turn
  without one (no worker, or a wider hour baked at the turn) pours as before.
- **Only the figures that change move:** the glass's figures sat on a baseline
  measured from that minute's own digits, so a round 0 dipping below the line
  shifted every figure a pixel between minutes like 1:20 and 1:21, and each
  turn melted (and swelled) figures that hadn't changed. The baseline is now
  measured on every digit at once and stays put.
- **Hour changes melt too:** 12:59 → 1:00 (a narrower time) used to
  crossfade; the new figures are now baked in a box that holds the old ones.
  The narrower hour is baked ahead like any other minute.
- **Glass bakes off the main thread:** a minute's distance fields, lens and
  shadows are worked out in a Web Worker, so a turn that wasn't baked ahead
  (9:59 → 10:00) no longer stalls a frame. The melt reads its surface slope
  from the field texture (2 texture reads where it used 10). The field is
  half floats, uploaded with the next minute's textures while nothing moves,
  so the turn only swaps them. Mid-melt, the glass beyond the changing figures
  is drawn once and read back, and only the pouring figures are shaded each
  frame. The still glass is drawn when the next minute is staged, so the
  turn's first frame doesn't draw it too. The pouring figures start at full
  resolution and drop to half if two melts in a row miss the 60 Hz pace.
- **Melt smoothness reports:** the kiosk reports each melt's frame rate and
  slowest frames to `POST /api/now-showing/motion`, so it shows in the
  server's log (`motion melt on …`). The first three after a load are followed
  by two baselines (`idle`: frames with nothing drawn; `redraw`: the still
  glass redrawn every frame).

- **Music videos skip what isn't music:** podcasts, audiobooks, Apple News and
  YouTube audio show the album-art view instead of fetching clips. Genre and
  length catch the obvious ones; an unknown artist is checked against Deezer's
  catalogue first.

- **Music videos fetch more top songs:** a song fetch now looks through every
  search result titled as that song (the top hit is often another of their
  songs) and takes official duets and features that name the artist anywhere
  in the title.
- **Music videos learn what you play:** each artist's heat is its plays, each
  counting half as much after two weeks; when the instant cache is full the
  coldest move to the archive first. Fetching ahead (or a backfill) isn't a
  play any more.
- **Music videos are ready before the song:** with `[music_videos]
music_assistant_url` set, whoever Music Assistant plays next is brought back
  from the archive, or fetched, while the current song plays, and is never
  archived meanwhile. In Album Art the cover fills the background, drifting
  slowly, until a clip is actually playing.
- **Music videos in the phone menu:** storage bars for the cache and the
  archive, a Most played list (heat, plays, last played, where it is, what's
  up next), and per-artist Pin, Archive / Bring back, Fetch again and Delete
  (tap an artist). `PATCH .../{slug}` takes `pinned`; new `POST
.../{slug}/archive` and `.../{slug}/restore`.

- **Music videos follow the song:** clips from the playing track's own music
  video come up about half the time, and a new song by the same artist cuts
  straight to a fresh clip. The clip order is a shuffle bag (every clip once
  before repeats) that keeps two clips of one video apart. New
  `ArtistIndex.clip_sources`; the `musicVideos` store gains `videos`, `song`,
  and `focus`. Folders fetched before this can be backfilled offline using
  `scripts/music_videos_map_songs.py`.
- **On-demand song video fetching:** when a song plays for 30 s and its artist
  is cached without clips from that song's video, the server fetches the song's
  official video on demand and cuts straight to it once ready.
- **Prefetch by song:** `POST /api/music-videos/prefetch` accepts `"Artist - Song"`
  entries to pre-load specific tracks.
- **Music video fetch problems in the menu:** `GET /api/music-videos` gains
  `last_error` (artist, error, time, whether it's permanent), shown under the
  fetch queue until a fetch works again.
- **yt-dlp kept current:** every install run of `pineda-update` (nightly or
  on demand) upgrades yt-dlp in `/opt/pineda-web/venv` (`PINEDA_VENV`), even
  with no update of this app, since YouTube changes break older releases.

- **Glance line under the Photo Clock:** one quiet pill, shown only while
  something is worth a look, highest priority first, taking turns every 10 s:
  doors left open (Home Assistant sensors, `[glance] doors`; a door open over
  12 h is ignored), when to leave for calendar events with a place (OpenStreetMap
  geocoding + OSRM drive time, no traffic, plus a pad), rain starting in the
  next two hours (Open-Meteo 15-minute nowcast), countdowns, "nice out"
  (mild, dry, cooler than inside), and tomorrow's alarm, weather and first
  event at bedtime. New `glance` store on every view (core `glance.py`).
- **Radar before rain:** the radar covers the Photo Clock for 20 s about
  15 minutes before rain starts, once a spell.
- **Album colours:** while music plays, the Photo Clock's glass takes the
  album's colour (`nowPlaying.tint`, worked out once per cover).
- **Countdowns:** `GET/POST /api/countdowns`, `PATCH/DELETE
/api/countdowns/{id}`, saved with the household prefs; the phone menu's
  Alarms page lists and edits them. `GET/PUT /api/glance` and a "Glance line"
  section in the menu's Settings switch each part on or off.
- **Music display:** while music plays, the screen shows silent 10-second clips
  from the playing artist's music videos, shuffled with crossfades. Three
  modes in the phone menu: **Album Art** (default: a big cover over soft,
  dimmed clips, the track below), **Background Music Video** (clips sharp
  and full screen, corner music card; no clock in either) and
  **Off**. The server finds official videos with yt-dlp, cuts the clips
  (no audio, letterbox bars cropped) and caches them per artist in a hot
  cache with an optional NFS archive, each with a size limit set in the menu,
  where artists can also be hidden or deleted. New `musicVideos` store;
  `[music_videos]` config; `pip install pineda-web[videos]`. A new artist's
  clips show as each is cut (the first in about 12 s, the old artist gone at
  once), from 3 to 10 of their videos (other uploads fill in for artists
  with few official ones), and an unfinished fetch resumes.
  Artists can be fetched ahead from the menu ("Fetch ahead", one per line,
  `Name (search words)` for ambiguous names); playing music always jumps the
  queue. A leading Los/Las/The is ignored when matching names. A clip swaps
  in only once it's playing (the old one loops until then), so a slow load
  never freezes the screen.
- **Kiosk copy of the clips:** `pineda-video-mirror` (core `video_mirror.py`,
  `packaging/pineda-video-mirror.service`) keeps the most recently played
  artists' clips on the kiosk's own disk, and the kiosk's nginx serves them
  from there first, so clips play without the Wi-Fi and through failover.
- **Silent playback caught:** `pineda-airplay-bridge` publishes `…/audible`
  from shairport-sync's PulseAudio stream; music videos stop while the
  speaker is silent, and a receiver stuck "playing" silence is restarted.
- The weather store gains `minutely` (15-minute rain, 3 h) and
  `current.dewPointC`.
- **Offline local voice survival fallback (ReSpeaker Lite & kiosk):**
    - Added `VoiceFallbackService` and `AudioCacheComposer` in `core/src/pinedaview/voice_fallback.py` to support completely local voice command handling (cooking timers, alarms, current time, and stop/dismiss) when primary Antigua and secondary standby instances are unreachable or offline.
    - Implemented pure-Python synthesized melodic chimes and advisory sound clips via standard library `wave`, `math`, and `struct` (16kHz 16-bit mono PCM with smooth cosine envelope ramps) for zero-dependency local audio feedback.
    - Added standalone kiosk daemon `scripts/pineda-voice-fallback.py` and systemd unit `packaging/pineda-voice-fallback.service` with ALSA (`aplay`) direct audio playback.
    - Added REST API endpoints `GET /api/voice/fallback/status`, `POST /api/voice/fallback/command`, and `POST /api/voice/fallback/audio` with OpenAPI schema generation.

- **Turn the kiosk's screen:** wide, tall, or either one flipped over, from
  the phone menu (the kiosk's page → Turned) or by voice through the
  `screen_turn` MCP tool (`GET`/`PUT /api/control/rotation`). The direction
  is saved on the kiosk itself, by new `pineda-rotation`/`pineda-rotate`
  cases in pineda-control-wrapper.sh, and `pineda-kiosk-launch` puts it back
  each time cage starts, so it holds through restarts, reboots and failover.
  The kiosk reloads behind a short fade when it changes between wide and
  tall.
- **The Photo Clock on a tall screen:** the time stacks, hours over minutes
  ("06" over "41", so it's a solid block), sized to the screen's width, and
  moves to the top, middle or bottom of the photo instead of left or right.
  A screen's picture frame now hides its short ends: the sides when it's
  wide, the top and bottom when it's tall (`--frame-y`), so the time,
  cards, pop-ups, the timer and music pills and Settings all clear it.
- **Tall photos on a tall screen:** each photo now knows its shape
  (`Photo.aspect`, read on upload and once for the existing library), and a
  tall screen shows tall photos about three times as often. A photo with a
  subject cutout is cropped across so the subject stands in the middle,
  not just slid up or down to keep heads in.
- **Pop-ups on a tall screen:** a recipe's steps sit beside their progress
  dots under the ingredients (the steps used to vanish); recipe choices
  keep their numbers on one line; with a second camera, the doorbell and
  garage stack, the second full width along the bottom; the countdown bars
  sit above the frame's lip.
- **The cards on a tall screen:** a wall panel turned on its side gets two
  columns with the hero across both (a `tall` tier) instead of four narrow
  ones, and fills its height like a wide panel. Phones and tablets in
  portrait keep their layouts. Cards with a width-based height floor (quote,
  clock, weather, traffic, phrase, calendar) drop it on a panel that sets
  its own row heights, so a short row no longer cuts them off.
  The phone menu's sketch of the screen draws the same two columns.

### Removed

- The unused `debug_http` / `debug_port` settings (never wired to anything;
  a config that still sets them is fine).

### Fixed

- **No reload loop after an update:** a screen showed the update's "success",
  reloaded when it dismissed it, and showed it again after the reload, because
  the server keeps saying "success" until its next check (up to 5 minutes): the
  kiosk reloaded every ~7 s after each install. A screen now remembers which
  install it already showed.

- **A screen left open across a deploy reloads itself:** a deploy replaces
  the page's lazy-loaded parts, so an old page failed to load the music-video
  player and showed nothing. It now reloads (at most once a minute).

- **Music videos: a passing failure no longer hides an artist for 30 days.**
  A search or download that fails (YouTube refusing, a stale yt-dlp, no
  network) is retried after a couple of hours, and clips that already arrived
  stay and keep playing. Only "no usable videos" is remembered for 30 days.
- **Music videos: resumed clip numbering no longer jumps.** Resuming after
  `clip-11.mp4` previously produced `clip-114.mp4` because the `4` from `.mp4`
  was included in the regex. Clip paths now accept up to 4 digits (`\d{1,4}`).
- **Music videos: skipping quickly can't show the previous artist's clips.**
  A slow archive lookup that finishes after a skip is dropped.
- **Music videos: a new artist's clips download once.** The clip URLs'
  version is set when the fetch starts, not when it finishes, so the kiosk's
  cached clips stay valid when the last one lands.
- **Music videos: a clip that won't load is skipped** for the rest of that
  artist instead of staying in the shuffle.

- **Album Art was choppy on the Pi:** the light blur on the scaled clip box
  cost the kiosk most of its frame rate; Album Art now uses no CSS filter.
  Clips stay 720p (the Pi decodes H.264 in hardware), and clip URLs are
  versioned so screens drop cached copies after a re-encode.
- **Timers and alarms on Alternate and Stage displays:**
    - `Alternate.svelte` now forwards `timers` and `nowPlaying` to `NightClock`, so the bottom-left live-glass timer slab and corner music card render during the Photo Clock phase of Alternate mode.
    - `Stage.svelte` now mounts `MiniTimer` in the bottom-left corner when no active `timer` card is on the dashboard, keeping running timers and alarms visible during daytime card browsing.

- **The camera card's shrink back into the corner was choppy on the Pi.**
  It animated border-radius (repainting the full-screen card each frame)
  while both videos kept decoding; now it's transform and opacity only, and
  the videos hold their last frame (no reconnect) from the moment it starts.

- The camera and picture captions' padding lost the frame inset on the
  left (a fourth padding value crept in with the frame change).
- The Photo Clock re-baked the next minute's glass (about 1.5 s of the
  Pi's main thread) after every photo swipe: the time's offset had become
  a fresh [x, y] pair each swipe, and the next-minute bake didn't check
  whether it already had that shape. Measured on the Pi, main-thread long
  tasks fell from 17.8 s to 6.9 s per 3 minutes.

### Changed

- **Quieter access log:** at INFO, routine reads and screen reports that
  succeed (photos, clips, the app's files, polls, now-showing reports) are left
  out; every failure and every other request is still logged. DEBUG logs
  everything.

- **Camera Takeover Option 3 ("Live Glass PIP" Dock):** overhauled camera alerts
  from a jarring full-screen balloon swell into an elegant floating glass
  Picture-in-Picture dock anchored in the bottom-right corner. The dock and its
  dim use no `backdrop-filter` and expanding doesn't animate size (both are
  redone every frame over playing music videos, too much for the Pi).
    - **Simultaneous Dual Camera Feeds:** when a secondary camera is configured
      (e.g. front doorbell + garage camera), both cameras stream concurrently side-by-side
      in landscape (or stacked in portrait), each with its own live badge, connecting
      progress ring, and snapshot backdrop.
    - **Eliminates Stutter on Raspberry Pi:** replaces per-frame `border-radius` calculation
      and 1400ms non-linear canvas scaling with 320ms compositor-driven `dockArrive` slide-up
      and 240ms `dockDepart` slide-down transitions (`transform` and `opacity` only).
    - **Background Continuity:** when music videos or the photo clock are playing, they
      continue visibly in the background under a soft ambient scrim without video decoder
      starvation.
    - **Interactive Controls:** added a one-touch expand/collapse button to seamlessly toggle
      between docked PIP and full-screen views, plus a dismiss button to immediately clear the alert.

- **Smooth fade transitions between music videos and the background clock:**
  transitioning from music videos to the background clock default now fades out
  smoothly over 1.5 s with the last video frame paused and held still. When
  videos are being loaded up, the background clock remains visible without
  flashing black until the video has buffered and begins playing, crossfading
  into the video over 1.5–2 s. Shuffled clip swaps also crossfade over 1.5 s.

- **Music videos, faster fetches and lighter clips:** scene changes and
  brightness come from one pass over a thumbnail-sized copy of the video
  (scene detection on the full 720p frame was the slowest step), dark clips
  are skipped before they're encoded, and clips keep their video's frame
  rate up to 30 (a 24 fps video is no longer padded to 30). Existing clips
  are unchanged.
- **Music videos, steadier timing:** each clip loads 2.5 s before it's due,
  and the next is timed from when one actually swaps in.
- **Music video listing cached:** `GET /api/music-videos` (polled by the
  kiosk mirror every 15 s) reuses its listing until something changes or
  5 minutes pass, instead of reading every index on the NFS archive.

- **Companion menu page (`/menu`) streamline and clarity:**
    - Overhauled wording, labels, action buttons, and hints across the entire `/menu` settings and device control companion interface to be clear, natural, and concise without jargon.
    - Standardized display actions ("Cycle Views", "Locate", "Customize Card Layout", "Restart display", "Reboot display device").
    - Simplified section titles and options: "Default view" ("Dashboard Cards" / "Cards + Cameras"), "Alerts & pop-ups", "Orientation" ("Landscape" / "Portrait" / "Flip 180°"), "Rotation & Timing", and "Night & Sleep Schedule".
    - Refined Photo Clock customizer copy ("Clock color", "Clock tint", "Glass style", "Photo palette", "Time layout", "Photo transition", "Photo motion", "Return to cards").

- **A held Photo Clock turns into the plain night clock overnight:** between
  the screen's night times it shows the clock on black instead of photos,
  and the photos come back in the morning. Weekend mornings can now end at
  a different time from school mornings (`night_weekend_end`; empty = the
  same), set in Settings → Night & sleep.
- **The Photo Clock's glass melts from one minute into the next:** the
  figures that change flow into their new shape (a little draw-back, a
  bridge of glass between old and new, a small overshoot as they settle,
  0.95 s) instead of crossfading, and the rest hold still. It's the shader
  blending the two minutes' distance fields, so it needs WebGL2; without
  it, when the time narrows (12:59 → 1:00), or with reduced motion, the
  minute crossfades or swaps as before.
- **Liquid glass figures are lenses all the way through:** each stroke
  domes gently to its spine instead of being flat inside its rim, its thick
  middle magnifies the photo slightly (1.06×), and the dome takes a broad
  gloss on its lit side. Crystal keeps its cut rim. The cards' glass slabs
  are unchanged.
- **Frosted glass is sandblasted:** matte and even right to the edge, with
  no lens, rim light or highlights. The photo's colours come through a
  softer blur (18 px) under a white veil, a little more saturated so the
  veil doesn't wash them out and lighter over dark photos so the time still
  reads, with a fine fixed grain and a cut edge a hair lighter all round.
  The timer and music cards take the same finish when Frosted is chosen.
- **A lighter Photo Clock, looking the same:** it keeps 4 decoded photos
  at hand instead of 12 (the one showing, the one leaving, the next and a
  spare), and reads where each subject stands from a new 96 px copy of its
  cutout (`GET /api/photos/{name}/mask`, made on first ask) instead of
  decoding the whole cutout a second time before every swipe. Its maths
  (cover crops, how much of the time or a corner a subject hides, how busy
  a patch of photo is) moved into `lib/photoClockGeometry.ts` with tests;
  the tuck and the spot picker now share one coverage scan, and the fade
  and swipe share one code path.
- **Smoother Photo Clock motion:** the minute turn is now a true crossfade
  (the old glass fades out as the new fades in, added together), so the
  figures that don't change no longer flash milkier with a darker shadow
  every minute. The clock fades up from black once its first photo and
  glass are ready, instead of the photo popping in and the figures changing
  look a moment later. When the time moves to another spot during a swipe,
  it's gone before it jumps. The plain night clock glides its per-minute
  burn-in creep instead of jumping. On the lite tier (the Pi) the glass no
  longer wakes eight times a second for a drift that isn't running, and a
  hidden memory pill no longer has its blur redrawn under a swipe.

- **The collage hint says “show me A”:** the voice phrase on an image
  search collage is now “show me A” rather than “make A bigger”.

- **An image search picture opens full screen:** a highlighted picture now
  zooms out of its tile to fill the screen, whole (contained over a blur of
  itself, never cropped or stretched), with its letter, title and source on
  a scrim at the bottom; going back zooms it home into its tile, and moving
  between open pictures cross-fades. This replaces the side-panel
  spotlight. Tap the picture to go back.
- **Takeover updates can reset the time left:** `PATCH /api/takeover` (and
  MCP `takeover_update`) take an optional `seconds`, keeping the card up
  that long from now; the countdown bar refills and drains it.
- **The collage leaves gently:** when its time is up or it's dismissed, it
  fades and settles back into what the screen was showing instead of
  vanishing.

### Fixed

- **One unavailable image search picture emptied the whole collage on the
  kiosk.** The picture endpoint answered 502, which the kiosk's nginx takes
  as a dead server (`proxy_next_upstream http_502`): it sent the rest of
  the pictures to the standby, which doesn't have the card, and every tile
  dropped out. It now answers 404, and the screen tries a missing picture
  once more after 1.5 s before letting it go.

### Added

- **Recipes tab on the phone menu:** favorite recipes and the history of
  ones opened by voice, kept by Antigua (`GET /api/recipes`). A row opens to
  the whole recipe: rating, time and servings, ingredients and steps, "Show
  on the display" (Antigua opens it, ready for "Alexa, I'm ready"), and
  "Open the full recipe" on its own site. The heart sets or clears a
  favorite (`POST`/`DELETE /api/recipes/{id}/favorite`); history marks the
  ones cooked to the last step.

- **Recipes to choose from:** a new full-screen card (`kind:
"recipe_choices"`) puts a few recipes for one dish side by side, each
  with its letter, photos from its own page, its title and site, and its
  rating, total time and servings as big headline numbers in the same
  places on every recipe, so the cook can pick the one that looks best
  ("which one would you like? A, B, or C?"). Its pictures come through the
  same image proxy as the collage. MCP `takeover_show` takes it. A recipe without
  a photo shows a plate in place of one, and its letter and numbers as usual.

- **Image search comparisons:** an `image_search` card can carry `groups`
  (`[{label, ids}]`, each id one of its images), and the collage then lays
  the sides out as labelled columns (rows on a portrait screen), each with
  its own fill-the-space layout. Letters, the spotlight and the picture
  endpoint work across both sides as before. Unknown ids are refused (422).

- **Image search spotlight:** a highlighted picture (`PATCH /api/takeover`
  `{"highlight":"B"}`) now opens large beside its title, source and
  snippet while the collage steps back, with dots for where it sits in the
  set; `{"highlight":null}` goes back to the whole collage (it was refused
  before). Tapping a tile, or "All pictures", does the same on a touch
  screen. The protocol client gains `updateTakeover`.

- **A better-looking image search collage:** the tiles always fill the
  screen exactly (hand-made templates for one to eight pictures, turned on
  their side on a portrait screen), and each picture gets the tile whose
  shape crops it least: tall photos in tall tiles, panoramas in wide ones,
  the best result in the biggest. It takes the theme's colours and fonts
  instead of fixed ones. Each tile shows a blurred thumbnail while its
  picture arrives, then fades it in; a picture too small for its tile, or a
  shape it would crop hard, is shown whole over a blur of itself instead of
  being stretched. Tiles arrive one after another, the big one drifts
  slowly, and the hint names the letters actually on screen ("Ask about
  A–F"). The countdown is a CSS animation instead of a 4-a-second
  re-render, and the collage is loaded on demand instead of in every
  screen's start-up bundle.

- **Image search pictures come through this server:**
  `GET /api/takeover/images/{id}?size=thumb|full` fetches each collage
  picture once, scales it (480 / 1600 px) and serves WebP from memory, so
  sites that refuse another site's page (social and news CDNs) no longer
  leave broken tiles, and the kiosk no longer decodes full-size originals.
  The full picture falls back to the search engine's thumbnail; a picture
  with no working source leaves the collage instead of showing a broken icon.
  Pictures are fetched ahead when the collage goes up. Only the collage's own
  pictures, and only public addresses, are fetched.

- **Timers on the Photo Clock:** while timers, alarms or reminders are set, a
  live-glass list sits in the bottom-left corner (inside the frame inset, like
  the music card): one row each, soonest first, a name if it was given one,
  then a countdown or the time it goes off. A new one grows the slab, then
  fades in; one that rings fades out as the slab shrinks. Countdown digits
  cross-fade as they change; an alarm's colon breathes. Timers gain an
  optional `name` (`POST /api/timers`, `PUT /api/timers/sync/{source}`), and
  the glass behind cards over the clock can now glide wider as well as
  taller without re-baking.

- **Streamlined Phone Menu Navigation & Photo Clock Customization (`/menu`):**
    - **Intuitive Display Mode Terminology:** Replaced confusing "Clock only" labels with reactive **"Photo Clock"** (or "Clock" for plain mode), matching the full-screen photo slideshow with clock overlay.
    - **Direct Customization Without Mode Interruption:** Tapping the active mode button in the stage header now opens the customization sheet (`openClockStyle`) directly instead of abruptly turning off the mode.
    - **Dedicated Settings Section for Photo Clock:** Added a first-class Photo Clock customization section in `/menu#settings` featuring a live status badge ("Active now" / "Off"), an activation toggle, current look summary (font, glass look, layout, drift, weather), and a one-tap **"Customize Photo Clock"** button to tweak fonts, tints, glass effects, photo colors, transitions, motion drift, whisper, weather glyphs, and film grain.
    - **Ergonomic Bottom Tab Bar Alignment:** Renamed the second bottom navigation tab from "Cards" to **"Settings"** with a sliders icon, harmonizing the label, icon, and route (`#settings`).
    - **Deep-Linking Support:** Added direct routing for `#photo-clock` and `#clock` to open `/menu#settings` and launch the customizer sheet automatically.
    - **Night & Sleep Schedule Clarity:** Separated daytime Photo Clock activation from automated overnight dimming and sleep hours for clear configuration hierarchy.

- **Dual-Camera Picture-in-Picture (PiP) Takeovers:**
    - **Simultaneous Multi-Camera Livestreaming:** Upgraded `CameraService` and `GET /api/cameras/{name}/stream.mp4` to allow concurrent streaming of a primary camera and a secondary Picture-in-Picture camera without blocking or adding latency to the primary stream.
    - **Mobile-Style Picture-in-Picture Kiosk Layout:** Displays the secondary camera (e.g. garage) as a Picture-in-Picture window in the top-right corner over the full-screen primary camera (e.g. front door). Positioned with `calc(max(var(--space-4), env(safe-area-inset-right)) + var(--frame-x, 0px))` to strictly respect the physical picture frame inset (`frame_inset`).
    - **Dual Independent Loading Bars:** Both primary and PiP cameras feature blurred snapshot backdrops and independent progress indicators (`loadGuess` percentage, circular ring, and horizontal loading bars) while establishing their P2P livestreams, fading smoothly to sharp video once live.
    - **MCP & Takeover Protocol Extension:** Added `pip_camera` and `pip_title` to `CameraTakeover` schema and the `camera_show` tool.

- **Freeway Traffic Map Enhancements & Spatial Camera Pins:**
    - **Camera Spatial Pins:** Projections of configured DOT camera locations (`cam-marker`) directly on the freeway speed map, providing spatial correlation between the map and camera snapshots.
    - **Commute Delay Metrics:** Parses segment delay minutes (`args[13]`) from TranStar speed feeds and formats delay deltas (`(+Xm)`) directly on slowest bottleneck labels.
    - **Multi-Alert Rotating Ticker:** Automatically rotates through multiple bottlenecks, closures, and crashes every 9 seconds during the map slide's 40-second hold.
    - **Configurable Zoom (`mapZoom`):** Added `mapZoom` card setting (zoom 10–14, default 12) for tailoring the map to broad regional commutes or inner-loop neighborhoods.
    - **Visual Polish & Legend:** Distinct stroke hierarchy with soft glow on crawled segments (`<30 mph`), distinctive hazard markers for crashes, closures, and flooding, and a sleek 4-step speed legend.
    - **Touch & Keyboard Detail Mode:** Enabled `detail: true` on the traffic card manifest, allowing tap-to-expand full-screen inspection on touchscreens.

### Fixed

- **Traffic Map Incident Classification:** Broadened incident severity keyword parsing from `"accident"` to detect crashes, collisions, overturned vehicles, fires, closures, and flooding.
- **Traffic Map Resilient Caching:** `TrafficCamsProvider` now retains the last-good map payload across transient TranStar HTTP errors, serving cached data marked `stale: True` instead of dropping the map slide from rotation.

- **Photo Clock countdown ring:** a small ring right after the date pill's text, the height of its capitals, fills clockwise over each photo's hold to show when the next one comes. Hidden with reduced motion; steps twice a second on the Pi/Lite.
- **Alternate Mode Handoff Choreography & GPU Performance Polish:**
    - Upgraded handoff physics with a 3D parabolic curved arc (`midX`, `midY`, `midK` with adaptive apex lift) for glass numerals flying between the full-screen Photo Clock and dashboard clock card.
    - Eliminated font upscaling raster blur during expansion/contraction by docking the high-resolution vector glass stand-in through the flight and crossfading cleanly at near 1:1 scale at the target.
    - Replaced wild cross-screen card crossing with a coordinated, formation-based wave entry (`travelX` with tactile vertical settle and subtle `scale(0.965)`), preventing cards from overtaking and intersecting each other during assembly and disassembly.
    - Added bidirectional easing awareness (`SETTLE` deceleration for incoming views, `DEPART` acceleration for outgoing views) ensuring the background photo and card deck arrive with velvet deceleration rather than harsh stops.
    - Boosted GPU efficiency by batching layout measurements, appending flight stand-ins via `DocumentFragment`, pre-promoting card cells with temporary `willChange` compositor flags, and clearing conflicting Web Animations.
    - Added subtle physical 3D drop-shadow (`filter: drop-shadow`) to in-flight glass figures and synchronized fade for the date capsule.
- **Alternate Mode Kiosk Settings Control:**
    - Added "Alternate with cards" toggle in `Settings → Night & sleep` (`NightSettings.svelte`). Allows kiosk displays to directly activate the alternating rotation between the full-screen Photo Clock (60s) and card dashboard (30s), complete with staggered card assembly, disassembly, and numeral flight/expansion animations.
- **Visual Theme Picker & SPA Theme Studio:**
    - Upgraded theme selection in `Settings → Appearance` from a plain text dropdown to an accessible, responsive visual thumbnail grid (`ThemePreviewCard.svelte`) displaying live mini stage backgrounds, card slot chips, accent indicators, and surface treatments.
    - Added an in-app `ThemeStudio.svelte` modal sheet for desktop, tablet, and kiosk users to create, clone/remix, edit, and delete custom themes directly from the SPA with live preview, real-time WCAG contrast scoring, and font selection.
    - Added 1-click Theme JSON Export and Import directly inside `ThemeStudio` for easy clipboard backup and theme sharing across kiosks.
    - Added color harmony and night-twin generation tools (`lib/themeHelpers.ts`) to instantly generate balanced monochromatic, analogous, complementary, and vibrant palettes from a single seed color, as well as 1-click darkened night variants.
    - Added typed custom theme CRUD client methods (`createCustomTheme`, `updateCustomTheme`, `deleteCustomTheme`) and exported `CustomColours` in `@pineda-web/protocol`.
- **Declarative File-Based Themes (`themes_dir`):**
    - Added declarative theme loader (`load_file_themes`, `parse_theme_dict`) in `pinedaview.themes` and `themes_dir` configuration setting in `config.py`.
    - Supports defining custom themes via `.toml` or `.json` files in `themes/` with automatic luminance and ink calculation, full card slot overrides, glass surface flags, and optional `[night]` tables that automatically link paired night twins.

### Fixed

- **Alternate keeps one photo across the handoff:** the Photo card now starts on (and, while warming out of sight, follows) the Photo Clock's photo, and the clock starts back on the card's — no more cutting to a different photo (`lib/photoShare.svelte.ts`). The clock also holds its photo while the cards warm up, since its 30 s swipe used to land right on the 60 s handover.
- **Traffic cams show again in Alternate mode:** the deck remembers its slide and the time left on it across remounts. The 30 s cards phase was shorter than the map's 40 s hold, so every phase restarted on the map and the cams never came up.
- **Home cams (doorbell/garage) blank:** Antigua's hardened `UMask=0077` left its snapshots root-only, so pineda-web couldn't read them; Antigua now writes them `0644` (fixed in the Antigua repo).

- **Photo Clock Legibility, Subject Depth & Layout Consistency:**
    - **Dark-Photo Contrast & Legibility:** Added reciprocal `gloomOf` contrast boost in `web/src/lib/glass.ts` and `web/src/lib/glassDigits.ts`. When background photo luma is low, the liquid glass increases diffuse milkiness and introduces an ambient inner luminescence, preventing "ghost glass" and ensuring high legibility on dark evening skies or foliage.
    - **Refined Specular & Chamfer Profile:** Raised `specPow` to 80 and `rimPow` to 3.8 in the `liquid` glass look. Eliminates the bloated "inflatable balloon gel" effect and gives the numerals crisp, optical-glass reflections and refined chamfered edges.
    - **Per-Digit Subject Avoidance:** Updated `chooseSpot` in `PhotoClock.svelte` to evaluate per-digit worst coverage (`worst`) in addition to average area coverage. If the center spot would obscure a subject's face, helmet, or forehead (exceeding `MAX_HIDDEN_DIGIT`), the time reliably moves to an unhindered spot rather than forcing the clock layer on top of the subject.
    - **Header Date Capsule Placement:** Constrained date pill placement in `PhotoClock.svelte` to top corners (`tl` or `tr`). Prevents the pill from jumping to the bottom edges (`bl` or `br`), keeping status information consistently and elegantly framed in the top bar.

### Security

- **Never reachable from outside the LAN.** A tunnel hostname had been
  publishing the whole app to the internet. The new `pineda-web-guard`
  (nftables, installed and enabled by the .deb/.rpm) lets `:8090` answer only
  loopback, wg0 and private addresses. It also rejects connections from
  tunnel processes (cloudflared, via a systemd `NFTSet=` drop-in), so tunnel
  ingress can't expose the dashboard. Outbound data fetches are unchanged.
  Google OAuth now uses a static bounce page only. See
  `docs/OPERATIONS.md#keeping-it-on-the-lan` and ADR 0032.
- **Dev toolchain advisories cleared.** `pnpm audit` (high+) had failed CI
  on every push since 10-12. tinypool, via vitest, had two critical
  prototype-pollution-to-RCE advisories (GHSA-5gmw-xhrv-c9v3,
  GHSA-85c8-ppgw-ccpr), and source-map-js, via vite/postcss, a high
  event-loop DoS. Both are test/build-time only and never shipped to
  screens. `pnpm.overrides` now pins tinypool ^2.1.2 (vitest 3 runs on it:
  all 211 web tests pass) and source-map-js ^1.2.2.

### Performance

- **Photo Clock Rendering & Resource Efficiency:**
    - **Single-Decode Photo Pipeline:** Eliminated up to 4 redundant `HTMLImageElement` allocations and JPEG decompressions per photo step in `PhotoClock.svelte`. The decoded image from `photoFor()` is reused directly to generate the 40px glass frost preview and canvas bake.
    - **In-Memory Frost & Mask LRU Caching:** Added bounded `maskCache` and `frostCache` stores. Photos looping in the slideshow resolve masks and frost in 0ms without re-fetching, decoding, or re-running alpha threshold scans.
    - **Sub-Pixel Clock Formatting Memoization:** Memoized `formatClock()` in `format.ts` by minute timestamp and format style. Avoids ~60 redundant `Intl.DateTimeFormat` / `toLocaleDateString` calls and object allocations per minute across all clocks and cards while returning identical references to downstream Svelte derived signals.
    - **Tier-Aware Liquid Glass Canvas Baking:** Capped bake canvas devicePixelRatio to 1.0 on `lite` motion tier (Raspberry Pi, low-power kiosks, battery-saver mode) and 1.5 on high-DPI displays in `glass.ts`, reducing pixel counts and buffer allocations by up to 75%.
    - **Glass Inner-Loop Acceleration:** Replaced `at(x, y)` closure lookups with inline integer coordinate clamping, substituted `Math.hypot` with direct `Math.sqrt` and reciprocal multiplication, reused temporary buffers across multi-pass box blurs, and skipped `Math.pow(spec, 60)` evaluations for sub-threshold highlights.
    - **Mask Digit Coverage & Corner Optimization:** Reduced digit coverage sampling iterations from ~20,000 to ~3,000 by aligning sample steps to scale while maintaining identical statistical coverage accuracy over the 96px mask.
    - **Dynamic Compositor Layer Management:** Restricted `will-change: transform` to active transitions and Ken Burns drift animations, freeing GPU memory and avoiding persistent multi-layer VRAM pressure during idle photo display.
    - **HTTP Cache-Control on Photo Assets:** Added `Cache-Control: public, max-age=86400` headers to `/api/photos/{name}`, `/display`, `/subject`, `/thumb`, and `/motion` static endpoints in FastAPI to eliminate repeated revalidation requests from kiosk displays.
    - **Lazy-Loaded Welcome & QR Code Generator:** Dynamically imported the Welcome onboarding screen and QRCode generator on first connection, keeping the initial client startup bundle lightweight for paired kiosk displays.

### Changed

- **Unconditional Cursor Suppression on Raspberry Pi:** Mouse and touch
  cursors are now unconditionally suppressed (`cursor: none !important`)
  whenever running on a Raspberry Pi (`data-platform="pi"` stamped on
  `<html>`, unless previewing another screen on desktop). An inline script
  in `web/index.html` synchronously stamps `data-platform="pi"` before the
  DOM or CSS parses, eliminating any pointer flicker during cold boots.
  The reference `packaging/pineda-kiosk.service` also appends `?pi=1` to the
  launch URL to guarantee immediate kiosk provisioning.

### Added

- **Picture frame.** A screen hung in a frame that covers its sides can say
  how much (phone menu → Screen shape → Picture frame, 0–20% each side;
  `frame_inset` on the device). Photos, wallpaper and tints still fill the
  whole panel under the frame's lip. The time, date and weather pill, the
  cards, the now-playing slab, takeovers, pop-ups and the gear move in by
  that much at their full size: nothing is scaled down, and the cards
  reflow into the width that's left. The Photo Clock's calm-spot shift and
  date corner, and the clock ⇄ cards handoff, all land inside the frame.
  ADR 0034.

- **Photo Clock time stays readable.** The glass reads how bright the photo
  is behind it: over a pale sky or wall it takes less milk, a little smoke,
  a darker far rim and a deeper shadow, so the figures keep an edge; over
  dark photos it's unchanged. Each photo also picks where the time sits
  across the top (left, middle or right): the middle unless a side is
  clearly calmer (sky rather than branches) or the subject would stand over
  most of the middle. The time fades out and back in at its new spot during
  the swipe, and the date pill keeps clear of it.
- **Photo Clock order and minute turn.** Photos are shuffled instead of
  played in upload order, and none comes round again until about three
  quarters of the library has been shown; the list of recent photos is kept
  across reloads. Near-copies from the same burst aren't shown back to back.
  The pick leans gently towards the time of day: brighter photos by day,
  warmer ones around sunrise and sunset, darker and warmer ones at night,
  and photos taken around this hour. New uploads still come up next. When
  the minute changes, the old figures dissolve over the new ones, so only
  the changing digit crossfades.
- **Music on the clock.** While AirPlay is playing, the Night / Photo Clock
  shows a small Liquid Glass card in the bottom-right corner: mini album art,
  title and artist. Fixed width; a longer title or artist wraps and the card
  glides taller (or shorter) to fit, and a new track's art and text
  crossfade. Paused, loading or stopped, it fades away. On the Photo Clock
  its glass is the figures' own live WebGL glass (lib/glassDigits.ts, same
  look, light, rim and shadow, bending the photos as they swipe): a rounded
  slab baked once at its tallest (lib/glass.ts `bakePanel`) and drawn
  sliced to any shorter height, so the resize never waits on a bake. Flat
  glass, the hands face or no WebGL keep a CSS glass stand-in. The date pill keeps
  out of that corner while it's up, and the view now carries the
  now-playing data whenever music plays, even under a pinned hero card.

- **Photo Clock: live glass that follows the photos.** The time's glass
  used to be a still, baked over the photo as it sat. A swiping or drifting
  photo slid under glass that didn't move, and the next photo's glass
  swapped in halfway through the swipe. Now the figures' shape is baked once
  a minute (the next minute ahead of time), and WebGL bends both photos
  through it every frame they move (`web/src/lib/glassDigits.ts`). The
  glass's seam travels with the photos', and the minute turns with no wait.
  Without WebGL, the CPU bake still draws it.
- **Photo Clock: iOS-style glass, and a Crystal look.** The rim is built
  from a true distance to the outline, so corners stay round instead of
  squaring off. It's shaped after Liquid Glass: clear in the middle, with
  the bending and a thin two-sided rim light at the edge. Looks are presets
  in `web/src/lib/glass.ts`. Glass now offers Liquid, Frosted, Crystal
  (new: a brighter rim, more colour split, almost no fill) and Flat, in the
  phone menu and in Settings.

- **Display UI & Motion Architecture Polish (iOS/Android Fluidity for 15.6" 1600p 60Hz Display):**
    - **Tactile Initial Card Landing Cascade:** Upgraded the display first-boot entrance from a static fade to a 2D Euclidean spatial cascade (`translateY(16px) scale(0.96) -> 1` with `--ease-spring-snappy` deceleration), where cards land like physical widgets settling onto the display surface.
    - **Hardware-Calibrated Ambient Loading Indicator:** Replaced unstyled static text with a glowing dual-ring pulse indicator tuned for high-DPI displays.
    - **Synchronized Theme Crossfade & View Transitions:** Integrated `document.startViewTransition` on theme changes with CSS property fallbacks on `body` and cards, ensuring backgrounds, text, borders, and shadows interpolate synchronously without color flash or contrast tearing.
    - **Organic Clock View Dissolve & Scale:** Eliminated harsh cuts when entering Night Clock / sleep mode and tapping to wake, introducing a smooth 450ms tranquil dissolve and subtle scaling transition tailored for IPS monitor black levels.
    - **Shared Container Transform on Card Details:** Tapping an expandable card fluidly expands the modal dialog outward from the tapped card tile's exact bounding box with FLIP spring physics, and contracts seamlessly back on dismissal.
    - **Standardized Motion Design Tokens:** Added `--dur-normal (320ms)`, `--dur-slow (700ms)`, `--ease-spring-snappy (cubic-bezier(0.16, 1, 0.3, 1))`, and `--ease-spring-gentle (cubic-bezier(0.22, 1, 0.36, 1))` in `tokens.css`, with automatic 0.01ms zeroing for `lite` and reduced-motion tiers.
    - **Elevation Physics & Dynamic Hero Polish:** Added smooth elevation shadow lifting/settling during card rearranging and synchronized opacity handoff during Dynamic Shuffle hero morphs.
    - **Takeover & Alarm Transitions:** Added spring scale-in and fly-in transitions to Alarm and Recipe takeovers.

- **Mobile Companion Navigation & Performance Polish (UI/UX, 120Hz ProMotion Fluidity):**
    - **Isolated Subpage View Transitions:** Scoped CSS view transitions strictly to `.deck-pages` (`deck-content`) while setting `animation: none` on the stage header and bottom tab bar, ensuring top preview and bottom navigation remain rock-solid stationary during tab switches.
    - **Bidirectional Navigation Detection:** Implemented tab order mapping so navigating right-to-left animates backwards and left-to-right animates forwards with 160ms/240ms native deceleration curves.
    - **Tab Scroll Position Retention:** Retains scroll offset per tab across navigation so returning to Settings or Themes never resets the user's scroll position to the top.
    - **Active Tab Tap-to-Top:** Tapping the currently active tab smoothly scrolls the page back to the top, matching standard iOS native tab bar UX.
    - **Zero-Latency Optimistic UI Updates:** Theme swatch selections and screen toggles instantly update the DOM state, tokens, and pinned live preview within a single 120fps frame before network resolution, with automatic rollback on failure.
    - **Haptic Spring Touch Physics:** Added iOS-calibrated cubic-bezier spring physics (`cubic-bezier(0.34, 1.56, 0.64, 1)`) and active transforms to tabs, chips, swatches, quick pills, switch thumbs, and card items with chevron nudges.
    - **Z-Index Hierarchy & Toast Stacking:** Raised modal scrims to `z-index: 100` and toasts to `z-index: 50` with elevated clearance above the 52px bottom navigation bar, preventing clipped dialogs or hidden toasts.
    - **Reclaimed Subpage Real Estate:** Completely removed obsolete top-left back links across all views in favor of direct tab bar navigation, reclaiming 44px of vertical screen real estate.

- **Photo Management & Deletion with Animated Trashcan Feedback:**
    - **Manage photos companion controls (`/menu#photos`):** Added a dedicated "Manage photos" button to the "Add photos" companion hub alongside the uploader and recently uploaded photos. Tapping toggles manage mode with interactive deletion badges on each thumbnail across the library.
    - **Deletion confirmation modal:** Accessible confirmation dialog displays a preview of the photo being deleted, clearly informing the user that all versions, cutouts, and thumbnails will be permanently removed before executing.
    - **Delightful trashcan deletion animation:** Photo tiles undergo a choreographed sequence where an animated trashcan lid opens, the photo tile crumples and gets sucked down into the can, the lid snaps shut with an impact bounce, and burst particles emit as the tile smoothly collapses.
    - **Exhaustive version and derivative cleanup:** Deleting a photo thoroughly purges the original file, cached display copies, thumbnails, AI depth cutouts, and Live Photo motion video clips on disk.

- **Mobile Companion Overhaul & iOS Standalone PWA ("Add to Home Screen").**
    - **Pinned WYSIWYG Stage Header:** Miniature preview of the physical display stays persistently visible at the top while scrolling through settings and themes, allowing immediate visual feedback when tweaking swatches, clocks, and display modes.
    - **Ergonomic Bottom Tab Bar:** Replaced cumbersome top-left back navigation with a fixed 5-tab thumb-friendly navigation bar (`Look`, `Cards`, `Photos`, `Alarms`, `Device`) designed specifically for one-handed operation on modern flagship iPhones (iPhone 17 Pro, 18 Pro Max).
    - **Decoupled Phone Companion Dark Mode:** Decoupled the phone interface's color scheme from the physical display's theme. Phone dark mode persists in `localStorage` and a 1-year cookie (`pineda_menu_dark_mode`) with zero flash of light on boot, even if the living room display is set to a bright daytime theme.
    - **Full Edge-to-Edge Standalone iOS Support:** Added PWA web manifest (`/manifest.json`), touch icons (`/apple-touch-icon.png`, `/apple-touch-icon-precomposed.png`), and `black-translucent` status bar support. Safe-area insets (`env(safe-area-inset-top)` and `env(safe-area-inset-bottom)`) ensure perfect clearance of Dynamic Island and the home indicator pill bar in zero-button standalone mode.
    - **In-App Standalone Navigation Guard:** Internal navigation uses hash routes and intercepts links to keep users seamlessly inside the fullscreen standalone web app without kicking them out to Safari.

- **Minimal Photo Clock Enhancements & Customization.**
    - **Stacked & Row Digits Layout (`layout`):** Choose between clean horizontal `12:45` single-row display or 2-line stacked digits (`12` over `45`, without colon) ideal for portrait framing, vertical displays, and edge-heavy photos. Integrated with multiline liquid glass baking and intelligent 4-digit occlusion depth tucking.
    - **Ken Burns 3D Spatial Parallax Drift (`drift`):** Gentle 1.00× → 1.04× background zoom across 30 seconds paired with a slower, anchored foreground subject cutout (1.00× → 1.015×), creating an authentic stereoscopic depth effect running purely on the GPU compositor at 60fps.
    - **Soft Gallery Crossfade Transition (`transition`):** Added a serene 1.2s cross-dissolve alternative (`transition: "fade"`) to the 0.85s carousel swipe curve (`transition: "swipe"`), with smooth halfway glass frost and cutout handoff.
    - **Memory Whisper Context (`whisper`):** Subtle context capsule softly fades in 3s after photo arrival, displaying authentic camera EXIF capture time (e.g., `October 2021 · 5 yrs ago`), lingers for 5 seconds, and softly dissolves into the photo.
    - **Weather in Corner Date Capsule (`weather`):** Current temperature and condition emoji glyph subtly appended into the existing floating date capsule (`Thu, Oct 15 · 72° ☀️`) with no added visual clutter or widgets.
    - **Analog Fine-Art Film Grain (`grain`):** Adjustable 0% to 25% organic film grain texture overlay softening digital LCD glare with zero per-frame rendering overhead.
    - **Phone Menu & Settings UI Controls:** Added live reactive switches, segmented selectors, and range sliders with concise, clear explainers in the phone menu (`GET /menu` under Clock only) and the dashboard Settings sheet (`Night & sleep` → `Photo clock`).

- **Dynamic Shuffle & Ambient Card Rotation Loop.**
    - **Hero card spotlighting:** Every active dashboard card takes turns expanding into the hero spotlight for a configurable dwell time (10s, 15s, 30s, or 60s; default: 15s).
    - **Compositor-only 60fps FLIP animations:** Expands cards from their source grid tiles into the hero slot and returns them home seamlessly via Web Animations API (`transform: translate3d(...) scale(...)` + `opacity`) without triggering grid reflows or layout shifts.
    - **Photo card exemption:** In Dynamic Shuffle mode, the small photo grid card is omitted (the full-screen Photo Clock handles photography), establishing the clock as the default anchor hero.
    - **Hands-free ambient cycle (Option C):** When running the full-screen Photo Clock, screens automatically wake into the card dashboard every N minutes (2m, 5m, 10m, or 15m; default: 5m) for `peek_s` (default: 60s) before returning to photos.
    - **Unbroken rotation queue:** Remembers card queue progress in `localStorage` across dashboard sessions and wake cycles so screens never repeat the same cards.
    - **Hero view upgrades:** Upgraded 8 built-in cards with dedicated, glanceable Hero layouts: `indoor_climate` (thermostat dial, HVAC pill, humidity grid), `moon` (celestial hero glyph and illumination), `timer` (large countdown digits and active badges), `forecast` (7-day extended forecast grid), `calendar` (agenda layout with week columns), `on_this_day` (full-resolution memory photo), `traffic` (traffic cam feed and status chips), and `phrase` (display typography with pronunciation).

- **MCP server at `/mcp`.** A voice assistant (Antigua) drives the display
  through MCP tools instead of REST: status, themes, now showing, takeovers,
  timers, restart/reboot and the cameras. It speaks the stateless 2026-07-28
  protocol over Streamable HTTP. Every call needs a client's bearer token
  (only its SHA-256 is in the config) with the tool's scope, and each call is
  written to `mcp_audit.db`. `pineda-web mcp-token <client>` makes a token. Spec
  and roadmap (faces, LLM tool calling, events): `docs/MCP.md`.
- **The camera card balloons up full screen.** It inflates out of the
  bottom-right corner in 1.4 s and shrinks back there when it's done. While
  the video connects, the camera's last snapshot sits blurred and dimmed
  behind a progress ring with a guessed percentage; the live picture fades in
  over it. "LIVE" shows only once video is playing.
- **This server runs the camera livestream.** With `[cameras] ha_url`, the
  Eufy livestream starts in Home Assistant when a camera card goes up and
  stops the moment it comes down. The video relay waits for the start and
  retries go2rtc's early errors. A camera put up over a recipe sets the
  recipe aside and brings it back afterwards.
- **Documentation audit & continuous AI coder synchronization rules.**
  Comprehensive audit of all project documentation against active codebase.
  Added workspace root `AGENTS.md` and `.agents/rules/docs-maintenance.md`
  establishing a hard rule and Codebase-to-Documentation Mapping Matrix so any AI
  coder or human contributor updating code in a commit must update the matching
  docs in the same turn. Updated `CONTRIBUTING.md` with standing synchronization rules.

- **A smoother, livelier Photo Clock swipe.** The next photo now comes in
  quick, eases off, meets the edge and bounces back about 20 px before
  settling, in 0.85 s (a CSS `linear()` curve, still a compositor-only
  transform). Each swipe keeps 60 fps in a Pi-speed test (8–12× CPU
  slowdown) where it used to drop to 11–16 fps. The glass was being re-baked
  every second, not every minute (the clock's `parts` is a new object each
  tick); it now bakes once a minute, and the next photo's glass is baked,
  and its pictures decoded, before the swipe starts, so nothing heavy runs
  while photos move. The glass's drop shadow is baked into it instead of
  being a CSS filter redrawn every frame. The date pill fades out during the
  swipe and comes back in the new photo's clearest corner, so its backdrop
  blur isn't redrawn over the moving photos. Bundle budget 109 → 110 kB.
- **Photo Clock glass opacity, live.** Settings → Night & sleep swaps the
  four-step Fill choice for a **Glass opacity** slider (0–100 %, from clear
  glass to milky). The baked glass now uses the whole range, so each step
  shows. **Preview** opens the Photo Clock full screen with the opacity,
  glass and size controls on top, so each change shows as you drag. The
  phone menu's Clock sheet has the same slider and glass choice, and the
  screen follows as you move it. The Photo Clock's settings are now kept on
  the server for each screen (`photo_clock`) instead of in the kiosk's
  browser, so any screen's Settings can change them. Settings the kiosk
  already had are moved to the server the first time it connects.
- **A rebuilt Settings sheet.** Every section now uses the same controls
  (labelled rows with a one-line explanation, switches, segmented choices),
  shows its current state under its title, says who it applies to (the
  house, a profile, one screen, or this device), and ends with **Reset to
  defaults**, which spells out what it will reset first. A toast confirms each
  save or says why it failed. Sections: Appearance, Time & weather, Cards &
  layout, Photos, Night & sleep, Timers, Accessibility, Screens & profiles,
  Backup & server, Help. With more than one screen, **Settings for** at the
  top edits another screen — the way to reach a locked wall kiosk.
    - **Time & weather:** 12- or 24-hour time; the date under the clock full,
      short or hidden; "Find my location".
    - **Appearance:** an accent colour over any theme; **After sunset** (the
      theme's own night colours, no change, or any other theme); the
      background image on every theme, not just Liquid Glass; a clock face
      for every screen on the profile.
    - **Cards & layout:** turn cards off per screen; a large-card pin per
      profile as well as per screen; **Rotation speed** (relaxed / normal /
      brisk) for the quote, phrase, news, traffic and camera cards; **Hide
      topics** skips headlines and quotes mentioning chosen words.
    - **Photos:** hold time (10 s – 5 min), order (yours, newest first,
      shuffle), framing (fill or whole photo), and guest uploads allowed,
      held for approval, or off.
    - **Night & sleep:** night-clock start times for weeknights and weekends
      and an end time (any hour, including before midnight), how long a tap
      shows the dashboard, and dimming on a schedule.
    - **Timers:** one-tap presets, and a chime, bell or beep (per device) when
      a timer ends, on every screen.
    - **Screens & profiles:** copy another screen's settings; the settings
      button, mirror and removal (with a confirm) per screen.
    - **Backup & server:** download every setting as a file and restore it.
    - API: `GET /api/config/backup`, `POST /api/config/restore`,
      `POST /api/config/reset`, `POST /api/devices/{id}/copy-from`,
      `GET /api/photos/pending`, `POST /api/photos/{name}/approve`,
      `POST /api/photos/library` (the owner's upload, past any guest policy).
      `ViewModel.prefs` carries the formatting, timing and night-schedule
      preferences to each screen.

### Fixed

- **Photo Clock: the person no longer shows twice.** With depth on, the
  subject cutout drifted less than its photo (a parallax) — but the subject
  is still in the photo underneath, so the two slipped apart over each
  30 s hold, leaving a ghost outline and a doubled person. The cutout now
  drifts exactly with its photo, on the photo's animation clock.
- **Replaced `BaseHTTPMiddleware` with pure ASGI middleware.** FastAPI's
  `@app.middleware("http")` wraps handlers in Starlette's `BaseHTTPMiddleware`,
  which synthesizes an empty body chunk upon client disconnect. When browsers
  aborted in-flight photo downloads or switched to camera streams, `h11` raised
  `LocalProtocolError: Too little data for declared Content-Length`. The correlation
  ID, authentication, and standby redirection middlewares now use pure ASGI callables,
  completely eliminating these spurious tracebacks.
- **Graceful shutdown on SIGTERM.** Added `timeout_graceful_shutdown=5` to Uvicorn
  and `TimeoutStopSec=15` to `pineda-web.service`. Persistent SSE clients (`/api/stream/{device_id}`)
  previously caused Uvicorn to wait indefinitely for connections to close, resulting
  in a 90s systemd timeout and SIGKILL. The server now cleanly terminates long-lived
  connections and runs lifespan cleanup in < 5 seconds.
- **Quieted expected camera warmup logs.** In `logging_config.py`, the `httpx` logger
  is now set to `WARNING` level unless debug logging is enabled. This silences
  both the expected HTTP 500 retry logs while battery cameras warm up their P2P livestreams
  and high-frequency routine data poll logs.
- **Cleaned up `pineda-web-guard` boot warning.** The `ExecStartPost` and `ExecReload`
  nftables hooks now verify `/sys/fs/cgroup/system.slice/cloudflared.service` exists before
  adding it to `tunnel_units`, preventing `Could not parse cgroupsv2 path` errors when the
  system boots before cloudflared starts.

- **`test_display_tools_are_fast` asserted 5 ms p50; the spec budget is 8.**
  `docs/MCP.md` sets read-only display tools at p50 ≤ 8 ms. Loopback here
  measures 1–2.4 ms, but shared CI runners land around 6.5 ms, so main's CI
  failed on hardware rather than on a regression. The test now enforces the
  documented 8 ms.

- Changing units, location or the countdown in Settings now survives a
  server restart (kept in `<state_dir>/household.json`, which the standby
  sync already copies; `config.toml` is left alone).
- Clearing a screen's blackout times actually clears them.
- Saving the traffic card's camera list no longer empties it.
- The photo card's "Seconds per photo" option, which the slideshow ignored,
  is gone; Photos → Show each photo for replaces it.

- **Fonts, and themes that come with one.** A font picker (kiosk Settings →
  Display, and the menu's Themes page) sets the type for everything but the
  clock and keeps it across theme changes. Twenty-five faces, all SIL OFL,
  Latin subsets with Spanish accents: grotesks (Google Sans Flex, Atkinson
  Hyperlegible Next, Zalando Sans, Geist, Mona Sans, Inter, Instrument Sans,
  Hanken, Schibsted, Host Grotesk), rounded and display faces (Parkinsans,
  Funnel Display, Unbounded, Bricolage, Fredoka), serifs (Instrument Serif,
  Young Serif, Playfair, Newsreader), Geist Mono, Caveat handwriting, and
  pixel faces (Pixelify Sans, Jacquard 24's pixel blackletter), plus Roboto
  and Aileron. **Make your own** now has a Font row too, so "Sunday Morning"
  can be its colours _and_ Young Serif.
    - `Profile.font` (`PATCH /api/profiles/{id}`, `""` clears it) wins; when
      it's unset, a theme's own `Theme.font` applies; otherwise the theme's
      usual type. `POST`/`PUT /api/themes/custom` take an optional `font`.
    - Antigua needs no change: it reads `/api/themes` fresh and sets the
      profile's theme, so "switch to the Sunday Morning theme" brings the font
      along, and switching to a built-in theme drops it. A profile-wide font
      still outranks a theme's, so saving a theme with a font in the menu
      clears the screen-wide one.
    - Instrument Serif, Young Serif and Jacquard 24 come in one weight; bold
      in them is synthesised.
- **The news card**, in place of did-you-know. The server reads public-service
  and independent outlets' RSS feeds (NPR, BBC, PBS NewsHour, Al Jazeera, The
  Guardian; NASA, ScienceDaily, Mongabay, Reasons to be Cheerful and Positive
  News for good news; Houston Public Media, Houston Landing and KHOU for local)
  and sorts the stories into **beats**: US, World, Good news and Houston out of
  the box. Each beat is its outlets, the topics that pull a story in (`AOC`,
  `midterm*`, `ICE` — capitals match only capitals, so not an ice storm), the
  ones that keep a story out, a weight and a maximum age. A beat gets its
  keyword matches first, then the feeds' freshest when matches are thin; no
  outlet takes more than two of its slots, and the same story from two outlets
  shows once. The card takes the beats in turn.
    - Every story sits over **its own picture** — the feed's, or the article
      page's share image (outlets' stand-in logos are skipped) — shrunk and
      blurred on the server, so the Pi shows a ~10 KB finished JPEG with no CSS
      blur. Pictures are held in memory only while their story is on screen
      (`GET /api/news/{id}.jpg`). A scrim in the picture's own colour keeps the
      headline readable.
    - The QR opens the article at the outlet with its tracking tags removed —
      never a redirect, which is why Reuters and AP (no direct-link feeds) are
      not offered.
    - **Quiet hours** (10pm–5am by default): nothing is fetched; the card keeps
      cycling what it has. **Soften mornings** (5–8am by default) leaves out
      headlines built around deaths and attacks.
    - Beats are edited in the phone menu's card settings (and the tablet's
      Settings sheet): feeds as checkboxes, topics as comma lists, plus any
      other RSS address. A change re-sorts the stories already in hand at once.
- Saving a card's settings now polls its provider straight away instead of at
  its next turn.

### Removed

- **The did-you-know card.** Saved layouts move its slot to the news card on
  startup.

### Changed

- **The two QR codes sit in opposite corners, on frosted plates.** The
  photo card's "Settings" code moves to its top-left corner (label beneath),
  and the kiosk shows news in the bottom-right cell so its "Read" code takes
  the opposite corner. Both codes now sit on a translucent white plate
  instead of solid white, so the photo or story picture shows through
  while they still scan reliably.
- **The QR codes lose their white box.** The photo card's "Settings" label
  overflowed its badge; now the label is white type on a dark fade out of the
  photo's corner (a gradient, not a blur, so the Pi's crossfade stays cheap),
  and only the code keeps a thin white quiet zone for scanning. The news
  card's "Read" code matches, with its label up to caption size.

- **The phone menu is a hub now.** `/menu` (the photo card's QR) opens on a
  home page instead of one long scroll: the live miniature of the screen,
  "Your screen" with a one-line summary, a quick-access row (**Timer**,
  **Alarm**, **Clock only**) and four big buttons — **Themes**, **Add
  photos**, **Settings**, **Device** — each showing something current (the
  theme's colours and name, how many photos there are, whether the screen
  is healthy). The three pages behind them are picked by the URL hash
  (`#themes`, `#settings`, `#device`), so the phone's back gesture works;
  old `/menu#look` links (the `/settings` redirect) now land on `#themes`.
    - **Themes**: the theme swatches, "Make your own", the clock face and the
      Liquid Glass background picture.
    - **Settings**: "Arrange this screen" first, then card settings, then the
      Night section.
    - **Device**: health for the screen's Pi and the server, then the PIN-gated
      restarts.
- **Card settings are a grid of this screen's cards.** The long alphabetical
  accordion — every card, each labelled "On this screen" / "Not on this
  screen" — is replaced by chips for just the cards on this screen that have
  something to set, in the order the screen shows them, each dotted with its
  theme colour. Tapping one opens its settings in a sheet. Cards that aren't
  on this screen fold away under "Not on this screen (n)".
- **"Arrange this screen" moved up**, out of the old Cards section to just
  above the theme picker (and now leads the Settings page).
- **The night clock can be switched off, or held on.** The small-hours clock
  (Mon–Fri 0–5am, Sat/Sun 2–5am) was always on; each screen now has a **Night
  clock** switch (on by default, same as before) and, under it, **Keep the
  clock on**, which shows the clock right away, day or night, until it's
  switched off. New device fields `night_clock` / `night_clock_hold`, passed
  through the view model; switching the night clock off releases a held
  clock. **Clock only** on the menu's home page is the same hold.
- **Alarms show when they go off, not a countdown.** Wherever a running timer
  appears (the timer card, the home-cams pill, the moon & climate cluster),
  an alarm reads "7:00 AM" instead of "480m00s".
- **The photo card's QR badge says "Settings"**, so a guest knows what it's
  for before scanning.
- **The layout builder only offers recently seen screens** (the last 30 days),
  each labelled with its size: the live server had 182 paired devices, nearly
  all long-gone browser tabs called "Screen".

### Removed

- **The brightness slider.** Every screen runs at full brightness; the menu's
  Screen section became **Night** (night clock, keep the clock on, go dark
  overnight). The `brightness` device field and the dimming overlay are
  still there for anything that sets them through the API.

### Fixed

- **The dashboard's service worker no longer claims server pages.** Its
  navigation fallback now skips `/menu`, `/upload`, `/connect` and `/api`, so
  a browser that has opened the dashboard (or the layout builder) over a
  secure origin is never handed the dashboard in place of the phone menu.
- **Dry-day radar gap.** A hidden radar now leaves the grid, so the last card
  (did-you-know on the kiosk) stretches into the gap instead of an empty cell.
  It only keeps its empty slot when now-playing would be the card stretched.
- **Cyclers froze on the first item.** Every SSE view-model push re-evaluates
  a card's `facts.length`-style `count` prop with a fresh array identity, and
  a raw getter prop has no value check — so the Cycler's effect restarted
  and reset to item 0 on each push, which lands every few seconds. No
  rotating card (affirmations, phrases, did-you-know facts) ever outlived one
  dwell. The Cycler now routes `count` through a derived, which only
  invalidates when the number itself changes.

### Added

- **A live miniature of the screen on the phone menu.** The sketch at the top
  of `/menu` is now the real dashboard, running read-only in an iframe on
  the phone and scaled to the miniature's width — same cards, same photo,
  same clock, updating live from the same stream the screen reads. It costs
  the Pi nothing (the phone does the drawing) and the server one more SSE
  connection. It fades in over the old sketch once it has connected, with a
  small "Live" badge.
    - `/?preview=<device id>` is the dashboard's read-only mode: it never pairs
      the phone as a screen, never writes localStorage, never reports what it
      shows, and hides the gear and status pill.
    - A screen's clock face, Pi mode and text scale live in its own browser
      (launch-URL flags and localStorage), so the dashboard now reports them —
      `POST /api/now-showing/look`, open like the other now-showing reports —
      and `GET /api/now-showing?device_id=` returns them as `look` for the
      preview to copy (`forceScale` pins the text scale).
    - The preview's photo card doesn't run its own slideshow: it follows the
      photo the screen last reported, crossfading when the screen does.
- **Device health on the menu.** The new **Device** page shows, for the
  screen's Raspberry Pi and for the server: how busy it is in plain words
  (Relaxed / Steady / Busy / Overloaded, with the load and core count
  underneath), memory in use, free storage, temperature (warm at 70 °C, "hot
  enough to slow itself down" at 80 °C) and how long it's been running,
  refreshed every 5 seconds while the page is open. A screen that hasn't
  reported for three minutes says when it was last heard from.
    - `pinedaview.system.local_stats()` reads `/proc` and `statvfs` — a few
      tiny file reads.
    - The Pi's AirPlay bridge (`pineda-airplay-bridge`) publishes its own stats
      once a minute as a retained `<topic>/stats` MQTT message; the server's
      MQTT bridge keeps the latest, and `GET /api/system` returns
      `{server, screen}`.
- **Alarms.** **Alarm** on the menu sets a time of day (with an optional
  label) — tomorrow if that time has already passed today — and lists the
  ones set, each cancellable. When one goes off, every screen shows a
  full-screen **alarm takeover** (new takeover `kind: "alarm"`): the label,
  the time set large in the clock's Fraunces, and a slow breath of the
  theme's accent behind it (opacity only; still under the Lite tier and
  reduced motion). It stays up for ten minutes, over the night clock too,
  until it's turned off — by a tap on a touchscreen, or **Turn off the
  alarm**, which appears on the menu's home page while one is ringing.
    - Timers gained `kind: "timer" | "alarm"` (`POST /api/timers` takes it);
      `TimerService` calls an `on_fire` hook, and the runtime puts up the
      alarm takeover when an alarm fires. Plain timers behave as before.
    - Alarms are in memory, like timers: a server restart before one goes off
      forgets it. There's no sound.
- **Make your own theme.** The theme picker ends with a **Make your own**
  tile: name it, pick a background, a highlight and colours for most cards,
  the clock card and the quote card, watching a live preview; the writing on
  top picks itself (light or dark, whichever contrasts better), so the
  theme stays readable whatever the colours. Saving applies it straight
  away. Themes you made show an **Edit** link; one can be deleted once the
  screen isn't using it.
    - Stored in a new `custom_themes` table and served in `/api/themes`
      alongside the built-in ones (`custom: true`).
      `POST /api/themes/custom`, `PUT`/`DELETE /api/themes/custom/{name}`
      (admin paths; delete answers 409 while a profile uses the theme).
    - The view model carries `theme_rev`, which bumps on every save, so live
      screens fetch the theme list again and repaint in the edited colours
      without a reload.
- **Arrange this screen — the layout builder.** `/layout?screen=` (from the
  menu) gives one screen a hand-placed layout, Lego-style: every card is
  **Small** (one cell), **Medium** (two cells wide) or **Large** (the big
  spot, pinned top-left or top-right; at most one). Small and Medium cards
  click into the first free spot in order, so nothing is placed freeform
  and a layout can't get messy; free spots show as studs on a baseplate.
  Drag a card onto another and the two trade places (the shape stays put);
  **Earlier** / **Later** move a card along the order; the × on a selected
  card, or "Remove … from the screen", takes it off, with an undo. Cards
  come back from an **Add a card** tray.
    - Edits are a draft until **Save** (with an undo toast); undo/redo, and
      **Undo all** (it used to say "Discard", which read like "discard this
      card") goes back to what's on the screen.
    - **Earlier layouts** brings back any of the last 10 saved; **Copy to
      another screen**; **Let the screen arrange itself** returns to the
      automatic layout.
    - Warns before the photo card (and with it the settings QR) comes off,
      when the photo would be too small for the QR to scan, and about cards
      that would come out very small, short or narrow on the real screen.
    - The server keeps the layout in `devices.grid` (a column count plus a box
      per card) with a `layout_history` table: `PUT /api/devices/{id}/grid`,
      `GET /api/devices/{id}/grid/history`. The biggest box is the hero
      (countdowns and weather alerts still take it), and nothing reflows — a
      card with nothing to show today leaves its spot empty. Screens without
      a grid keep the automatic `card_stack` flow.
    - It began as a free drag-and-resize snap grid; on a phone that was fiddly
      and messy, so it became the brick model above. The saved format didn't
      change.

- **The did-you-know card.** A fact-of-the-day for grown-ups: the server polls
  Wikipedia's live "Did you know" feed — the curated hooks the encyclopedia
  itself rotates onto its main page, a fresh set a few times a day — and the
  card cross-fades through the current 5–9 facts (a ~24s dwell, cycling dots
  off to keep the card quiet), each stated plainly ("... that tardigrades can
  survive the vacuum of space?" reads "Tardigrades can survive the vacuum of
  space."). An eyebrow tags the fact's topic (space, nature, medicine,
  science, history, …) from a keyword read, and a QR in the corner opens the
  article the fact promotes — scan to read more. `fetchHosts` pins it to
  `en.wikipedia.org`; a dead network leaves the last good set, marked stale.
- **Home cameras card, in the moon & indoor climate card's place.** With
  `[cameras] snapshots_dir` set, the `home-cams` mini card shows the
  doorbell and garage photos Antigua takes every so often (one at a time,
  10s each), served from `/api/home-cams/{name}.jpg`. A battery under
  Antigua's warning level puts a red "Battery 17% · charge it soon" note on
  that camera's photo; a running timer shows as a pill in the corner.
  `moon-climate` is retired (in the default `disabled_cards`): startup puts
  `home-cams` in its slot on every saved stack.
- **Camera takeover — a live doorbell or garage camera, full screen.** A
  takeover with `kind: "camera"` names a camera from `[cameras.streams]` and
  plays it from `/api/cameras/{name}/stream.mp4`, a relay of go2rtc's
  fragmented MP4 that answers only while that camera's takeover is up (the
  server has no auth). Beside the video: the title and a caption Antigua
  changes with `PATCH {caption}` ("Identifying…", then who it is). Antigua
  starts and stops the camera's livestream itself.
- **Full-screen takeover — the first full-screen card.** `PUT /api/takeover`
  covers every screen with one card until `DELETE /api/takeover` or its
  `seconds` (default 120) run out; the view model carries it as `takeover`.
  The one kind so far is a recipe (title, source, servings, time, grouped
  ingredients, numbered steps), drawn in the theme's colours and fonts with
  the text sized to fit and a bar draining along the bottom. Antigua puts up
  the recipe it's reading, and `current_step` highlights the step it's
  reading (`PATCH /api/takeover` moves it without re-showing the card).
- **The recipe follows along.** Once the steps start, the recipe card shows
  the step being read as large as it fits, with the one before above it and
  the one after below, smaller and dimmed; "next" slides the ladder, a jump
  crossfades, and a dot per step shows how far along it is. The ingredients
  shrink to a rail that lights the lines the current step uses. Before the
  steps, the list fills the screen beside a preview of step 1, lighting the
  line being checked or asked about. New card fields: `stage`,
  `current_ingredients`, `checked`, `skipped` and `swaps` (struck through,
  "→ coconut milk"). `PATCH /api/takeover` now changes only the fields it's
  sent.
- **How-to guides on the recipe card.** A card with `kind: "howto"` reads as
  a household guide ("How to" over the title, "You'll need" over the
  supplies), and its `caution` line (power tools, ladders, chemicals) stays
  in the footer the whole time it's up.
- **Voice-assistant hooks (Antigua).** `GET /api/now-showing` says which
  photo and quote each screen has up (the Photo and Traffic/quote cards
  report every swap to `POST /api/now-showing`, open like guest photo
  uploads) with the photo's EXIF date, the quote's author and year, and the
  day's Spanish phrase. `PUT /api/timers/sync/{source}` mirrors another
  system's running timers here, and the moon-climate mini card turns 2×2
  while one runs: the soonest in the bottom-left quadrant, "+N" for the rest.

- **The calendar card, Google and/or Apple.** Connects entirely from a phone —
  scan the QR on the (blocked) calendar card, or visit `/connect-calendar` /
  `/connect-apple-calendar` directly. Google uses OAuth 2.0 (Authorization
  Code + PKCE, read-only `calendar.readonly`) via a small static "bounce" page
  the operator hosts, since Google requires an HTTPS redirect URI a bare LAN
  device can't offer on its own; see `docs/INSTALL.md#calendar-google--apple`
  for the five-minute Google Cloud setup. Apple/iCloud uses CalDAV over HTTP
  Basic auth with an app-specific password — no OAuth exists for iCloud, so
  that's the whole "connect" step. Both list every calendar the account can
  see, including ones shared with you, and revisiting the connect page once
  already connected refreshes that list in place (no re-auth) so a
  newly-shared calendar shows up on its own. A `type` tag on each saved
  calendar keeps the two backends from clobbering each other's selections.
  Card scales `strip` (a compact agenda) up to `hero` (day/week/month, opt-in
  via the usual `hero_card` pin) — see `CARD_MANIFEST.md` for the settings.

- **Remote restart, from the photo card's QR.** The QR now opens `/menu`, a
  small switchboard (photos, theme, **Restart display** / **Restart
  Raspberry Pi**) instead of dropping straight into the uploader. The
  hardened service account can't `sudo`, so the buttons reach systemd over
  D-Bus via a polkit rule (`packaging/pineda-restart.rules` — the `.deb`
  installs it automatically; manual setups need one `install` + a polkit
  restart, see `docs/INSTALL.md`). A phone-sized theme/wallpaper sheet
  (`/settings`) is linked from the same menu.

- **Split-host `[control]`.** The server no longer has to run on the same
  box as the kiosk it's displayed on — see
  `docs/OPERATIONS.md#running-the-server-on-a-different-box-than-the-kiosk`.
  When it doesn't, the QR-menu restart/reboot buttons need `[control]`
  configured (`host`/`user`/`ssh_key`) so they SSH to the actual kiosk
  device instead of acting on the server's own host; a forced-command
  wrapper on the kiosk side (`packaging/pineda-control-wrapper.sh`)
  restricts that key to exactly the two actions the buttons issue. Unset by
  default — a single-device install is unaffected.

- **Pin the hero card.** A profile (or a single device) can now set `hero_card`
  to override the automatic hero pick — Settings › Devices › **Hero card**
  (Automatic / any card in that screen's stack). A now-playing / countdown /
  alert takeover still wins. Additive on `Profile` and `Device` (openapi regen).

- **The indoor-climate card.** A new built-in polls the home's AC telemetry
  server (`ac-data-server` on the primary, port 8321, read-only) every ~90 s and
  shows the indoor temperature with humidity, setpoint, outdoor temp, and the
  compressor's last 30-min runtime. Values are normalized to SI server-side
  (the client formats per unit, like the weather card). The provider degrades
  the same way every other one does: on a bad payload it raises and retries,
  and the store keeps its last good value (the card just goes stale).
  `permissions.fetchHosts` pins it to `192.168.1.10`.

- **The affirmation and phrase cards cycle again.** Bringing back the legacy
  app's rotation: the server now sends the day's _set_ of ~5 quotes
  (`dailyContent.affirmations`, deterministic and still honouring the 60-day
  no-repeat window on the lead quote), and a shared `Cycler` component
  cross-fades the affirmation card through them (~27s) and the phrase card
  through its four languages (15s, matching the old `PHRASE_CYCLE_SECONDS`),
  each with a row of cycle dots. Lite / reduced-motion swap hard instead of
  fading. `dailyContent.affirmation` (singular) stays for older clients.

- **Album art on the Now-playing card.** The MQTT bridge now understands
  shairport-sync's `publish_parsed` fields (title / artist / album / genre /
  year) and `publish_cover` (the album-art JPEG on `…/cover`, held in memory
  and served at `GET /api/nowplaying/cover`). The card shows the cover, and
  fills the screen with it as the hero while music plays. `docs/NOW_PLAYING.md`
  covers the shairport-sync config.
- **Now-playing animations.** The cover crossfades and the text slides in on a
  song change; the cover springs down and dims when paused (lock-screen style);
  a small equalizer animates beside "Now playing" and disappears when paused.
  All tied to `--dur-mid` so Lite / reduced-motion make them instant.

### Fixed

- The Now-playing bridge now handles shairport-sync's plain `playing` / `active`
  topics, ignores stale retained `play_*` events (they were wiping a live
  track), keeps the track visible while paused, and re-resolves card readiness
  when the broker connects (the card was staying greyed). `now-playing` is in
  the default card stack.

### Changed

- **The weather card is now a three-page rolodex.** Replacing the single
  front/back flip, it cross-fades on a dwell timer (~13s, with cycle dots)
  through: **Now** (conditions, place, today's high/low, feels-like, wind,
  humidity, UV) → **Later today** (the 3-hourly walk through the rest of the
  day, rolling into tomorrow once today runs out, with rain-chance and
  sunrise/sunset) → **Next 3 days** (the daily outlook with a shared hi/lo
  range bar, warm-to-cool tinted). This folds the old standalone forecast
  strip into the one card; radar stays on its own card. Hero and tile render
  the same three pages, tighter on the tile.
- **Weather now comes from Open-Meteo** (keyless, structured, reliable)
  instead of wttr.in. The provider geocodes the configured location by name
  (unless it's already `lat,lon` or the config pins coordinates), pulls
  current + hourly + daily, maps WMO codes back to the glyph set the client
  already knows, and trims the hourly feed to a ~24h 3-hourly walk (not the
  raw 96-row wall). It still surfaces `coords` + `place` for the
  air-quality / alerts / radar providers to follow. `fetchHosts` →
  `api.open-meteo.com`, `geocoding-api.open-meteo.com`.
- **Night-aware weather glyphs.** Hourly slots (and the current conditions)
  carry an `isDay` flag now; a clear or partly-cloudy slot after dusk shows a
  moon instead of ☀️, so a 3am forecast row reads right. Rain-chance shows a
  small 💧 in a calmer colour instead of the old sage-green percent.
- **The clock tile echoes the hero.** Its non-hero face is now the "stack"
  composition shrunk to fit — hour over minutes in Fraunces, no colon, a
  quiet date line — instead of the plain one-line time.
- **The page cycler pauses on a closer look.** Weather / affirmation / phrase
  stop their dwell timer while a pointer is over the card or focus is inside
  it (so the detail view doesn't flip away mid-read) and while the tab is
  hidden; the weather hero's pages also drift up slightly on the turn rather
  than a straight dissolve.
- **The photo frame owns the hero slot; the clock drops to a tile.** Family
  photos fill the big 2×2 cell now, and the time moves to a normal grid tile
  (its compact face). When a screen has no photos the clock keeps the hero,
  and a now-playing / countdown / alert takeover still overrides both.
- **Settings reorganized.** The six equal tabs are now labelled, collapsible
  sections (Display · Content · Cards & layout · Accessibility · Photos · This
  screen · Server · Help) with a search field that filters and auto-expands
  matching sections. Theme and background image moved to their own **Display**
  section; a "Rearrange the card layout" button lives under **Cards & layout**.
- **Photo editor.** Tap a thumbnail to rotate it 90°, move it up/down in the
  slideshow order, use it as the Liquid Glass background, or delete it. Photos
  now carry an explicit `sort` order (`POST /api/photos/reorder`), and
  `POST /api/photos/{name}/use-as-wallpaper` hands a photo to the wallpaper.
- Tests: `photos_dir` is now sandboxed per test (it was writing to the real
  `data/photos`).

### Accessibility

- **Accessibility settings panel.** Motion (Auto / Standard / Lite, persisted
  per device), Reduce transparency (drops the glass blur, opaque cards),
  Larger text, High contrast, and Announce updates (speaks alerts / now-playing
  to a screen reader). Each also honours the matching OS media query
  (`prefers-reduced-transparency`, `prefers-contrast`) as a floor. The `-soft`
  / `-faint` text tiers are now derived in CSS so High contrast can strengthen
  them.

- **Modals are real modals.** The setup wizard, Settings sheet, and card
  detail views trap focus, return it to the trigger on close, close on Escape,
  and mark everything behind them `inert` (`use:modal`).
- **Keyboard layout editing.** Tab on the dashboard offers a "Rearrange cards"
  button; Arrow keys then move the focused card, with each move announced.
  Cards with no tap action are no longer spurious tab stops.
- Settings tabs are a proper tablist (Arrow-key navigation). The connection
  status is a polite live region. The word-of-the-day card marks each
  translation with `lang` (and `dir="rtl"` for Arabic). Decorative glyphs are
  `aria-hidden`; icon buttons have labels; standalone touch targets are ≥44px;
  the focus ring gained a contrasting halo. `docs/ACCESSIBILITY.md` added.

### Added

- **Liquid Glass theme.** Frosted translucent cards floating over a wallpaper,
  with the top sheen and specular rim ported from the Pi's
  `_draw_liquid_glass_chrome`, concentric 28px corners, and the system SF type
  stack (real SF on Apple devices, zero bytes). Themes now carry a `surface`
  field (`solid` / `glass`); the client switches the whole card treatment from
  it. The backdrop blur is tied to a token the Lite tier and reduce-motion drop
  to zero while making the fill opaque, so it stays readable on weak hardware.

- **Custom Liquid Glass background.** Settings → Content → Background image (only
  shown when a glass theme is selected): upload any JPEG/PNG/WebP and the panes
  float over it; leave it empty for the built-in dawn gradient. `PUT`/`GET`/
  `DELETE /api/wallpaper`, and a `wallpaper_rev` on the view model so a new
  upload repaints live displays without a reload.

- **Scan-to-add-photos.** The photo card now shows a QR in the corner (and a
  full-card QR when the frame is empty) pointing at a new standalone `/upload`
  page — a tiny self-contained document, not the SPA — so anyone on the LAN can
  add photos from their own phone. `POST /api/photos` is exempt from
  `write_token` for this; rotate and delete still require it.

- **Photo card animations ported from the Pi.** Photos are fitted (letterboxed
  against the card, never cropped) and cross-dissolve on an 8s-hold / 2s-fade
  cycle, matching the framebuffer module. Honours reduced-motion and the Lite
  motion tier (static, no cycling).

- **Photo management in Settings.** A new _Photos_ tab uploads (multi-select),
  previews as a thumbnail grid, and deletes photos for the photo-frame card,
  plus a toggle to show/hide the photo card on the current display. Adding the
  first photo turns the card on automatically. `photo` is also back in the
  default card stack (it stays hidden until a photo exists).

- **App icons.** A warm sunrise-over-horizon mark on black, matching the
  original app's palette. Ships `favicon.svg` / `favicon.ico` for tabs, a 180×180
  `apple-touch-icon.png` so "Add to Home Screen" on iOS gets the real icon
  instead of a page snapshot, and 192/512 plus a maskable 512 in the web
  manifest for Android/desktop installs. `index.html` also declares
  `apple-mobile-web-app-capable` and a translucent status bar for a clean
  full-screen launch.

### Fixed

- **Standalone home-screen app clipped its top card under the notch / Dynamic
  Island.** The stage now pads by `env(safe-area-inset-*)` (falling back to the
  normal gap) so `viewport-fit=cover` no longer runs content under the status
  bar or home indicator.
- **Cards clipped their content on phones.** Three causes, found testing on a
  real handset: `Flip.svelte` positioned both faces absolutely so the weather
  hero collapsed to the row minimum; `grid-auto-rows: minmax(min, auto)` (and
  plain `auto`) collapse a row to its minimum when a flex-item card is the only
  thing in the track and the grid overflows its scroll container; and big emoji
  under-reported their height with `line-height: 1`. Flip now stacks its faces
  in one CSS-grid cell, the stage uses `grid-auto-rows: max-content` with a
  per-cell `min-height` floor, and glyph line-heights were relaxed.
- **`forecast` and `air-quality` built-in cards rendered as a raw JSON dump**
  via the generic fallback — they had no web component. Added `Forecast.svelte`
  (3-day high/low with glyphs) and `AirQuality.svelte` (US AQI + category band +
  PM2.5 / ozone).
- The Phase-10 `content-visibility: auto` on off-screen cards is removed — it
  contributed to the clipping and saved nothing on a 6–12 card stack.

### Changed

- Type scale mins reduced (`--type-hero`, `--type-xl`, `--type-lg`, `--type-md`)
  so a phone-width dashboard isn't oversized.

### Fixed

- **Standalone home-screen app clipped its top card under the notch / Dynamic
  Island.** The stage now pads by `env(safe-area-inset-*)` (falling back to the
  normal gap) so `viewport-fit=cover` no longer runs content under the status
  bar or home indicator.

### Added

- **Phase 10 — Hardening & 1.0.** Deep `GET /api/health` — `ok` plus
  per-subsystem `checks` (database, scheduler, broker, store freshness) and
  `uptime_s`; returns **503** when the database is down (this is the Docker
  `HEALTHCHECK`). New `GET /api/metrics` (Prometheus text) and a no-JS
  `GET /status` operator page. Every request now carries a correlation id —
  `X-Request-ID` on the response and `req_id` on every log line it produces.
  Optional `api.admin_token` splits the surface: the admin routes (config,
  secrets, control, setup, profiles, devices, card settings) require the bearer
  token on reads too; the public surface stays open. Client hardening:
  `content-visibility` on off-screen cards, an idle throttle that pauses
  decorative animation after 60 s untouched or when the tab is hidden, and
  battery awareness (`getBattery()` → effective tier drops to Lite when unplugged
  and low, keeping the user's preference). `SECURITY.md` rewritten with a threat
  model; a CI `audit` job runs `pnpm audit` + `pip-audit`. `docs/OPERATIONS.md`
  added. Version is `1.0.0`. 163 core tests, 37 web.
- **Phase 09 — Packaging & release.** The compiled web client is now bundled
  _inside_ every artifact (`scripts/stage-web.sh` → `pinedaview/webroot/`, served
  by `mount_web()` with a `/assets` mount + an `index.html` SPA fallback; the
  server runs API-only when it's absent). A multi-stage `Dockerfile` (node build
  → `python:3.12-slim`, non-root, `HEALTHCHECK`) + `docker-compose.yml`; one
  `packaging/nfpm.yaml` produces both `.deb` and `.rpm` (bundled venv at
  `/opt/pineda-web/venv`, a hardened systemd unit, a `pineda` system user,
  `/etc/pineda-web/config.toml` kept on upgrade); `scripts/install.sh` for
  `curl … | sh`; `pipx install pineda-web` carries the client. Config lookup
  gained `$PINEDA_CONFIG_FILE` and `/etc/pineda-web/config.toml`, with the full
  precedence documented and tested. The release is SemVer `0.9.0`; `__version__`
  comes from installed metadata and shows at `GET /api/health` (`app_version`)
  and the foot of the Settings sheet. `release.yml` (on `v*` tags) publishes to
  PyPI, pushes a multi-arch `ghcr.io` image, and attaches per-arch packages to a
  GitHub Release; a CI `package` job smoke-tests the image on every push.
  `docs/INSTALL.md` covers every path. 157 core tests.
- **Phase 08 — Secret-gated cards & integrations.** Secrets are now Fernet-
  encrypted at rest (`secrets.enc` + a machine-local `secrets.key`, `chmod 600`);
  a corrupt file degrades to empty and only names are ever exposed. The scheduler
  gained a `sync()` that reconciles running poll loops against the live provider
  list, so adding a Maps key **hot-starts the Commute provider without a
  restart** and removing it stops it — the card un-greys / re-greys with no
  reload. An optional MQTT bridge (`[mqtt] enabled = true`, paho on its own
  thread) maps `shairport/track|play_start|play_end` read-only into the
  `nowPlaying` store, driving a new **Now playing** folder-card (progress bar)
  that runs alongside a live copy of the original app; `mqtt:<topic>` needs resolve once the
  broker connects. `POST /api/ingest/{store}` lets any outside system (Home
  Assistant, a cron job) publish a value into a store and feed a card with no
  `provider.py`. An optional `api.write_token` gates every write with a bearer
  check; reads stay open (per-IP rate-limiting deferred to Phase 10). A new
  Settings › **Cards** tab renders each manifest's settings schema (boolean /
  int / enum / timerange / list, with a "Label | Address" editor for the commute
  stops). `docs/API.md` + published OpenAPI. Deps: `cryptography`, `paho-mqtt`.
  149 core tests.
- **Phase 07 — Onboarding & Help.** A fresh server (no `config.toml`) opens a
  seven-screen wizard instead of the dashboard: Welcome, Location (with keyless
  IP geolocation and manual fallback), Numbers & time, Look, Cards + optional
  Maps key, This screen (name + a 24-frame motion benchmark), Add more screens
  (QR). Every step defaults, "Skip — use defaults" is always there, and the
  draft persists so it's resumable. `POST /api/setup/complete` writes the config
  file and flips `setup_complete`. A searchable in-app **Help** sheet (14
  entries, tag-matched) covers settings, layout editing, profiles, the Commute
  key, motion, reconnecting, HTTPS/install and writing a card. The Settings
  sheet's Content and Server tabs are now functional (`ConfigForm`), and
  "Run setup again" re-opens the wizard.
- **Phase 06 — Multi-device & profiles.** One server drives many screens, each
  with its own profile. `POST/PATCH/DELETE /api/profiles` (delete is guarded —
  not the default, not one in use); a device points at a profile and the view
  model projects it. Pairing now returns a 4-digit code; **Settings › Devices**
  (a gear-opened sheet) lists every screen with an editable name, profile picker,
  brightness slider, mirror picker, **Identify** (a targeted SSE flash) and
  **Remove**. Per-device columns `brightness` / `blackout_start` / `blackout_end`
  / `follow` layer over the profile; `ViewModel` gained `profile_name`,
  `brightness`, `blackout` (window wraps past midnight), and the client
  `Overlay` dims / near-blacks accordingly. All additive under v0.
- **Phase 05 — Touch & layout editing.** A pointer-event gesture layer
  (`classifyGesture` + a `use:gesture` action) drives tap, long-press and swipe.
  Long-press enters a layout editor: drag cells to reorder with FLIP reflow, then
  save to **this screen** (per-device `card_stack` override) or **the profile**.
  Tapping a card flagged `detail` in its manifest opens it full-size. The photo
  card swipes between images and crossfades. `Flip.svelte` does CSS-3D rotateY on
  Standard/Rich and an instant swap on Lite; the weather hero flips conditions ↔
  metrics. `square` and `material` layouts join `wide`; `material` restyles via a
  `data-layout` token block. A locked device ignores the editor. Server:
  `devices` gained `card_stack` / `layout` / `locked` columns, `ViewModel` gained
  `locked` and per-card `detail`, `PATCH /api/profiles/{id}` was added — all
  additive under v0. 32 web tests.
- **Phase 04 — The card SDK.** A card is a folder with a `card.json`. Manifests
  (`CardManifest`) declare `needs` (`location`, `network`, `photos`,
  `secret:<key>`, `mqtt:<topic>`, `provider:<store>`), `provides`, `slots`,
  `refresh`, `settings`, `tier`, `permissions.fetchHosts`. The loader merges
  bundled built-ins with a user `cards/` dir; `CardRegistry.resolve()` is a
  fixpoint that marks each card `ready` or `blocked` with a reason. Only ready
  cards get a running provider and appear in a screen's stack. A `SecretStore`
  (file + env, `chmod 600`, never serialized) backs `secret:` needs and
  `ctx.secret()`; `ctx.fetch_json` enforces the per-card host allow-list.
  `PhotoStore` + `/api/photos/*` (upload, thumbnails, rotate, delete) and the
  `photos` need. `GET /api/cards`, `/api/cards/{id}/settings`, `/api/secrets`.
  `pineda-web dev` hot-reloads manifests. `scripts/new-card.sh`,
  `docs/CARD_MANIFEST.md`, `docs/CARD_SDK.md`. The 11 built-ins are now folder
  cards; core has no card-specific branching. Deps: pillow, python-multipart,
  watchfiles. 111 core tests.
- **Phase 03 — Web client shell.** A Svelte 5 + Vite PWA that renders the live
  dashboard: `Connection` streams the view model over SSE (`EventSource`,
  reconnect-aware, last-good cached in `localStorage`); `Stage` lays cards into a
  JSON-driven responsive grid; `Card` / `Metric` / `WeatherGlyph` chrome; clock,
  weather, affirmation, phrase, moon cards plus now-playing / countdown hero
  variants. Three motion tiers keyed off `<html data-motion>`, auto-detected,
  with `prefers-reduced-motion` as a hard floor. `packages/tokens` holds the
  structural CSS variables and an `applyTheme()` that paints the server's
  palette. The clock and the countdown tick client-side. `ViewModel` gained
  `units` and `data` (store payloads for the on-screen cards) so a screen
  renders in one round trip. Bundle ~21 KB gzip; 19 web unit tests.
- **Phase 02 — The protocol.** FastAPI + SSE API on one Uvicorn process; the
  scheduler and timer loops run inside its lifespan. A pure `build_view_model`
  turns (state, profile, stores) into a finished `ViewModel` the client just
  renders. `GET /api/view/{device}` and a live `GET /api/stream/{device}`
  (snapshot then a fresh view model on every change, heartbeats between).
  `GET/POST /api/config`, `/api/themes`, `/api/devices` (SQLite registry with a
  seeded default profile, pair / patch / unpair), `/api/control/state`,
  `/api/timers`. Four-state machine (idle / playing / countdown / alert) with an
  **optional, off-by-default** weekday countdown. The v0 contract is frozen: the
  OpenAPI schema is exported to `packages/protocol/openapi.json` and a typed
  TypeScript client is generated from it, both CI-checked. 82 tests, 95 %.
- **Phase 01 — Headless core.** `pineda-web serve` runs a headless async data
  engine: typed `pydantic-settings` config (TOML + env + CLI), a `Provider` +
  `Scheduler` pair, and named stores (`weather`, `airQuality`, `alerts`, `moon`,
  `dailyContent`) that keep the last good value and flag it stale. Weather is
  normalized to SI; air quality and alerts follow the resolved coordinates.
  Content (affirmations, multilingual words, weather glyphs) vendored from
  the original app with the MD5-of-date daily rotation intact. Flag-gated
  `GET /_debug/stores`. 46 tests, 94 % coverage. Nothing from the framebuffer,
  OLED, Antigua, or hardware-profile layers carried over.
- **Phase 00 — Foundations & scaffolding.** Monorepo layout (`core/`, `web/`,
  `packages/*`, `cards/`), pnpm workspace, `core` as a `uv`-managed Python
  package. Full quality gate wired and green: ruff + ruff-format + `mypy --strict`
    - pytest (≥85 % coverage) for Python; eslint + prettier + svelte-check + vitest
    - `size-limit` (≤100 KB) for the web client. GitHub Actions CI, pre-commit
      hooks, and an SPDX-header check.
- Planning docs: `docs/EPIC.md`, `docs/ROADMAP.md`, `docs/DECISIONS.md`,
  `CONTRIBUTING.md`.

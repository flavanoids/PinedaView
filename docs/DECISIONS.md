# Decisions

Short architecture decision records. Add one whenever a choice is locked, a
dependency is added, or a previous decision is reversed. Newest first.

Format: `## NNNN — Title` · **Date** · **Status** (accepted / superseded by NNNN)
· Context → Decision → Consequences.

---

## 0057 — The Photo Clock keeps off faces · 2026-12-26 · accepted

**Context:** the time chose left, middle or right by where the photo is calm,
and knew nothing of faces: it stood on someone's in about a quarter to two
fifths of the photos with people in them. **Decision:** the server finds the
faces in each photo once (YuNet, 227 KB, bundled; run by the onnxruntime the
`depth` extra already brings) and keeps them in its record (`Photo.faces`).
Only when the time would stand on one, `clearOfFaces`
(`web/src/lib/photoClockGeometry.ts`) looks for the least change that clears
it: slide the photo along its spare side, move the time across, or drop it to
the bottom of the screen at full size (user decision 2026-12-26, over
shrinking it). The live clock and its video share the rule. **Consequences:**
about one photo in seven that would have hidden a face still touches one:
faces fill it, and the rule takes the least bad. The time is at the bottom
for about one photo in seven. Dogs aren't looked for.

## 0056 — The Photo Clock drawn ahead as video for the kiosk · 2026-12-25 · accepted

**Context:** Photos moving in depth, bent live by the glass, need the glass
redrawn over the whole time at every frame: a Pi 4 manages 24 to 39 a second
at half resolution. It can decode video in hardware. **Decision:** A server
with a GPU draws each coming minute with the client's own glass code in a
headless browser, and the kiosk plays it in two-second pieces held to the
wall clock, over the live clock, which stays as the fallback for everything.
Whole minutes rather than a clip per photo, since the glass is in the
picture: a clip per photo and minute of the day would be half a million. The
server draws what a display asks for, so whichever server the kiosk reaches
does the work and there's no hand-over to get wrong. Two services of their
own, not part of `pineda-web`: they need the GPU, gigabytes of models and a
browser, and its sandbox allows none of those. 1920×1200 at 40 fps is what
the Pi plays without dropping frames; 60 isn't. **Consequences:** A server
works about a quarter of the time while the clock is up. A changed setting
shows the live clock for a minute or two. The glass code has two users:
`clock-render` must be reinstalled when it changes.

## 0055 — Christmas looks: lights rendered ahead, glass drawn live · 2026-12-23 · accepted

**Context:** The Photo Clock was to dress for Christmas: tinted and icy glass,
and a border of ray-traced lights, on a Pi that already spends its GPU on the
glass melt. **Decision:** The lights are path traced once in Blender and cut
into transparent WebP strips along each edge: the string lit, and
a sheet of the bulbs that twinkle, each with the glow it throws. One set serves every photo and video, since
the strips lie on top; rendering per photo would cost hours for each upload
and gain little. A twinkling bulb is an ember in the strips, dim and orange, and its
picture over them lights it: fading that one small picture cools it as a
filament does. All fading bulbs move together 15 times a second: each redraw
costs a Pi the whole screen, and smooth fades kept half its GPU busy. Nothing moves between dips, nor as the
minute turns or a photo swipes by.
The glass looks are a second WebGL program built from the same shader with
pieces plugged in (`glassFestive.ts`), imported only when chosen. The ice is
a seeded tile made in the glass worker; a small picture of the lights is
reflected in the glass. The three seasonal fonts have their figures made
equally wide (`scripts/dev/tabular-figures.py`), or no minute could be baked ahead
of its turn. **Consequences:** The everyday glass keeps its exact
program and cost. Changing how the lights look needs Blender
(`scripts/holiday-lights/render.sh`), and they add 1.3 MB to the build, fetched
on use.

**Amended 2026-12-24:** the three seasonal fonts are gone; Jost, plain and
geometric, took their place. Its figures are made equally wide the same way.

## 0054 — Card-only feeds idle under the held Photo Clock · 2026-12-09 · accepted

**Context.** The display's home is the Photo Clock, held on screen all day;
the dashboard shows only when asked by name, on a peek, or in Settings. Yet
every ready card's provider polled at the card's own cadence around the clock:
traffic (a ~330 KB TranStar map every 3 min), news (every outlet feed, article
pages and pictures every 30 min), home cams, air quality, daily content, moon,
on this day: work for cards no one saw. The standby did the same.

**Decision.** The scheduler asks the runtime whether the cards are off screen:
the clock is held (`night_clock` and `night_clock_hold`) and no screen has
said its dashboard is up (`POST /api/display/awake`, sent every 30 s while it
is) in the last 90 s. While they are, a card-only feed waits
`IDLE_INTERVAL_S` (1 h) between polls instead of its own interval. Feeds the
held clock reads (`view.CLOCK_STORES`: weather, radar, indoor climate,
calendar, alerts) keep their pace. The first "awake" after an idle spell
wakes the scheduler: every idled feed whose value is older than its own
interval polls at once. A hold switched off from the phone or by voice is
noticed within 30 s, and the kiosk's own awake report makes it immediate.

Feeds slow down rather than stop, so a peek never meets day-old cards. No card,
provider or setting was removed, and with the clock unheld nothing changes.
Store staleness is unaffected, because it is set only by failed polls.

**Consequences.** Under the held clock, traffic drops from ~480 polls a day
to ~24, home cams from ~1,440 to ~24, news from 48 to 24. A peek's first
seconds can show cards up to an hour old while the fresh polls land. Any new
clock feature that reads a store must add it to `CLOCK_STORES`, or that store
will idle under the clock.

## 0053 — The kiosk runs cage alone, with no desktop session under it · 2026-11-28 · accepted

**Context.** A RAM audit found the Pi kiosk (1.8 GB) with swap 100% full.
Raspberry Pi OS's display manager still logged in to the full labwc desktop
at boot, under the cage kiosk where nobody could see it, and its taskbar
(`wf-panel-pi`) had grown to 664 MB in under six days. Its compositor also
took `wayland-0`, so the control wrapper's snapshot and turn commands, which
take the first socket, reached the hidden desktop instead of the kiosk.

**Decision.** The display manager is disabled; cage is the only compositor.
The kiosk user lingers (`loginctl enable-linger`), so its user manager, and
with it PulseAudio for the satellite and AirPlay, runs from boot and doesn't
stop when the kiosk restarts. The default target stays `graphical.target`,
which `pineda-kiosk.service` is wanted by. In the web client, a WebGL
renderer's `dispose()` also loses its context once the canvas has left the
page (`lib/webgl.ts`), so a days-long kiosk session doesn't hold dead
contexts until garbage collection.

**Consequences.** Swap went from full (897 MB) to ~15 MB, and available
memory from 0.4 GB to 0.7 GB once the kiosk had warmed up (1.5 GB just after
boot). There is no desktop to fall back to
on the panel; for a desktop, `sudo systemctl enable lightdm` and reboot.

## 0052 — The game controller is the display's remote when no game is up · 2026-11-27 · accepted

**Context.** With a PS4 controller paired to the kiosk for games, the
household asked for it to do more when it's on but no game is up: control
the music, step the photos, open a menu, with PS4 button icons and a help
page.

**Decision.** `PadLayer` (lazy, loaded on the first controller press, off
while a game, the settings sheet or the wizard is up) maps the standard
layout (`lib/padControls`): ✕ play/pause, L1/R1 songs, d-pad ↑/↓ volume and
←/→ photos, the touchpad the menu, OPTIONS help. Inside the menu ✕ chooses,
○ goes back, △ is help; the d-pad and volume repeat while held. Music goes
through Music Assistant from the server (`media_control`,
`POST /api/media/{action}`, the `[music_videos] music_assistant_*` it already
had), not Antigua's voice pipeline: no speech, one hop. Only MA's own
playback is controlled: when the speaker plays and MA's queue doesn't, it's a
phone AirPlaying, and ✕ must not start the MA queue over it (409
`elsewhere`). Photo steps are a cancelable `pineda:photo-step` window event
the Photo Clock takes, with a 20-photo back history. The menu starts as a
games shelf (the household's choice); a game started there pauses MA first,
like "let's play". The kiosk's `pad_sleep` reads each pad's
`/dev/input/jsN` and switches it off after 10 untouched minutes outside a
game.

The menu is console-style (asked the same evening): the sheet rises in with
its rows staggered, one highlight glides between choices with an overshoot,
an edge bumps instead of wrapping, choosing presses the highlight and zooms
the card out before the game, menu ↔ help slide sideways, and quiet
Web Audio clicks (`lib/uiSounds`, `UI_SOUNDS` to turn off) go with each
move. On the kiosk the touchpad isn't a gamepad button: Linux's
hid-playstation driver makes it a mouse of its own (its press clicked
whatever was under the hidden pointer), so App, on the Pi only, takes all
mouse input as the touchpad, counts its presses for PadLayer and lets none
of it through. The kiosk has no other mouse or touchscreen. Transforms and opacity only, so the Pi keeps up.

**Consequences.** The whole-app size budget goes from 185 to 194 kB (the
pad chunk with its polish is about 6 kB, the in-game menu about 1 kB), and start-up from 115 to 116 kB:
the touchpad catch has to be in App to take the first press, about 0.15 kB,
and start-up was already at 114.9 kB. Turning on Music Assistant for
this also turns on the music videos' "who plays next" prefetch. "Previous
photo" swipes the same way as "next". A phone's AirPlay can't be paused from
the pad (shairport-sync's DACP remote would be the way, later).

## 0051 — NES games run in the kiosk's browser; the server keeps ROMs and saves · 2026-11-27 · accepted

**Context.** The household wants to say "let's play Tetris" and play on the
kitchen screen with a Bluetooth controller paired to the Pi, with voice
pause/resume/exit and the game picking up where it was left. The first ROM
(Tetris Zero) uses mapper 118 (TxSROM), which the pure-JS emulators (jsnes)
don't support.

**Decision.** A `game` takeover. The kiosk runs FCEUmm (libretro, GPL-2.0)
as WebAssembly through Nostalgist.js (MIT); both are fetched pinned and
checksummed by `packaging/server/fetch-game-core.sh` into `[games] core_dir` and
served from `/api/games/core/`, so neither is in this repository or the
bundle (Nostalgist alone is 27 kB brotlied). The screen reads the controller
itself (`lib/nesPad`, RetroArch's joypad driver off) because it also needs
every press to tell five idle minutes; the first two connected pads are
players 1 and 2. In a game the touchpad pauses it under a console-style menu: Resume (the
3-2-1 count-in) or Exit game (saved, then home); App hands the kiosk's
touchpad presses to the game as it does to PadLayer. Games play at 60%
(household's choice): RetroArch's
`audio_volume` at 20·log10(0.6³) = −13.3 dB, 60% as PulseAudio counts it,
so only the game is quieter; the Pi's sink and other streams stay as set. A small kiosk-side loop (`pad_sleep`, like `video_mirror`)
disconnects the pads when the game comes down, so they switch off rather
than sit on, draining. The picture is cropped to the 240×224 a TV showed (the edge
columns carry stray tiles), drawn with square pixels as tall as the screen
(a 1371×1280 canvas on the kiosk, not integer-scaled: rows come out 5 or 6
px, which nobody sees across a room), and the emulator's canvas is that box
rather than the whole screen. While a game is up the app renders nothing
under it: with the Photo Clock still melting underneath it ran 53–57 fps with
~300 ms stalls, without it 59.7 fps. Save states are kept on the server,
since the kiosk's storage is wiped with its cache after deploys. ROMs are the
household's own and never committed. The kiosk gets
`--autoplay-policy=no-user-gesture-required`, as nothing taps it before it
has to play sound.

**Consequences.** Measured on the Pi 4: 59.7 fps (its `game` motion
reports), 3.7 s first boot (wasm
compile), save 0.2 s / load 0.16 s, 1.6 KB per state. The lazy game chunk is
2.2 kB, so the whole-app budget moves from 182 to 185 kB. Phone-set timers
now chime on the kiosk too (they were silently refused before). A
non-"standard" controller mapping would need its own table in `nesPad`.

## 0050 — Vinyl arrives as a replacing track, and skips the audible gate · 2026-11-26 · accepted

**Context.** Antigua's kitchen mic can now recognise a record on the
turntable. Records have no AirPlay session: no `play_start`/`play_end`, and
the Pi's receiver reports `audible` 0 the whole time, which hides music
videos after 10 s.

**Decision.** The listener publishes the existing `…/track` JSON with
`source: "Vinyl"` and a new `replace: true` flag, which starts the
now-playing value clean instead of merging into the last AirPlay song.
`music_videos.silent_stream` ignores the receiver's silence for vinyl.
Recognition, its cadence and its proxy live in Antigua, not here.

**Consequences.** No new topic or config. The display trusts the listener to
send the stop (`replace` + `playing: false`) after a minute of quiet; if
Antigua dies mid-record, the store's normal staleness applies.

## 0049 — The map card draws on the radar's keyless tiles · 2026-11-25 · accepted

**Context.** Antigua's follow-ups ("show it on the map", "how long to B?")
need a full-screen map of a few lettered places and a drive. OpenStreetMap's
own tile servers refuse apps, CARTO's keyless tiles now come back watermarked,
and a map library would weigh more than the whole start-up bundle.

**Decision.** `MapTakeover` carries only pins (A–H), an optional route and its
start. The screen fits the zoom itself (`lib/mapView.ts`) and draws Esri's Dark
Gray Canvas base, roads and labels as plain `<img>` tiles at 1.5x, with the
route and pins in SVG/HTML. These are the same keyless tiles the radar and
traffic cards already load straight from the browser, so this server proxies
nothing and adds no endpoint that could fail over.

**Consequences.** No new dependency; the card is lazy-loaded (~3 kB). Tiles
come from Esri's CDN on each map, as the radar's do. Upscaled 256 px tiles are
a little soft, a fair trade for street names that read across the kitchen.

## 0048 — Pair browsers, don't log people in · 2026-11-23 · accepted

**Context.** Family and friends should keep full use of the menu (edit, add
photos) with no accounts. But anything on the Wi-Fi could read photos, camera
stills, the calendar and commute addresses. Telling a browser from a smart
device by its request doesn't work: a User-Agent is just text.

**Decision.** `[api] pairing`: a browser gets in once by proving someone can
see the display, by typing a code it shows (3 min, 5 tries) or by scanning the
photo QR (a daily HMAC ticket). It then holds a long-lived HttpOnly cookie;
only its hash is stored. Loopback and `trusted_networks` (the kiosk's
WireGuard tunnel) skip it. No PIN on removing a browser, in keeping with the
menu's family-open edits.

**Consequences.** Smart devices get the pairing page and nothing else. The
kiosk must reach the server through a trusted network. A phone pairs
separately with the standby (different origin). Tokens (`write_token`,
`admin_token`) still work on top for setups that want them.

**Amended 2026-11-25.** The code goes up only when Antigua is asked (MCP
`pair_code_show`), not from the phone's `/pair` page: a stranger on the Wi-Fi
can no longer flash codes on the kitchen screen, and the code shows for 30 s
at the bottom instead of covering it. Antigua says the digits out loud, which
means someone in the room hears them; that's no weaker than the screen.
Without Antigua, the photo QR still pairs.

## 0047 — One display · 2026-11-22 · accepted

**Context:** pineda-web grew per-device rows, profiles, pairing codes, "New
screen!" keeping, copy-from, follow, identify and a screen picker in both
menus, while only one screen is really in use (the kiosk). Every setting lived in
one of two places, and cards, hero and shuffle lived in both, so menus offered
"Save to profile" beside "Save to this screen", and the kiosk's own
`card_stack` override hid profile edits. **Decision:** there is one display.
Its settings are one row of the `display` table, shown and edited as one
`Display` through `/api/display`. Any
other browser on `/` mirrors the display; only the kiosk host's requests count
for `last_seen`, viewport and now-showing. Pairing, profiles CRUD, keep,
replace, forget, copy-from, follow, identify, screen colours and per-screen
pop-ups are removed, along with the Screens pages of both menus.
`adopt_unknown_devices` and `[mcp] profile` are gone. Supersedes 0005's
per-device view model, 0015, 0016 and 0033. It shipped in two steps on
2026-11-22: first the API over the old device row and `default` profile
(`Registry.ensure_display`, with hidden routes for an older kiosk bundle),
then Phase 4, which drops those routes and the kiosk's `?device=` URL and
folds the two rows into the `display` table. **Consequences:** on first start
the fold copies the screen named by `[control] screen` (else the most
recently seen kept one) over its profile, the screen's value winning where
both had one, as the view model always did; an unreadable old value goes back
to its default. The old tables are renamed `_retired_devices` /
`_retired_profiles`, not dropped (a later release drops them; the other
screens were also archived to `multi-device-archive-20261122.json`). A
rollback to an older build must rename them back first, and loses any setting
changed since (docs/OPERATIONS.md). Settings files from before still restore.

_Amended 2026-12-10:_ the later release is here. Startup drops the
`_retired_*` tables (and `devices` / `profiles` straight after a fold), so
rolling back past the fold now means restoring a database backup taken before
it (docs/OPERATIONS.md).

## 0046 — Music videos skip what isn't music · 2026-11-16 · accepted

**Context.** Any AirPlay audio with an artist name started a video fetch: an
Apple News story, a podcast or a YouTube video would fill the library with
unrelated clips. AirPlay metadata has no app name, and genre is often empty.

**Decision.** Genre, names and length rule out the obvious cases with no
network. An unknown artist is fetched only when Deezer knows them as a music
act (100k+ fans), or a smaller act with this title among their tracks.
Deezer's combined `artist:`/`track:` search returned nothing in testing, so
the check uses `search/artist` and `artist/{id}/top`. An outage fails open.

**Consequences.** One more outside call (Deezer, no key) per new artist/title,
cached in memory. A tiny act's deep cut may show album art instead of videos.
Artists already in the library are never checked.

---

## 0045 — Music videos: tiers by play heat; up next from Music Assistant; pins · 2026-11-16 · accepted

**Context.** A backfill filled the hot cache with hundreds of artists nobody
had played, and tiering by last play couldn't tell those from favourites (a
fetch counted as a play). An archived artist's first clip comes off NFS, so
its song started on a still screen.

**Decision.** Each artist carries `heat`: plays that halve every 14 days. The
coldest go to the archive first; fetching isn't playing. The server asks Music
Assistant (`player_queues/get`, `next_item`) who plays next while music plays
and brings them back or fetches them before their song; the kiosk only hears
AirPlay's now-playing, so this is the one place the queue is known. Album Art
keeps a slowly drifting cover up until a clip is actually playing. Artists can
be pinned (never archived) or moved by hand; the menu shows storage bars and
a Most played list.

**Consequences.** One more optional dependency (MA's HTTP API, token in a
file); without it everything works as before, minus the head start. The
ranking settles over a few weeks of use. Pinned space counts against the hot
limit, so pinning everything leaves nothing to archive.

---

## 0044 — Music videos: follow the song; passing failures aren't remembered · 2026-11-15 · accepted

**Context:** Clips shuffled at random with no tie to the playing song, two
from one video often ran back to back, and any fetch error (including a
YouTube change that breaks yt-dlp) hid that artist for 30 days.
**Decision:** The fetcher records which video each clip came from
(`clip_sources`); the server marks clips from the playing track's own video
(title match: exact on the song's words, containment only for titles of three
words or more) in the `musicVideos` store, and the screen's `ClipPicker`
shows those about half the time from a shuffle bag that keeps one video's
clips apart. `FetchError` says whether a failure is permanent: only "no usable
videos" is remembered for 30 days; anything else is retried after two hours
and keeps the clips that arrived. `pineda-update` upgrades yt-dlp on every
install run. Scene changes and brightness come from one ffmpeg pass over a
256 px copy, so dark clips are never encoded. Resumed clip numbering extracts
clip digits with `re.fullmatch` to avoid including digits from file extensions,
and clip paths allow up to 4 digits. An on-demand song fetcher retrieves official
videos for playing songs after 30 s of continuous playback if missing from the
artist cache, capped at 20 videos per artist. **Consequences:** Folders from
before can be backfilled offline using `scripts/music_videos_map_songs.py` when
clip numbering is contiguous (1..3n), while gapped ones are refetched. A
yt-dlp upgrade can itself break; it's never fatal to the update run, and
pinning stays possible through the `videos` extra.

## 0043 — Music videos: the kiosk keeps its own copy; silent playback is caught · 2026-11-15 · accepted

**Context:** Clips came over the kiosk's Wi-Fi for every play and vanished on
failover (the standby has no clips). Separately, shairport-sync was seen to
report "playing" while no sound came out, and the screen kept showing video
over silence. **Decision:** `pineda-video-mirror` (core `video_mirror.py`,
stdlib only) runs on the kiosk, copies the most recently played artists' clips
from the public listing to local disk within a size cap, and the kiosk's nginx
serves a clip locally first, from the server otherwise. It writes nothing
while music plays: SD card writes stalled the clip reads and froze the video. Clip URLs carry a
version (`CLIP_REV` plus the fetch time) so re-encoded clips aren't hidden by
the browser cache, and the mirror re-copies an artist whose clips changed in
place. `pineda-airplay-bridge` publishes `…/audible` from shairport-sync's
PulseAudio stream state; music videos stop while a fresh report says silent,
and the bridge restarts shairport-sync when it has been playing yet silent for
a while (with a cooldown). Album Art uses no CSS filter: a blur on the scaled
clip box, however light, cost the Pi most of its frame rate (measured over
CDP), while the hardware H.264 decoder copes with 720p clips.
**Consequences:** Clips are decoded locally but still cut on the server; the
mirror never prunes from a server that reports no clips. The watchdog drops a
stuck AirPlay session, so the sender has to reconnect; the polkit rule lets
the service user restart `shairport-sync.service`.

## 0042 — Music videos: clips cut on the server, tiered cache · 2026-11-14 · accepted

**Context:** While music plays, the household wants the playing artist's music
videos as a silent backdrop, without loading the Pi kiosk. **Decision:** The
server (core `music_videos.py`) searches YouTube with yt-dlp (metadata only),
downloads up to three official videos (video stream only, at most 720p), cuts
three 10-second H.264 clips from each at scene changes in the middle 70%, crops
baked-in letterbox bars, and keeps only the clips (~1 MB each). Age-restricted
videos are skipped. Clips sit in a hot cache (`[music_videos] hot_dir`) and move
to a cold archive (`cold_dir`, an NFS share), coldest first, once hot passes
its size limit (heat = plays fading by half every 14 days, so what plays often
stays hot; a fetch ahead isn't a play); both limits are set in the phone menu. The kiosk plays two
`<video>`s and crossfades; Album Art mode softens the clips by playing them into
a small box that is scaled up (no CSS filter since 0043); a screen dropping >15% of
frames falls back to hard cuts. The component is lazy-loaded, so the start-up
bundle stays under 108 kB; the whole-app budget moves from 168 to 170 kB for it.
**Consequences:** Private use only: clips are for this household's own screen
and are never published or shared. Downloading from YouTube is against its
terms of service; the feature is off unless `hot_dir` is set.

## 0041 — Glance line under the Photo Clock · 2026-11-14 · accepted

**Context:** The household wanted useful information on the Photo Clock without
adding clutter. **Decision:** One quiet pill (core `glance.py`) shown only while
something is worth a look: doors left open, leave-by, rain within two hours,
countdowns, nice out, tomorrow at bedtime. Computed on the server each minute,
sent as the `glance` store; the client only formats "{since}".
**Consequences:** Leave-by sends event addresses to OpenStreetMap (Nominatim,
OSRM); a door open over 12 h is ignored, so a stuck sensor never nags.

## 0040 — Offline local voice survival fallback for timers, alarms, and time checks · 2026-11-11 · accepted

**Context:** The kitchen kiosk uses a Raspberry Pi paired with a ReSpeaker Lite microphone/speaker array for voice interactions. Voice processing ordinarily routes to a primary Antigua server (the primary, `settings.antigua.url`) with standby failover (`settings.antigua.fallback_url`). If both remote GPU/server instances fail or the local network drops, the kiosk could not set simple cooking timers, sound alarms, or report the time, degrading high-utility kitchen appliance expectations.

**Decision:**

1. **Survival Fallback Architecture:** Implement a zero-dependency, local survival fallback system (`core/src/pinedaview/voice_fallback.py` and standalone daemon `packaging/kiosk/pineda-voice-fallback.py`) that monitors remote health. When both primary and secondary Antigua instances are unreachable, the fallback activates autonomously.
2. **Deterministic Intent Parser:** A deterministic regex-based parser extracts kitchen intents: timer creations ("set a timer for 10 minutes", named "pasta timer"), timer cancellations, alarm setups ("alarm for 7:30 am"), clock checks ("what time is it"), and alert dismissals ("stop", "dismiss").
3. **Pure-Python Audio Synthesis:** Synthesize all audio cues (melodic chimes, descending tones, and advisory offline notices) dynamically using Python standard library `wave`, `math`, and `struct` (16kHz 16-bit mono PCM with cosine envelope ramps). No external TTS weights, cloud APIs, or heavy binaries required; plays directly via ALSA `aplay` to the ReSpeaker Lite.
4. **Immediate Screen Synchronization:** Spoken commands are committed immediately to `TimerService` via local API calls, ensuring the visual timer badges appear immediately on all screens in both Daytime Stage and Alternate Photo Clock views.
5. **API & Monitoring:** Expose `GET /api/voice/fallback/status`, `POST /api/voice/fallback/command`, and `POST /api/voice/fallback/audio` for kiosk telemetry and testing.

## 0039 — Automated GitHub updates with centered ambient spinner, restart resilience, and device-grade error diagnostics · 2026-11-05 · accepted

**Context:** PinedaView runs as an ambient wall appliance where manual SSH git pulling, compiling, and restarting causes jarring screen drops, and failures were opaque without shell access. Updates from the private GitHub repository (`flavanoids/PinedaView`) needed to be streamlined, automated, and presented cleanly on connected displays with human-interpretable error diagnostics.

**Decision:**

1. **Runner & Safety Gates:** Dedicated updater runner (`scripts/ops/pineda-update.sh`, `packaging/server/pineda-update.service/.timer`) executing pre-flight safety checks (network reachability, private SSH deploy key auth, >500 MB disk space, clean git working tree). If verification or startup health checks fail, the runner automatically rolls back to the previous stable git commit and rebuilds web assets without bricking the kiosk.
2. **Atomic Status & Broadcast:** The server tracks state atomically in `/var/lib/pineda-web/update_status.json` and broadcasts live update progress via SSE (`event: update_status`) to all connected screens. Endpoints `GET /api/system/update`, `POST /api/system/update/check`, and `POST /api/control/update` (PIN protected) manage the lifecycle.
3. **Display UX:** While updating, screens show a small centered liquid-glass spinner with live step descriptions. The web client holds the updating screen across server restarts, suppressing generic connection alerts. On completion, a 6-second confirmation badge appears. On failure, a device-grade diagnostic card displays a friendly explanation, reassurance note, and actionable error code (`ERR_AUTH_REJECTED`, `ERR_DISK_SPACE`, `ERR_BUILD_FAILED`, etc.) before gracefully auto-dismissing.
4. **Mobile & Settings Integration:** The `/menu` phone interface (Device page) and Web Settings UI gain software update status cards and PIN-gated update buttons.

**Consequences:** Displays update gracefully without downtime anxiety or jarring error screens; private GitHub updates are automated, bounded, and easily debugged at a glance.

**Amended 2026-11-11:** checking and installing are separate units. `pineda-update-check.timer` runs `pineda-update --check-only` every 5 min (never touches the working tree) and backs the Check button; `pineda-update.timer` installs nightly at 03:30, and Install starts `pineda-update.service`. A `flock` keeps the two from overlapping. Before this, every 5-minute run installed, so a push went live within minutes and unpushed local commits were reset away. The server watches `update_status.json` and broadcasts every change, and screens show no overlay for "checking".

**Amended 2026-11-24:** an install also raises the venv's packages to at least `core/uv.lock` (uv; floors, never downgrades, so a host that is ahead keeps its versions; `depth` extra only where rembg is installed; yt-dlp left to its always-latest refresh), because copying only `pinedaview` left dependency fixes (Pillow 13) off the hosts. Rollback restores those packages and the previous `pinedaview` too; it used to leave the new Python code installed. The installed `/usr/local/bin/pineda-update` replaces itself with the repo's script by atomic rename when they differ (only if `bash -n` passes), so runner changes no longer wait for a hand install. And each install run pushes the same commit to the hosts in `/etc/pineda-web/followers` (standby server, kiosk venv) as a wheel plus lock floors, with a health check and a rollback per follower; a failed follower never fails the primary.

## 0038 — The kiosk turns by its compositor, and a tall screen gets its own layouts · 2026-10-26 · accepted

**Context:** The kitchen screen (2048×1280, 16:10) is now mounted on its
side, and should turn to any of four directions on request. Turning the page
in CSS would break every measurement the app makes from `innerWidth`/
`innerHeight` (the Photo Clock's crop, spots and glass, the Stage's tiers,
WebGL canvases). Much of the UI was laid out for a wide screen only.

**Decision:** The compositor turns the output: `wlr-randr --transform`
under cage, so Chromium simply gets a 1280×2048 window. The direction is
kept on the kiosk (`~/.config/pineda/rotation`), set through two new
forced-command cases in `pineda-control-wrapper.sh` (`pineda-rotation`,
`pineda-rotate <normal|90|180|270>`), and reapplied by
`pineda-kiosk-launch` each time cage starts. It therefore holds through
restarts, reboots and a failover to the standby, which knows nothing of it.
The server only relays it (`GET`/`PUT /api/control/rotation`, no PIN; MCP
`screen_turn`). "Tall" means 90° (how the kitchen screen is mounted, user
decision 2026-10-26). The page reloads behind a fade when a Pi kiosk changes
between wide and tall. A tall screen gets: the Photo Clock stacked with a
two-figure hour, sized to the width, its spots running top/middle/low; tall
photos weighted 3× (`Photo.aspect`) and crops centred on the subject; a
`tall` Stage tier (two columns, 2×2 hero, fills the panel) for a portrait
screen that would otherwise get the widest tier; portrait rules for the
recipe, recipe choices and camera takeovers.

**Consequences:** No touch input to remap (the kiosk has none). The Pi 4's
display hardware turns only by 180°, so 90° costs a GPU pass every frame:
still frames hold 60 fps, photo swipes run at about 32 fps tall against
about 39 wide, and neither flat glass nor sliding one layer instead of two
closes the gap (docs/OPERATIONS.md). Phones and tablets held upright keep
their layouts, since only the widest tier changes when tall.

## 0037 — Image search pictures are fetched and shrunk by the server · 2026-10-24 · accepted

**Context:** The collage loaded each picture straight from its site. Social
and news CDNs (Facebook, TikTok and others) refuse a request from another
site, which left broken-image icons on tiles, and the pictures that did load
were often multi-megapixel originals the kiosk had to decode six at a time.
Server-side image work was reverted once before (photo display variants,
e0e6628) because decoding 12 MP originals in a loop ran the then-host, a
1.6 GB Pi, out of memory.

**Decision:** `GET /api/takeover/images/{id}` fetches, scales (Pillow, JPEG
draft-mode decoding, 60 MP refusal before decode) and serves WebP, with at
most four fetches at once and a 64 MB in-memory LRU. It only serves pictures
on the card that's up, and only fetches public addresses (every resolved
address must be global, re-checked on each redirect; 15 MB body cap; image
content types only). This differs from the reverted photo variants: six
pictures per search rather than a whole library, never a backfill loop, and
the server now runs on a 32 GB host.

**Consequences:** Tiles no longer break on hotlink-protected sites and the
kiosk decodes ~1600 px images. Each search makes the server fetch up to
twelve images from the internet. DNS can change between the address check and
the connection (rebinding); the gate is an image-only, collage-only fetch, so
this is accepted on a LAN appliance.

## 0036 — Image Search Mosaic Takeover (Voice-Interlocking Bento) · 2026-10-19 · accepted

**Context:** Users asking Antigua voice queries like _"Show me pictures of strawberries"_ need an ambient, visual display without requiring a proprietary Google API key or single-image slideshows. The screen needs to pack multiple image results into an engaging, cohesive layout with clear affordances for voice follow-ups (_"tell me more about picture B"_).
**Decision:**

1. **Model & Schema:** Introduce `ImageItem` and `ImageSearchTakeover` (`kind: "image_search"`) to `takeover.py` and protocol schema, supporting query text, a list of images (`id`, `url`, `thumb_url`, `title`, `source`, `snippet`, `aspect_ratio`), and an optional active `highlight` identifier.
2. **Dense Bento Mosaic UI:** Build `ImageCollageTakeover.svelte` using CSS Grid with auto-flow dense packing. Tile sizes dynamically adapt (`hero`, `tall`, `wide`, `standard`) based on image aspect ratio and layout position, creating an interlocking Tetris/bento visual.
3. **Voice-Friendly Frosted Badges:** Render high-contrast frosted glass letter badges (`[A]`, `[B]`, `[C]`, etc.) in the corner of each tile so users can immediately identify and query individual items across the room.
4. **Follow-Up Spotlight Animation:** When highlighted via `takeover_update` / `PATCH /api/takeover`, the targeted tile scales up with a warm golden glow border and frosted details card while other tiles dim slightly.
5. **Drain Progress Bar:** An ambient top progress bar shows the remaining display time (default 120s), gracefully returning to the dashboard or photo clock when finished.
   **Consequences:** Seamless integration between voice assistant and kiosk screen without third-party image API costs. Single source of truth on the display screen allows voice follow-ups even across turn boundaries and reboots.

## 0035 — Freeway traffic map enhancements: camera spatial pins, delay metrics, incident classification, and resilient caching · 2026-10-19 · accepted

**Context:** The freeway traffic map slide in the traffic deck (`TrafficMap.svelte` & `traffic_map.py`)
provides real-time highway speeds around the home location, but had several limitations:
(1) camera positions had no visual connection to the speed map, (2) incident classification
strictly matched `"accident"`, dropping collisions, overturned vehicles, and vehicle fires,
(3) transient TranStar network hiccups dropped the map slide entirely from the deck loop
instead of serving last-good cached data with a stale flag, (4) valuable delay (`args[13]`)
data in TranStar feeds was discarded, and (5) map zoom was hardcoded to zoom 12 with no
incident rotation or visual stroke hierarchy.
**Decision:**

1. **Camera Spatial Mapping:** Extract camera latitude/longitude from `cctvSnapshots_out.js`
   and project active configured camera pins (`cam-marker`) onto the map so users see where
   deck cameras are located along the corridors.
2. **Comprehensive Incident Classification:** Broaden incident severity keyword parsing
   to detect collisions, crashes, overturned vehicles, vehicle fires, closures, and high water,
   rendering distinctive visual markers for crashes, closures, and flooding.
3. **Resilient Provider Caching:** Cache the last-good map payload in `TrafficCamsProvider`
   so transient network errors serve cached data marked `stale: True` instead of dropping the map slide.
4. **Delay Integration & Multi-Alert Ticker:** Parse segment delay minutes and display `(+Xm)`
   in bottleneck labels. Cycle through multiple severe bottlenecks/incidents every 9 seconds
   during the map's 40-second hold.
5. **Configurable Zoom & Visual Polish:** Add `mapZoom` setting (zoom 10–14, default 12),
   stroke hierarchy with soft glow on crawled segments (<30 mph), a sleek mini-legend, and
   enable tap-to-detail (`detail: true`).
   **Consequences:** Kiosks gain instant spatial orientation between cameras and freeway lines,
   higher visual contrast from across the room, richer commute delay intelligence, and zero slide
   dropouts during network hiccups.

## 0034 — A picture frame insets the content, never scales it · 2026-10-19 · accepted

**Context:** The kitchen screen hangs in a frame that hides about 10% of
each side and nothing top or bottom. Shrinking the whole page to the
visible box would keep the layout but make every word smaller and leave
bands above and below; squeezing it horizontally would distort it.
**Decision:** a per-screen `frame_inset` (0–20% of the width per side,
default 0) works like a safe-area inset. Backgrounds (photos, wallpaper,
tints) keep filling the panel and simply run under the frame. Everything
that's read or touched moves in by `--frame-x` at full size: the Stage's
side padding, the Photo Clock's date corner and calm-spot reach, the night
clock's fit, the now-playing slab, takeovers, Detail, Settings, and the
gear. The cards reflow into the narrower width. **Consequences:** On a
framed screen each card is narrower by its share of the inset, so the
self-fitting text (weather details, headlines) may wrap or fit a touch
smaller. Type tokens and `--ui-scale` don't change. Any new edge-pinned UI
should add `var(--frame-x, 0px)` to its side offset.
_Amended 2026-10-26 (0038):_ the inset is a share of the panel's long side
and covers its short ends, so a screen turned on its side in the same frame
is hidden at the top and bottom instead. App sets `--frame-inset`;
`styles/base.css` makes `--frame-x` on a wide screen and `--frame-y` on a
tall one (`frameX`/`frameY` in `lib/frame.svelte.ts`). Edge-pinned UI adds
both: `--frame-y` to its top or bottom offset as well.

## 0033 — Screens: new displays wait to be kept; the kiosk is pinned · 2026-10-17 · accepted

**Context:** Every browser that opened `:8090` paired as another "Screen" on
the shared `default` profile (193 records, 190 stale), and the phone menu
without `?screen=` edited whichever screen loaded last, so a tablet could
quietly take over the kiosk's settings. The household wants an iPad and an
Android tablet showing different things without touching the kiosk.
**Decision:** A new pairing is `kept = 0` and its view is `welcome` ("New
screen!", web `Welcome`) until the phone menu's Screens page keeps it
(`POST /api/devices/{id}/keep`: name, colour, what it shows). Keeping gives it
its own copy of the default profile. "What it shows" (`PUT …/shows`) is a
preset over existing fields: Photo Clock = held night clock with photos,
Cameras / Mix = a hand-placed grid. Remove (`POST …/forget`) resets the row in
place, keeping the id. `[control] screen` pins the kiosk: a pair from
`[control] host`'s address gets that id back, it's always kept and never
removed, only it gets the snapshot, and the MCP server's `live_screens` is just
it. Startup forgets unkept screens unseen for 7 days; pre-existing rows are
decided once (kept unless still named "Screen"). `/menu` without `?screen=`
opens on Screens. **Consequences:** A tablet must be set up from a phone before
it shows anything. Takeovers (recipes, camera, alarm) are still global and
show on every kept screen. The standby needs the same `[control] screen`.

## 0032 — LAN only, enforced by an nftables guard · 2026-10-16 · accepted

**Context:** A leftover Cloudflare Tunnel hostname pointed at
`localhost:8090`. Because most of the API is unauthenticated LAN-trust, the
photos, calendar, config backup and device list were readable from the
internet, and the write surface was open. A tunnel reaches the app over
loopback, the same path the kiosk and Antigua use, so a source-address rule
alone can't stop it. **Decision:** pineda-web is never reachable from outside
the LAN. `pineda-web-guard` (its own `inet pineda_web_guard` table) drops
`:8090` from non-private sources and rejects connections to `:8090` from any
process in a tunnel unit's cgroup. systemd fills that set via `NFTSet=` in a
drop-in, so it survives tunnel restarts. Packaged and enabled by the
.deb/.rpm. The Google OAuth bounce must be a static forwarding page, never
the app over a tunnel. **Consequences:** Tunnel ingress pointed at the
dashboard returns 502 and can't be "fixed" by editing tunnel config. The
Docker install isn't covered (DNAT bypasses `input`); it's documented to
publish on the LAN address only. Outbound fetches are unaffected.

## 0031 — Kiosk standby server failover with local nginx proxy · 2026-10-04 · accepted

**Context:** In a split-host deployment where `pineda-web` runs on a central server
rather than the kiosk Pi, taking the server offline for maintenance blanks the
kiosk display. **Decision:** Support a warm standby server pair. The kiosk device
runs a local nginx reverse proxy (`127.0.0.1:8090`) and a lightweight watchdog
(`pineda-failover.sh` in `packaging/kiosk/pineda-failover.service`) polling the primary
server's `/api/health` every 5 seconds. After 2 consecutive failures, nginx
switches upstream to the standby server. The SSE connection drops and immediately
re-establishes against the standby without a full page reload. When the primary
records 3 consecutive healthy responses, traffic flips back. The standby sets
`[api] adopt_unknown_devices = true` so the kiosk preserves its profile and stack.
`scripts/ops/sync-standby.sh` keeps photos, db snapshots, and secrets in sync via rsync.
**Consequences:** High availability for wall screens during host reboots and
updates without complex clustering or virtual IP requirements.

## 0030 — Retire phrase card in favor of live traffic cameras · 2026-10-03 · accepted

**Context:** The multilingual phrase card had low glanceable utility on a wall
display compared to live commute/traffic conditions. **Decision:** Introduce a
built-in `traffic` card powered by `TrafficCamsProvider` fetching live DOT camera
images (cached with immutable content hashes at `GET /api/cams/{name}`). Retire
`phrase` by adding it to default `disabled_cards` along with `commute`. On startup,
`Registry.retire_card()` automatically migrates existing profile and device stacks,
moving `traffic` into `phrase`'s slot. **Consequences:** Kiosks gain real-time
traffic snapshots. The phrase card code and translations remain in the repository
for users who wish to re-enable it in `config.toml`.

## 0029 — Ambient motion: settled values, the minute rule, and day-part tinting · 2026-10-02 · accepted

**Context:** The dashboard needed to feel alive and connected to time/weather, but
continuous animations (loops, particles, glow effects) exhaust weak kiosk GPUs
(e.g. Raspberry Pi) and break `lib/idle.svelte.ts` (which pauses animations after
60s of inactivity to save energy). **Decision:** Build ambient aliveness strictly
as state-driven CSS transitions rather than infinite animation loops:
(1) **Value settles:** When telemetry changes (temperature, humidity, AQI, ETA),
the new figure eases up into place with a 260ms translate/fade action (`lib/settle.ts`).
(2) **The minute rule:** The clock stack divider line acts as a minute progress
bar, refilling across 60 seconds with a single composited `scaleX` transition.
(3) **Day-part tint:** Subtle full-viewport background washes derived from
solar elevation (`lib/daypart.ts`) — amber flares around sunrise/sunset and deep
indigo washes during the night. **Consequences:** Kiosks feel reactive and
ambiently alive without continuous paint cycles or CPU churn during idle.

## 0028 — Split-host kiosk remote control via restricted SSH wrapper · 2026-09-30 · accepted

**Context:** The photo card's QR menu provides "Restart display" and "Restart
Raspberry Pi" buttons. When `pineda-web` runs on a separate machine from the
physical kiosk, local `systemctl` calls would restart the server host instead of
the kiosk hardware. **Decision:** Add a `[control]` config section (`host`,
`user`, `ssh_key`). When present, `control.py` redirects restart actions over
SSH to the target kiosk device. On the kiosk, `packaging/kiosk/pineda-control-wrapper.sh`
is installed as a forced-command wrapper in `authorized_keys`, strictly matching
the SSH command against `systemctl restart --no-block pineda-kiosk.service` and
`systemctl reboot --no-block` and rejecting everything else. **Consequences:**
Touchless wall kiosks can be safely rebooted or restarted from any phone scanning
the QR, even when the server lives on a separate LAN host, with minimal security
surface.

## 0027 — Alternate: the Photo Clock and the cards take turns · 2026-10-14 · accepted

**Context:** The household wanted the screen to rotate between the Photo Clock
and the card grid, joined by a short, deliberate animation instead of a cut.
**Decision:** A screen has `alternate` (off by default; the phone hub's
Alternate button, which lets go of Clock only). With it on, `Alternate.svelte`
shows the Photo Clock for 1 min and the cards for 30 s, round and round.
`lib/handoff.ts` runs a 2 s move between them, tuned on the Clock Handoff
Studio prototype. The photo slides off left, and the cards slide in from the
right, staggered left to right. Each glass figure flies into the clock card
and swaps for the card's own Fraunces figure halfway there. The way back is
the same schedule mirrored. Only one view is mounted, except for the 3 s
before a handoff, when the next one mounts out of sight so its photo has
decoded and its cards have settled. The small-hours night clock and Clock only
still win. **Consequences:** Only transform and opacity animate, so the Pi
composites the move on its GPU. The figures land on the stacked tile face;
with any other clock face, the clock card off, or a round Photo Clock, only
the photo and cards move. A tap on the clock brings the cards early.
Reduced motion gets a plain fade.

## 0026 — Circle mode: a round watch face per screen · 2026-10-14 · accepted

**Context:** The kiosk's panel is 2560×1600. The household wanted a second
shape for it: a 1600 px disc on black, read from across the room like a big
clock, showing a few cards instead of the full grid. **Decision:** A screen
has a `shape`, `rect` (the default, unchanged) or `circle`. A round screen
shows up to four cards (`circle_stack`: centre, then top, then bottom left to
right) in rows that run out to the rim, under hour and minute hands that
replace the clock card. A chapter ring (numerals at 12, 3, 6 and 9) runs round
the rim. The geometry was tuned on a prototype and lives in
`web/src/lib/round.ts`. Colours and fonts still come from the profile's
theme, so shape is a screen setting (Settings → Appearance → Shape), not a
theme. Slots are fixed: a card that isn't ready leaves its slot empty instead
of moving the others. **Consequences:** `RoundStage.svelte` and
`WatchHands.svelte` are new, and `Stage.svelte` is untouched; App picks one
or the other. Cards are laid out in each band's text box (the biggest box of
the card's shape that stays inside the circle), with type sized by height as
well as width. The night clock and Photo Clock stay rectangular for now. The
only motion is the minute hand's once-a-minute step.

## 0025 — Vocabulary: card, deck, card stack · 2026-10-08 · accepted

**Context:** Some tiles show one thing (the clock); others cycle through
several things in the same cell (the traffic tile: a freeway map, then camera
snapshots). Those needed a name, and "card stack" was already taken.
**Decision:** A **card** is one tile showing one thing. A **deck** is a card
that cycles through several cards in its own cell, one at a time; each deck
picks how long each card holds (traffic: map 40s, each cam 8s). **Card stack**
(`card_stack`) keeps its existing meaning: the ordered list of cards that makes
up a profile's or device's layout. **Consequences:** Code, comments and docs
call a cycling card a deck (`Traffic.svelte` is the traffic deck); never use
"stack" for one.

## 0024 — Radar is a still image with NEXRAD storm tracks, not a loop · 2026-09-23 · accepted

**Context:** 0023 took radar off the Pi kiosk because its ~2-hour timelapse
(13 frames × 9 tiles, a 130 ms step under a 160 ms cross-fade) never let the
page go idle and was ~70% of the kiosk's CPU. The loop existed to show which
way the weather is moving. **Decision:** the radar provider sends only the
newest RainViewer frame, and the card draws it as a still image, refreshed
every 10-minute poll. Movement comes from NEXRAD storm-cell tracking instead.
The Iowa Environmental Mesonet publishes each cell's position, motion
(`drct`, the direction it's moving _from_ — verified against scan-to-scan
displacement), speed (`sknt`), hail probability and rotation flags as keyless
GeoJSON (`mesonet.agron.iastate.edu/geojson/nexrad_attr.geojson`). The server
keeps the cells inside the mosaic, drops any older than 20 min, dedupes cells
that overlapping radars report twice (12 km), caps the list at 16, and projects
each one 30 min ahead into mosaic-percent coordinates. The card draws one
static SVG on top of the map: a dot where the cell is now and an arrow to where
it will be. It's amber if hail is likely (POH ≥ 50%) and red if a mesocyclone
or TVS is detected. **Consequences:** no timers or transitions, so the card
does no work between polls; tile loads drop from 117 to 9 (the image changes
only when the provider updates). The tracks are US-only, and when the feed is
down the card falls back to plain radar. Cells show only in convective weather,
so widespread light rain shows no arrows. This applies to every screen, not just
the Pi.

## 0023 — Radar and video off the Pi kiosk for performance · 2026-09-23 · accepted

**Context:** the kiosk Pi (Pi 4, 2 GB) runs both the kiosk and Antigua's voice
satellite, and both are a priority. On 2026-09-22 the kiosk was starving audio
(late wake chime), and on 2026-09-23 the load average was still reaching ~6.7.
Measured, the kiosk's Chromium used ~52% of a core steady-state. The radar
loop was ~36 points of that: a 130 ms frame step under a 160 ms cross-fade
means it never idles, over 300%-sized tile mosaics. The YouTube video card was
already gated off on Pi (`allowOnPi: false`, VP9 software decode ≈ 2 cores).
**Decision:** remove `radar` and `video` from the kiosk device's `card_stack`,
and `video` from the default profile. This is a data change made through the
API; no code is removed. **Consequences:** the kiosk now uses ~16% of a core
and the load average is ~0.8, which leaves headroom for Antigua. The Pi loses
its radar view until there's a cheaper Pi mode (an occasional loop, no
cross-fade) whose cost has been measured. Both cards remain available for
other screens and can be re-added to a stack at any time.

## 0022 — Liquid Glass is a theme `surface`, not a layout · 2026-08-29 · accepted

**Context:** the Pi had an "iOS 26 liquid glass" look and the user wants it here.
It is more than a palette — translucency, backdrop blur, a specular rim, and a
wallpaper behind the glass. **Decision:** add an additive `surface` field to the
`Theme` model (`solid` default / `glass`). `applyTheme()` stamps
`data-surface="glass"` on the root; `tokens.css` keys the whole treatment off
that — a `color-mix` translucent fill over the per-card tint, one
`backdrop-filter` per card, `::before` sheen + `::after` masked rim, and a
`body` wallpaper gradient. The blur runs through `--glass-blur`, which the Lite
tier / reduce-motion set to 0 while raising `--glass-fill` to near-opaque. Font
becomes the system stack (`-apple-system`), so it is genuine SF on Apple
hardware for free. We deliberately did **not** use SVG `feDisplacementMap`
refraction (à la liquid-glass.ybouane.com) — too costly for a 6–12 card wall on
an old tablet, and the sheen/rim/blur already reads as glass. **Consequences:**
new themes can opt into surfaces later (e.g. paper, CRT) without a schema
change. `card-blur` (old rich-motion var) and `glass-blur` are separate.
The wallpaper is user-uploaded (`/api/wallpaper`, one file in `state_dir`),
not bundled — Apple's own wallpapers are copyrighted and this repo ships to
the release wheel/ghcr/apt. The CSS gradient is the always-present default.

## 0021 — Guest photo drop-off is a public write · 2026-08-29 · accepted

**Context:** the photo frame is only fun if everyone in the house can add to it,
not just whoever set the server up. The Pi build solved this with a corner QR to
an unauthenticated upload page. **Decision:** carry that over — the photo card
renders a QR (corner during the slideshow, full-card when empty) pointing at
`GET /upload`, a standalone self-contained HTML page (deliberately _not_ the SPA,
so it is tiny and works pre-setup). `POST /api/photos` is carved out of the
`write_token` gate; rotate/delete stay gated. **Consequences:** on a network with
`write_token` set, anyone who can reach the server can still add photos (bounded
by the image sniff + Pillow decode; no size cap yet — a follow-up). Documented in
`SECURITY.md`. The card reuses the already-bundled `qrcode` dep, no size hit.

## 0020 — Operator surfaces + a two-token security model · 2026-08-28 · accepted

**Context:** a headless LAN appliance has no screen, and "LAN trust" is too blunt
when a house has guests and kids. **Decision:** (1) `observability.py` adds three
non-contract surfaces: a deep `GET /api/health` (`ok` + per-subsystem `checks`,
503 only when the database — the one thing a running server needs — is down; a
stale provider or dropped optional broker is reported, not failed),
`GET /api/metrics` (Prometheus text) and `GET /status` (a no-JS HTML page). These
are `include_in_schema=False` so the frozen v0 OpenAPI doesn't churn; the
additive `Health` fields (`ok`, `checks`, `uptime_s`) are the only schema change.
(2) A correlation id per request via a `contextvar` + a logging filter, surfaced
as `X-Request-ID`. (3) **Two** optional bearer tokens: `write_token` (coarse — any
mutation, unchanged from 0018) and `admin_token` (the admin _surface_ —
config/secrets/control/setup/profiles/devices/card-settings — gated on reads too,
because listing secret names or the config is itself sensitive). The public
surface (view, stream, health, metrics, themes, photo GET, card list) is always
open so a screen just works. (4) Client: `content-visibility` on off-screen
cards, a 60-s idle throttle (`data-idle` → CSS `animation-play-state: paused`),
and battery-aware tier drop that computes an _effective_ tier rather than
overwriting the user's choice. **Consequences:** version is `1.0.0`. Two tokens
is more surface than one, but the coarse/fine split matches how people actually
deploy (a trusted home vs. a shared flat). Visual-regression and a load-test
harness are explicitly post-1.0 — the SSE design is unchanged since Phase 02 and
nothing about it is suspected.

## 0019 — The client is bundled into the package; SemVer from metadata · 2026-08-28 · accepted

**Context:** "one command yields a working server" rules out asking users to run
a Node build. **Decision:** the release build compiles `web/` and drops
`web/dist` into `pinedaview/webroot/` (`.gitignore`d; `[tool.hatch.build]
artifacts` forces it into the wheel). `webroot.mount_web()` serves `/assets` and
an `index.html` SPA fallback, and is a no-op — API-only — when the folder is
absent (a source checkout; run the Vite dev server for the UI). So the wheel, the
Docker image and the `.deb`/`.rpm` all ship the whole app; only a bare
`pip install` from a checkout is API-only. Packaging: a multi-stage `Dockerfile`
(non-root), one `nfpm.yaml` → `.deb`+`.rpm` bundling a plain `python3 -m venv`
(no pex — venv is simpler and every target has `python3`), a hardened systemd
unit, `curl … | sh` installer, and `release.yml` on `v*` tags. Versioning: a
single source of truth in `core/pyproject.toml`; `__version__` reads it via
`importlib.metadata`; `Health.app_version` is set by the handler (not a model
default) so the version never bakes into the frozen OpenAPI schema. Config lookup
adds `$PINEDA_CONFIG_FILE` then `/etc/pineda-web/config.toml`; env still beats the
file. **Consequences:** the quality gate runs API-only (no bundled client), so a
dedicated CI `package` job builds the image and smoke-tests the served shell. A
version bump is a one-line `pyproject.toml` edit + a tag.

**Amended 2026-11-24:** the .deb/.rpm now bundle their interpreter too: a uv-managed CPython in `/opt/pineda-web/python` with the venv built from its real directory. The plain venv pointed at the release image's `/usr/local/bin/python3.12`, which no host has, so the packages never started anywhere. The rpm puts units in `/usr/lib/systemd/system` (the .deb keeps `/lib`: DEP17), depends on polkit and opens 8090/tcp in a running firewalld; upgrades no longer stop and disable the server. Releases smoke-test the .rpm on Fedora as well as the .deb on Debian.

## 0018 — Encrypted secrets, hot-restart, and an open ingest path · 2026-08-28 · accepted

**Context:** Phase 08 needed key-gated cards to behave honestly and the API to be
usable by outside systems. **Decision:** (1) `SecretStore` Fernet-encrypts at
rest — `secrets.enc` plus a machine-local `secrets.key` (`chmod 600`), generated
on first use; a corrupt or unreadable file logs and degrades to empty rather than
crashing. `PINEDA_SECRET_*` env still overrides. (2) The scheduler stops owning a
fixed provider list: `Scheduler.sync()` diffs the desired providers (a callable
supplied by the runtime) against the running `asyncio.Task` per provider and
starts/cancels the delta; `runtime.resolve_cards()` calls it, so a secret add/
remove re-evaluates `needs` **and** hot-starts/stops the provider with no
restart. (3) Optional MQTT bridge (`mqtt.py`, `[mqtt]` config) — paho v2 on its
own thread (`loop_start`), messages bounced onto the event loop with
`call_soon_threadsafe`; read-only, maps `shairport/*` into `nowPlaying`. (4)
`POST /api/ingest/{store}` stores a JSON body verbatim as a store's value and
broadcasts — an external publisher is interchangeable with a built-in provider
for any `provider:<store>` need. (5) Optional `api.write_token` — an HTTP
middleware requires `Authorization: Bearer` on every `POST/PUT/PATCH/DELETE`;
reads stay open. **Consequences:** two new deps, `cryptography` and `paho-mqtt`.
Per-IP rate-limiting and device-scoped reads are pushed to Phase 10 (hardening).
The keyfile is machine-local, so `secrets.enc` is not portable between hosts
without copying `secrets.key` — acceptable; it is a local state file, not a
backup format.

## 0017 — Setup done = a config file on disk · 2026-08-28 · accepted

**Context:** The wizard needs a "have I run before?" signal. **Decision:**
`config.setup_complete` is the flag; `POST /api/setup/complete` writes
`config.toml` (via `tomli-w`) with the current settings, and `load_settings`
sets `setup_complete=True` whenever that file exists. So an existing install (or
one deployed with a config file) never sees the wizard. Geolocation is a keyless
server-side call to `ip-api.com` — no bundled GeoLite dataset (megabytes for a
one-time lookup). The wizard's per-device state (name, benchmark) lives in each
browser's `localStorage`; the shared config steps run once. **Consequences:** a
new dep, `tomli-w`. The live card playground and a Playwright walkthrough are
deferred past 1.0.

## 0016 — Pairing is zero-friction; per-device dimming · 2026-08-28 · accepted

**Context:** The roadmap wanted a code + QR + approval flow. **Decision:** A
device works immediately on the `default` profile; `pair_device` also returns a
4-digit `pair_code` shown in Settings › Devices so an admin can tell screens
apart. "Approval" is just assigning a profile. QR generation moves to the Phase 07
wizard. Brightness / blackout / follow are **per-device** columns (not per-profile
— two identical kitchens might want different brightness); the server computes
`blackout: bool` and the client applies a CSS dim overlay (no framebuffer to
touch). `identify` is a targeted SSE event the stream forwards only to the named
device. **Consequences:** no pending-devices table; the trade-off is a stranger
on the LAN can pair — acceptable pre-1.0, revisited with the security pass
(Phase 10).

## 0015 — Per-device layout overrides; SQLite migrations · 2026-08-28 · accepted

**Context:** The layout editor needs to save a rearranged stack, sometimes just
for one screen. **Decision:** `devices` gets `card_stack` (JSON) / `layout` /
`locked` columns; when set they win over the profile in the view model. New
columns are applied by an idempotent `_MIGRATIONS` list of `ALTER TABLE` in
`Registry.init()` (catch `OperationalError` for "already exists") — no migration
framework for a handful of columns. Protocol: `ViewModel` gains `locked` and
per-card `detail`; `PATCH /api/profiles/{id}` added — additive under v0.
**Consequences:** "save to this screen" vs "save to the profile" is a real
distinction the editor exposes. Bubble-physics layout stays in the post-1.0
parking lot.

## 0014 — Built-in card manifests ship in the package · 2026-08-28 · accepted

**Context:** The roadmap's "delete `cards/weather/`" implied every card is a
loose folder. But the built-ins have Python providers and client views that ship
with the code. **Decision:** Built-in `card.json` files live in
`core/src/pinedaview/cards/builtin/`; a user `cards_dir` (default `./cards`) is
additive and overrides by id; `disabled_cards` removes a built-in. **Consequences:**
you disable a built-in, you don't `rm` it. A user card is a true loose folder and
appears with no core edit. Custom _views_ still need a web rebuild until dynamic
component loading (later); the Generic fallback renders unknown cards meanwhile.

## 0013 — Phase 04 dependencies + additive protocol · 2026-08-28 · accepted

**Decision:** Runtime: `pillow` (photo thumbnails), `python-multipart` (FastAPI
file uploads), `watchfiles` (`pineda-web dev` card watch). `ViewModel` unchanged;
new endpoints only (`/api/cards`, `/api/cards/{id}/settings`, `/api/secrets`,
`/api/photos/*`) and `Health` gained `cards_ready`/`cards_total` — additive under
v0. Secrets are file-backed + `PINEDA_SECRET_*` env, `chmod 600`, never in any
response; encryption at rest is Phase 08.

## 0012 — Theme colours come from the API, not a token file · 2026-08-28 · accepted

**Context:** The roadmap said extract `CARD_THEMES` into `packages/tokens` and
generate CSS. But the server already serves palettes at `/api/themes`.
**Decision:** `packages/tokens` owns only the **structural** system — spacing,
radii, the fluid type scale, motion tokens — plus an `applyTheme(theme)` DOM
helper. **Colour** flows from the server's `Theme` at runtime. One source of
truth. **Consequences:** adding a theme is a server change (`pinedaview.themes`),
picked up by every client with no rebuild. Full extraction of the ~20
the original app's themes into `pinedaview.themes` is its own later task.

## 0011 — Phase 03 dependencies + the view model carries its data · 2026-08-28 · accepted

**Decision:** Client build: `vite-plugin-pwa` (installable, offline app-shell),
`@types/node` (dev, for `vite.config.ts`). Browser floor: **ES2020, no legacy
transpile** — modern WebView on Android 9+ is the real target (see
`docs/phases/PHASE_03.md`). `ViewModel` gains `units: str` and
`data: dict[str, Any]` (the store values for on-screen cards) — additive under
v0 (0009), so the client fetches a screen in one request instead of N.
**Consequences:** the SSE payload grows by the visible cards' data; acceptable
for a handful of cards, revisit if a profile ever shows a dozen.

## 0010 — Phase 02 dependencies · 2026-08-28 · accepted

**Decision:** Runtime: `fastapi` + `uvicorn` (the API server; FastAPI's automatic
OpenAPI is what generates the TS client), `httpx` (async HTTP — replaces
`urllib`-in-a-thread from 0008 and doubles as the test client). Dev:
`asgi-lifespan` (runs the app lifespan under `httpx.ASGITransport` in tests).
SQLite stays stdlib `sqlite3` in `asyncio.to_thread` — the registry is tiny and
writes are rare, so no async driver. **Consequences:** four runtime deps for the
whole API surface. TS side adds `openapi-typescript` (dev) in
`packages/protocol`.

## 0009 — v0 wire protocol is frozen · 2026-08-28 · accepted

**Context:** Phase 03's client is built against this contract; churn there means
repeated client rewrites. **Decision:** The pydantic models in
`pinedaview.view` and `pinedaview.api` are the v0 contract. `ViewModel` carries
`version: "v0"`; SSE events carry an incrementing `id` and are named (`view`,
`gone`). The schema is exported to `packages/protocol/openapi.json` (checked in
CI against the code) and `packages/protocol/src/schema.gen.ts` is generated from
it (also CI-checked). **Consequences:** additive changes only within v0 —
new optional fields, new endpoints. A breaking change bumps to `v1` and the
server serves both until clients migrate. The SSE payload is a full `ViewModel`
every time, not a partial delta; optimise later if it matters.

## 0008 — Phase 01 dependencies · 2026-08-28 · accepted

**Context:** The headless core needs typed config and async tests.
**Decision:** Runtime: `pydantic-settings` (pulls `pydantic`) — layered config
sources, validation, nested models for free, and it is the config approach the
roadmap already specified. Dev: `pytest-asyncio` (`asyncio_mode = "auto"`).
HTTP stays on stdlib `urllib` in `asyncio.to_thread` — no `httpx` yet; that
arrives with FastAPI in Phase 02. **Consequences:** one runtime dependency for
all of Phase 01. `mypy` runs the `pydantic.mypy` plugin so `Field(default, …)`
is understood.

## 0007 — Apache-2.0 license · 2026-08-28 · accepted

**Context:** Public repo, meant to be freely forked and extended with third-party
cards. **Decision:** Apache-2.0 — permissive, explicit patent grant, well
understood for plugin ecosystems. **Consequences:** Card authors and forkers can
do essentially anything; every source file carries the short SPDX header
`# SPDX-License-Identifier: Apache-2.0`.

## 0006 — Cards are folders with a declared `needs` list · 2026-08-28 · accepted

**Context:** The original app's features are entangled with core; adding one means
editing `config.py`, `builder.py`, a layout module, and the web server.
**Decision:** A card is `cards/<id>/` — `card.json` (manifest), optional
`provider.py` (`Provider.poll(ctx)`), a `.svelte` view receiving a `ctx`, and its
own assets. The manifest's `needs` (`location`, `network`, `secret:<key>`,
`photos`, `mqtt:<topic>`, `provider:<id>`) is resolved by the server; unmet needs
grey the card in the picker, never crash it. **Consequences:** Core exposes a
stable `ctx` contract (`data`, `fetch`, `secret`, `settings`, `env`, `format`,
chrome components). That contract is also the public REST + SSE API.

## 0005 — Server computes a per-device view model; clients are dumb · 2026-08-28 · accepted

**Context:** Seven layout modes each re-derive "what's in the hero slot" from
state + time + photo count. Porting that logic to JS means writing it seven
times. **Decision:** The server owns the state machine and emits a declarative
view model per device (state, hero, visible cards, theme, alert). The client
resolves a layout config and renders. **Consequences:** All display-timing logic
stays in testable Python. Layouts become JSON, not code.

## 0004 — SSE for the live channel, not WebSocket · 2026-08-28 · accepted

**Context:** Screens need push updates for state, now-playing, timers, config
changes. They send almost nothing back (pairing, layout edits — all fine over
plain HTTP POST). **Decision:** Server-Sent Events over HTTP/2, full snapshot on
connect then deltas. **Consequences:** Simpler server, native browser reconnect,
no socket lifecycle. Revisit only if a card needs high-frequency client input.

## 0003 — Svelte 5 + Vite SPA for the client · 2026-08-28 · accepted

**Context:** Target hardware includes 2 GB, weak-GPU 7-inch tablets with a modern
browser. Need small bundles and a strong built-in animation story (flip,
crossfade, spring, FLIP reflow). **Decision:** Svelte 5 (runes) + Vite, plain SPA

- `vite-plugin-pwa`, TypeScript throughout. Vite legacy plugin once the
  weakest-device spike (Phase 3) sets the browser floor. **Consequences:** No
  virtual DOM on old CPUs; animation primitives are first-class. SvelteKit only if
  SSR settings pages are ever wanted.

## 0002 — FastAPI + Uvicorn for the core · 2026-08-28 · accepted

**Context:** Need async SSE holding many idle long-lived connections cheaply, plus
a free OpenAPI schema to generate the TS client from. **Decision:** FastAPI on a
single Uvicorn worker. One process serves the API and the built `web/dist`
statically. **Consequences:** ~120 MB RSS headless. Pure-Python + SQLite +
Pillow — all have arm64 wheels, no cross-compile.

## 0001 — Monorepo, pnpm workspace · 2026-08-28 · accepted

**Context:** Python core, Svelte client, a shared protocol package, a shared
tokens package — all versioned together. **Decision:** One repo:
`core/` · `web/` · `packages/protocol` · `packages/tokens` · `cards/` · `docs/`.
pnpm workspace for JS; the Python core is its own package. **Consequences:** One
`pnpm -w run check` runs the whole quality gate. Protocol and token changes land
atomically with the code that depends on them.

## 0000 — Separate repo; the original app is untouched · 2026-08-28 · accepted

**Context:** The original app is months of personal tuning and runs in production on
the user's Pi. **Decision:** Greenfield repo. Portable modules (event bus, data
fetchers, static content, photo store, config _values_) are vendor-copied as a
seed, then evolve independently. Runs on port **8090**; may subscribe read-only
to the same MQTT broker alongside the real display. **Consequences:** No shared
package, no coupling. The base repo's `RULES.md` constraints do not apply here.

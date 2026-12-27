# The Photo Clock as video

On a kiosk too small to draw it (a Raspberry Pi), the Photo Clock plays as
video drawn a few minutes ahead by a server with a GPU: each photo's layers
move apart in depth as the camera drifts, and the glass time bends whatever
passes behind it. It's the clock's own glass, layout, photo choice and
settings, so it looks like the live clock, moving.

**The live clock is always underneath.** If a minute is missing, late, broken
or out of step, or the network goes, the video fades out and the live clock
is simply there. Nothing about telling the time depends on any of this.

## How it works

```
photos ──> clock-prep ──> layers/<photo>/        (once a photo, ~30 s)
                               │
kiosk ──layout──> pineda-web ──> clock-render ──> /run/pineda-clock-video/<job>/<minute>.mp4
  ^                    │                                    │
  └──── 2 s pieces ────┴────────────────────────────────────┘
```

1. **`clock-render/prep.py`** (`pineda-clock-prep`) splits each approved photo
   into layers: the background with the subject painted out (LaMa), the
   subject on clean edges (the server's own cutout), how far away everything
   is (Depth Anything V2), and any small lights, which twinkle. It then judges
   how far the photo can move without showing its seams. If someone in the
   background was half hidden, the fill would finish their face with one that
   isn't theirs (YuNet finds these): there the camera still moves, but the
   layers stay together, so nothing hidden comes into view.
2. **The kiosk** (`web/src/components/ClockVideo.svelte`) posts how its clock
   is laid out to `POST /api/clock-video/screen`, every 20 s, and gets back
   what's ready. A different layout is a different _job_, so changing a
   setting shows the live clock for a minute or two while its video is drawn.
3. **`clock-render/render.py`** (`pineda-clock-render`) asks pineda-web what's
   wanted and keeps three minutes ready. The drawing is a page
   (`web/clock-video/`) in a headless Chromium, using the same glass code as
   the kiosk; frames go to ffmpeg's GPU encoder. Every minute is checked (all
   2,400 frames, 30 pieces, nothing blank) before it's listed.
4. **The player** (`web/src/lib/clockVideo.ts`) fetches two-second pieces about
   seven seconds ahead and holds the video to the wall clock.

A minute is a function of the time alone: photos change at :06, :18, :30, :42
and :54 (12 s each, clear of the minute turning), so any minute can be drawn
again, or joined halfway.

**Where the time stands.** Where the photo is calm, but never on a face if
that can be helped: the photo slides, or the time moves across or to the
bottom of the screen (DECISIONS 0057). The live clock follows the same rule.
The faces are in pineda-web's own record of each photo
(`curl -s SERVER/api/photos`, `faces`), found when it's uploaded.

**Two servers.** Run the services on both. Only the one the kiosk is talking
to is asked for anything, so the other rests, and takes over by itself when
the kiosk fails over: the live clock shows for a minute or two in between.

**When it plays.** On a Pi, with _3D drift_ on, a glass look, and the time in
one row. Not while music plays (its card and tint are live), under the rain
radar, or for 30 s after a swipe from the game controller.

## Setting it up

Optional, and only worth it for a Pi kiosk: it needs a server with a GPU that
encodes H.264 over VA-API (AMD or Intel), `ffmpeg`, `uv`, `pnpm`, and about
8 GB of disk in `/opt/pineda-clock-render`. Everything else works without it.

On each server, from a checkout, as root:

```bash
pnpm install
scripts/ops/install-clock-render.sh --gpu /dev/dri/renderD128
# the second box: copy the models and finished layers from the first
scripts/ops/install-clock-render.sh --gpu /dev/dri/renderD129 --from first-box
```

With more than one GPU, `ls -l /dev/dri/by-path` and `lspci` say which is
which. AMD needs `mesa-va-drivers`. Then in `/etc/pineda-web/config.toml`:

```toml
[clock_video]
dir = "/run/pineda-clock-video"
```

and restart `pineda-web`. Settings for the services are in
`/etc/pineda-web/clock-render.env` (`SERVER`, `PHOTOS`, `GPU`, `THREADS`,
`DEPTH_MODEL`).

**Updating.** `pineda-update` doesn't touch these. Run the script again after a
change to `clock-render/`, `web/clock-video/`, or the clock's glass
(`web/src/lib/glass*.ts`).

**Turning it off.** _3D drift_ off in the clock's settings, for the display;
or remove `[clock_video]` and
`systemctl disable --now pineda-clock-render pineda-clock-prep`.

## New photos

Nothing to do. An approved upload is prepared within about a minute and is
the next photo on. A deleted one is never shown again: minutes that hold it
are withdrawn at once, and its layers are deleted. A photo turned by hand
isn't drawn as video.

To look at how photos will move, a sheet at a time:

```bash
cd /opt/pineda-clock-render/app
PLAYWRIGHT_BROWSERS_PATH=../browsers ../venv/bin/python preview.py ../layers /tmp/sheets
PLAYWRIGHT_BROWSERS_PATH=../browsers ../venv/bin/python preview.py ../layers /tmp/sheets --flagged
```

To change one, edit `move` in its `layers/<key>/meta.json` (1 is all the
movement, 0 none). To prepare it again:

```bash
../venv/bin/python prep.py /var/lib/pineda-web/photos ../layers --only NAME --redo \
  --lama ../models/big-lama.pt --faces ../models/face_detection_yunet_2023mar.onnx
```

## When something's wrong

| What you see                                                      | Look at                                                                                                                                                                                                                                                                                   |
| ----------------------------------------------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Never video, only the live clock                                  | `curl -s SERVER/api/clock-video/screen`: 404 means no display has asked (not a Pi, drift off, stacked, music on). Then `journalctl -u pineda-clock-render -n 50`                                                                                                                          |
| `"enabled": false`                                                | `[clock_video] dir` isn't set, or the renderer isn't running: there's no `index.json` in it                                                                                                                                                                                               |
| Video stops every minute or so, and `pineda-web` keeps restarting | `journalctl -t pineda-sync-standby` says `the standby has changes` each time: something the kiosk sends is being counted as a save on the standby. Add its path to `_EPHEMERAL` in `core/src/pinedaview/standby.py`                                                                       |
| The time stands on a face                                         | `faces` for that photo in `/api/photos`. `null`: never looked for (pineda-web needs its `depth` extra; it looks when it starts). `[]` or a face missing: the finder didn't see it, as with profiles and the backs of heads. Listed: faces fill the photo, and this was the least bad spot |
| Video comes and goes                                              | `journalctl -u pineda-web \| grep clock-video`: the kiosk reports why each time. `ran dry`: drawn or fetched too late. `HTTP 404`: the server restarted or failed over. `decode`: the kiosk's decoder. `stalled`, `out by`: the kiosk is too busy                                         |
| `a minute failed` in the renderer's log                           | The reason follows. It starts a new browser and tries again, waiting longer each time                                                                                                                                                                                                     |
| Drawn slower than about 40 s a minute                             | Something else has the GPU, or the browser fell to software: the `job …: drawn by` line must name the GPU                                                                                                                                                                                 |
| `CPU 88°C: resting`                                               | It stops drawing until the box is 10 degrees cooler (`--hot`); the live clock shows                                                                                                                                                                                                       |
| A new photo never appears                                         | `journalctl -u pineda-clock-prep`; a photo it gave up on leaves `layers/<key>.failed` with the reason. Delete that to try again                                                                                                                                                           |
| Coloured rubbish along the bottom edge                            | The video is taller than the kiosk's decoder can take (1088 lines on a Pi 4): `OUT` in `encoder.py`                                                                                                                                                                                       |
| One photo looks torn or doubled                                   | Lower its `move` (above)                                                                                                                                                                                                                                                                  |
| Smoothness                                                        | `what: clock-video` in `GET /api/now-showing/motion` gives frames shown and dropped, every ten minutes                                                                                                                                                                                    |

Restarting either service is always safe.

## What it costs

A minute of clock is about 100 MB at 1728×1080, 40 frames a second, 14 Mbit/s,
and takes a mid-range GPU 11 to 15 seconds. It's kept in memory (`/run`), never
on disk, and the kiosk doesn't store it either. A photo's layers are about
4 MB. The browser holds about 250 MB of GPU memory.

Why 40 and not 60: a Pi 4 can't keep up with 60. At 40 it shows about 38 of
them in the kiosk's browser, and the movement is slow enough not to tell.

The live clock underneath bakes nothing while the video covers it: the
decoder shares its GPU, and one bake froze the picture for seconds at every
minute. If the video goes, plain figures show the time until its glass is ready.

Why 1080 lines: a Pi 4's H.264 decoder stops at 1088. Past that it reports no
error, and the rows below come out as coloured rubbish. The clock is drawn at
1920×1200 and shrunk by the encoder (`OUT` in `encoder.py`). Frame counts don't
show this: after changing the size, look at a screenshot from the Pi itself.

## Licences

LaMa and Depth Anything V2 Small are Apache-2.0, YuNet is MIT. The larger
**Depth Anything V2 Large is CC-BY-NC-4.0**: it finds finer edges and is fine
at home, but not for anything commercial. To use it, install with
`DEPTH_MODEL=depth-anything/Depth-Anything-V2-Large-hf` in front of the
command. Only YuNet is in this repository (`core/src/pinedaview/models/`, for
finding faces); no photos, layers or video are.

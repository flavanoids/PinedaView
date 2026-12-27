# @pineda-web/client

The dashboard, as an installable web app. Svelte 5 + Vite. Renders the view
model the server streams over SSE; no display logic lives here.

```bash
# from the repo root, in one terminal:
uv run --project core pineda-web serve --location "Austin"

# in another:
pnpm --filter @pineda-web/client dev      # http://localhost:5173, /api proxied to :8090
```

Set `VITE_API_URL` to point the dev proxy elsewhere.

## Layout of the source

| Path                                      | What                                                                                                                                                   |
| ----------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------ |
| `lib/connection.svelte.ts`                | SSE stream → current `ViewModel`, reconnect status, `localStorage` last-good                                                                           |
| `lib/time.svelte.ts`                      | ticking clock + `remaining(target)` for the countdown                                                                                                  |
| `lib/tier.svelte.ts`                      | motion tier detection (`lite` / `standard` / `rich`) → `<html data-motion>`                                                                            |
| `lib/platform.svelte.ts`                  | Raspberry Pi & platform detection (`detectPi`)                                                                                                         |
| `lib/daypart.ts`                          | solar elevation / daypart ambient tint calculation                                                                                                     |
| `lib/photoPick.ts`                        | Photo Clock's next photo: shuffle, recent memory, bursts, time-of-day lean                                                                             |
| `lib/photoClockGeometry.ts`               | Photo Clock's maths: cutout masks, cover crops, how much the subject hides                                                                             |
| `lib/clockVideo.ts`                       | Plays the Photo Clock's drawn minutes in step with the wall clock (`components/ClockVideo.svelte`)                                                     |
| `../clock-video/`                         | The page `clock-render` draws that video in ([docs/CLOCK_VIDEO.md](../docs/CLOCK_VIDEO.md))                                                            |
| `lib/photoShare.svelte.ts`                | The photo on screen, shared by the Photo Clock and Photo card across a handoff                                                                         |
| `lib/display.svelte.ts`                   | blackout window, brightness, and screen state management                                                                                               |
| `lib/frame.svelte.ts`                     | picture-frame inset (`frame_inset` → `--frame-x`): content moves in, photos fill                                                                       |
| `lib/clockface.svelte.ts`                 | clock face registry, selection, and preview state                                                                                                      |
| `lib/edit.svelte.ts`                      | layout editor and card rearranging state                                                                                                               |
| `lib/idle.svelte.ts`                      | idle detection (`data-idle="true"`) to pause decorative work                                                                                           |
| `lib/settle.ts`                           | settled value change easing action                                                                                                                     |
| `lib/balloon.ts`                          | camera alert entrance/exit transitions (Option 3 PIP glass dock slide & fade; balloon inflate/deflate)                                                 |
| `lib/loadGuess.ts`                        | guessed load percentage for the camera card while its video connects                                                                                   |
| `lib/collage.ts`                          | image search collage layout: fill-the-screen templates, shapes matched to tiles                                                                        |
| `lib/mapView.ts`                          | the map card's geometry: the zoom that fits its pins and route, the Esri tiles covering the screen, lat/lon → px                                       |
| `lib/nesPad.ts`                           | the game controller as NES buttons, players 1 and 2 (GameTakeover)                                                                                     |
| `lib/padControls.ts`                      | the controller outside a game: PS4 button names, media/photo/menu/help actions, held-button repeat                                                     |
| `components/PadLayer.svelte`              | loads on the first controller press: media remote, photo steps, menu (PadMenu) and help (PadHelp)                                                      |
| `components/PadMenu.svelte`               | the controller menu (games shelf): gliding highlight, edge bump, launch zoom                                                                           |
| `components/PadHelp.svelte`               | the controller help page; `PadGlyph.svelte` draws the PS4 buttons                                                                                      |
| `components/VoiceTrainingTakeover.svelte` | Antigua's voice training: the word to say fills as the mic hears it (SSE `voice_level`), three spots along the bottom                                  |
| `components/GameTakeover.svelte`          | a NES game full screen: emulator, saves, count-in, in-game touchpad menu                                                                               |
| `lib/uiSounds.ts`                         | the menu's Web Audio clicks (`UI_SOUNDS` turns them off)                                                                                               |
| `components/BootIntro.svelte`             | the console-style boot before a game: the PD ring mark assembles on Blush; ✕/Start skips                                                               |
| `lib/bootChime.ts`                        | the boot intro's synthesised swell, crystal chord and deep chime (Web Audio, no samples)                                                               |
| `lib/chartView.ts`                        | the chart card's geometry: round axis ticks, points and bars, the x labels that fit, the high and low printed on it                                    |
| `lib/wizard.svelte.ts`                    | first-run onboarding wizard flow and drafts                                                                                                            |
| `lib/shuffle.svelte.ts`                   | dynamic shuffle queue controller, card dwell timers, and ambient rotation                                                                              |
| `lib/cellMotion.ts`                       | 60fps FLIP animation elevating cards into the hero slot                                                                                                |
| `lib/musicVideos.ts`                      | the music display's clip order (`ClipPicker`: shuffle bag, the playing song's own clips, broken clips skipped) and its dropped-frame guard (hard cuts) |
| `lib/glance.ts`                           | the glance line's items: "{since}" wording, when rain earns a radar look                                                                               |
| `lib/coverTint.ts`                        | an album cover's average colour, for tinting the glass/panel it sits on                                                                                |
| `lib/glassField.ts`                       | the glass's shape maths with no page in it: distance field, lens, the melt field + slope, packing, a melt's flow (optimal transport)                   |
| `lib/glassWorker.ts`                      | a minute's glass bake off the main thread (`bakeShapeOff`): fields, lens, shadows via OffscreenCanvas                                                  |
| `lib/glassFestive.ts`                     | the Christmas glass (red and green, candy cane, ice, snow): GLSL plugged into the everyday shader, imported only when chosen                           |
| `lib/iceTile.ts`                          | the seeded, seamless tile of cracks and frost the ice look bends light with                                                                            |
| `lib/holidayLights.ts`                    | the string lights' pictures (`assets/lights`, made by `scripts/holiday-lights`), their twinkle and the copy the glass reflects                         |
| `lib/diagnostics.ts`                      | what a screen reports about its animations (melt, clips) and how much: first few after a load, then anomalies; `?diag=` (docs/DEBUGGING.md)            |
| `lib/themeHelpers.ts`                     | WCAG luminance, dynamic ink contrast calculation, and palette harmony generation                                                                       |
| `layouts/*.json` + `resolve.ts`           | responsive grid config (`wide_grid`, `square_grid`, etc.) picked by width                                                                              |
| `components/`                             | `Stage`, `Hero`, `Card`, the `*Takeover` cards, `PairCode`, `ThemeStudio`, `Settings`, etc.                                                            |
| `cards/`                                  | one Svelte component per card id + `index.ts` registry fallback                                                                                        |

Motion tiers and the on-hardware visual pass: see
[`../docs/plans/phases/PHASE_03.md`](../docs/plans/phases/PHASE_03.md).

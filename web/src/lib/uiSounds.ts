// SPDX-License-Identifier: Apache-2.0
/**
 * The controller menu's console-style clicks (components/PadLayer), made
 * with Web Audio rather than files: a tick to move, a rising pair to choose,
 * a falling one to go back, a soft thud at an edge, and a swell to open.
 * Quiet on purpose: they play through the kitchen speakers, over the music.
 */

export type UiSound = "move" | "select" | "back" | "edge" | "open";

/** Off switch, should the household not want them. */
export const UI_SOUNDS = true;
const LEVEL = 0.05;

let ctx: AudioContext | null = null;

function audio(): AudioContext | null {
  if (!UI_SOUNDS || typeof AudioContext === "undefined") return null;
  ctx ??= new AudioContext();
  if (ctx.state === "suspended") void ctx.resume();
  return ctx;
}

/**
 * Make the audio context ahead, in a quiet moment: the first one after the
 * kiosk's Chromium starts holds its main thread ~1.1 s on the Pi (it starts
 * Chromium's audio service), which froze the menu's first opening. Left
 * suspended, so it holds no audio stream open until a sound plays.
 */
export function warmUiSounds(): void {
  if (!UI_SOUNDS || typeof AudioContext === "undefined" || ctx) return;
  ctx = new AudioContext();
  void ctx.suspend();
}

/** One soft, enveloped tone: `f0` → `f1` Hz over `ms`, `at` ms from now. */
function tone(
  a: AudioContext,
  f0: number,
  f1: number,
  ms: number,
  at = 0,
  level = LEVEL,
  type: OscillatorType = "sine",
): void {
  const t = a.currentTime + at / 1000;
  const end = t + ms / 1000;
  const osc = a.createOscillator();
  const gain = a.createGain();
  osc.type = type;
  osc.frequency.setValueAtTime(f0, t);
  osc.frequency.exponentialRampToValueAtTime(f1, end);
  gain.gain.setValueAtTime(0.0001, t);
  gain.gain.exponentialRampToValueAtTime(level, t + 0.006);
  gain.gain.exponentialRampToValueAtTime(0.0001, end);
  osc.connect(gain).connect(a.destination);
  osc.start(t);
  osc.stop(end + 0.02);
}

export function play(sound: UiSound): void {
  const a = audio();
  if (!a) return;
  switch (sound) {
    case "move":
      tone(a, 1900, 1500, 45, 0, LEVEL * 0.7);
      break;
    case "select":
      tone(a, 880, 900, 70);
      tone(a, 1320, 1360, 110, 55);
      break;
    case "back":
      tone(a, 1100, 1050, 60);
      tone(a, 740, 700, 100, 50);
      break;
    case "edge":
      tone(a, 180, 120, 90, 0, LEVEL * 1.4, "triangle");
      break;
    case "open":
      tone(a, 520, 780, 180, 0, LEVEL * 0.8);
      tone(a, 1040, 1560, 220, 40, LEVEL * 0.4);
      break;
  }
}

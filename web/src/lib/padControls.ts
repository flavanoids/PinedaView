// SPDX-License-Identifier: Apache-2.0
/**
 * The kiosk's game controller outside a game: a media remote, a photo
 * stepper, a menu and a help page (components/PadLayer). Named after the
 * PlayStation 4 pad the household uses; Chromium gives it (and an Xbox pad)
 * the "standard" layout, so the indexes are the same for any of them.
 *
 * In a game GameTakeover reads the pad itself (lib/nesPad) and this is off.
 *
 * On the kiosk (Linux, hid-playstation) the touchpad is a separate mouse,
 * not button 17: PadLayer takes its clicks as "touchpad". Elsewhere (a
 * Chromium that maps it) button 17 does the same.
 */

import type { PadLike } from "./nesPad";

export type PadButton =
  | "cross"
  | "circle"
  | "square"
  | "triangle"
  | "l1"
  | "r1"
  | "l2"
  | "r2"
  | "share"
  | "options"
  | "l3"
  | "r3"
  | "up"
  | "down"
  | "left"
  | "right"
  | "ps"
  | "touchpad";

/** The standard layout's button order. */
const BY_INDEX: readonly PadButton[] = [
  "cross",
  "circle",
  "square",
  "triangle",
  "l1",
  "r1",
  "l2",
  "r2",
  "share",
  "options",
  "l3",
  "r3",
  "up",
  "down",
  "left",
  "right",
  "ps",
  "touchpad",
];

/** How far the stick goes before it counts as the d-pad. */
const STICK = 0.6;

/** What's held on one pad; the left stick counts as the d-pad. */
export function padButtons(pad: PadLike): Set<PadButton> {
  const down = new Set<PadButton>();
  pad.buttons.forEach((b, i) => {
    const name = BY_INDEX[i];
    if (name && b.pressed) down.add(name);
  });
  const [x = 0, y = 0] = pad.axes;
  if (x <= -STICK) down.add("left");
  if (x >= STICK) down.add("right");
  if (y <= -STICK) down.add("up");
  if (y >= STICK) down.add("down");
  return down;
}

/** Every connected pad's buttons together: any pad works the remote. */
export function heldOnAny(pads: readonly (PadLike | null)[]): Set<PadButton> {
  const down = new Set<PadButton>();
  for (const pad of pads) if (pad) for (const b of padButtons(pad)) down.add(b);
  return down;
}

export type MediaAction =
  "play_pause" | "next" | "previous" | "volume_up" | "volume_down";

export type PadAction =
  | { kind: "media"; action: MediaAction }
  | { kind: "photo"; dir: 1 | -1 }
  | { kind: "menu" }
  | { kind: "help" }
  | { kind: "move"; dir: "up" | "down" | "left" | "right" }
  | { kind: "select" }
  | { kind: "back" };

/** What's on screen: nothing of ours, the menu, or the help page. */
export type PadContext = "idle" | "menu" | "help";

const IDLE: Partial<Record<PadButton, PadAction>> = {
  cross: { kind: "media", action: "play_pause" },
  l1: { kind: "media", action: "previous" },
  r1: { kind: "media", action: "next" },
  up: { kind: "media", action: "volume_up" },
  down: { kind: "media", action: "volume_down" },
  left: { kind: "photo", dir: -1 },
  right: { kind: "photo", dir: 1 },
  // The touchpad is the big easy button: the menu (asked 2026-11-27).
  touchpad: { kind: "menu" },
  options: { kind: "help" },
};

const MENU: Partial<Record<PadButton, PadAction>> = {
  up: { kind: "move", dir: "up" },
  down: { kind: "move", dir: "down" },
  left: { kind: "move", dir: "left" },
  right: { kind: "move", dir: "right" },
  cross: { kind: "select" },
  circle: { kind: "back" },
  touchpad: { kind: "back" },
  triangle: { kind: "help" },
  options: { kind: "help" },
};

const HELP: Partial<Record<PadButton, PadAction>> = {
  cross: { kind: "back" },
  circle: { kind: "back" },
  options: { kind: "back" },
  touchpad: { kind: "back" },
  triangle: { kind: "back" },
};

const MAPS: Record<PadContext, Partial<Record<PadButton, PadAction>>> = {
  idle: IDLE,
  menu: MENU,
  help: HELP,
};

export function actionFor(
  button: PadButton,
  context: PadContext,
): PadAction | null {
  return MAPS[context][button] ?? null;
}

/** Held this long, a button that repeats (the d-pad) starts repeating… */
export const REPEAT_AFTER_MS = 450;
/** …this often. */
export const REPEAT_EVERY_MS = 160;

/** Whether a press of `button` in `context` repeats while held. */
export function repeats(button: PadButton, context: PadContext): boolean {
  const a = actionFor(button, context);
  return (
    a?.kind === "move" ||
    (a?.kind === "media" &&
      (a.action === "volume_up" || a.action === "volume_down"))
  );
}

/**
 * The presses to act on now: buttons that just went down, and held
 * repeating buttons that are due. `since` maps each held button to when it
 * went down (or last repeated); it's updated in place.
 */
export function presses(
  before: ReadonlySet<PadButton>,
  now: ReadonlySet<PadButton>,
  since: Map<PadButton, number>,
  t: number,
  context: PadContext,
): PadButton[] {
  const out: PadButton[] = [];
  for (const b of since.keys()) if (!now.has(b)) since.delete(b);
  for (const b of now) {
    if (!before.has(b)) {
      since.set(b, t);
      out.push(b);
    } else if (repeats(b, context)) {
      const at = since.get(b) ?? t;
      // The first repeat waits REPEAT_AFTER_MS; `since` is then moved on so
      // the next ones come every REPEAT_EVERY_MS.
      if (t - at >= REPEAT_AFTER_MS) {
        since.set(b, t - REPEAT_AFTER_MS + REPEAT_EVERY_MS);
        out.push(b);
      }
    }
  }
  return out;
}

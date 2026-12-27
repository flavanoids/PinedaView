// SPDX-License-Identifier: Apache-2.0
/**
 * The kiosk's Bluetooth controller, as NES buttons. Chromium hands most pads
 * over in the "standard" layout (Xbox-style: 0 bottom, 1 right, 2 left, 3
 * top face button; 8 select, 9 start, 12-15 the d-pad). The NES pad has B on
 * the left and A on the right, so the bottom and left face buttons are B,
 * the right and top ones A; the left stick works as the d-pad too.
 *
 * Two pads make two players: the first one connected is player 1, the next
 * player 2 (the game's own 2 PLAYER mode); a third is left out.
 *
 * The emulator's own gamepad driver is off (GameTakeover), so this is the only
 * reader: the screen also needs every press to tell five idle minutes.
 */

export type NesButton =
  "a" | "b" | "select" | "start" | "up" | "down" | "left" | "right";

export interface PadLike {
  buttons: readonly { pressed: boolean }[];
  axes: readonly number[];
}

const BUTTONS: Record<number, NesButton> = {
  0: "b",
  1: "a",
  2: "b",
  3: "a",
  8: "select",
  9: "start",
  12: "up",
  13: "down",
  14: "left",
  15: "right",
};

/** How far the stick goes before it counts as the d-pad. */
const STICK = 0.5;

export function pressed(pad: PadLike): Set<NesButton> {
  const down = new Set<NesButton>();
  pad.buttons.forEach((b, i) => {
    const name = BUTTONS[i];
    if (name && b.pressed) down.add(name);
  });
  const [x = 0, y = 0] = pad.axes;
  if (x <= -STICK) down.add("left");
  if (x >= STICK) down.add("right");
  if (y <= -STICK) down.add("up");
  if (y >= STICK) down.add("down");
  return down;
}

/** Players 1 and 2: the first two connected pads, in the order they came. */
export function pressedByPlayer(
  pads: readonly (PadLike | null)[],
): [Set<NesButton>, Set<NesButton>] {
  const [one, two] = pads.filter((p): p is PadLike => p !== null);
  return [one ? pressed(one) : new Set(), two ? pressed(two) : new Set()];
}

/** What went down and what came up between two polls. */
export function changes(
  before: ReadonlySet<NesButton>,
  now: ReadonlySet<NesButton>,
): { down: NesButton[]; up: NesButton[] } {
  return {
    down: [...now].filter((b) => !before.has(b)),
    up: [...before].filter((b) => !now.has(b)),
  };
}

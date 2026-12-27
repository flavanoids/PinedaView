// SPDX-License-Identifier: Apache-2.0
import { describe, expect, it } from "vitest";

import type { PadLike } from "./nesPad";
import {
  REPEAT_AFTER_MS,
  REPEAT_EVERY_MS,
  actionFor,
  heldOnAny,
  padButtons,
  presses,
  type PadButton,
} from "./padControls";

function pad(down: number[], axes: number[] = [0, 0]): PadLike {
  return {
    buttons: Array.from({ length: 18 }, (_, i) => ({
      pressed: down.includes(i),
    })),
    axes,
  };
}

describe("padControls", () => {
  it("names a PS4 pad's buttons", () => {
    expect([...padButtons(pad([0, 9, 17]))]).toEqual([
      "cross",
      "options",
      "touchpad",
    ]);
    expect([...padButtons(pad([], [0, 0.9]))]).toEqual(["down"]);
    const both = heldOnAny([pad([4]), null, pad([5])]);
    expect([...both].sort()).toEqual(["l1", "r1"]);
  });

  it("is a remote when nothing of ours is up", () => {
    expect(actionFor("cross", "idle")).toEqual({
      kind: "media",
      action: "play_pause",
    });
    expect(actionFor("r1", "idle")).toEqual({ kind: "media", action: "next" });
    expect(actionFor("left", "idle")).toEqual({ kind: "photo", dir: -1 });
    expect(actionFor("touchpad", "idle")).toEqual({ kind: "menu" });
    expect(actionFor("options", "idle")).toEqual({ kind: "help" });
    expect(actionFor("circle", "idle")).toBeNull();
  });

  it("navigates the menu and closes help", () => {
    expect(actionFor("cross", "menu")).toEqual({ kind: "select" });
    expect(actionFor("circle", "menu")).toEqual({ kind: "back" });
    expect(actionFor("down", "menu")).toEqual({ kind: "move", dir: "down" });
    expect(actionFor("circle", "help")).toEqual({ kind: "back" });
    expect(actionFor("r1", "help")).toBeNull();
  });

  it("repeats the d-pad while held, not the face buttons", () => {
    const since = new Map<PadButton, number>();
    const none = new Set<PadButton>();
    const down = new Set<PadButton>(["down", "cross"]);
    expect(presses(none, down, since, 0, "menu")).toEqual(["down", "cross"]);
    expect(presses(down, down, since, REPEAT_AFTER_MS - 1, "menu")).toEqual([]);
    expect(presses(down, down, since, REPEAT_AFTER_MS, "menu")).toEqual([
      "down",
    ]);
    const next = REPEAT_AFTER_MS + REPEAT_EVERY_MS;
    expect(presses(down, down, since, next - 1, "menu")).toEqual([]);
    expect(presses(down, down, since, next, "menu")).toEqual(["down"]);
    // Let go: it starts again from a fresh press.
    expect(presses(down, none, since, next + 10, "menu")).toEqual([]);
    expect(since.size).toBe(0);
  });

  it("repeats volume but not photos when idle", () => {
    const since = new Map<PadButton, number>();
    const held = new Set<PadButton>(["up", "right"]);
    presses(new Set(), held, since, 0, "idle");
    expect(presses(held, held, since, 1000, "idle")).toEqual(["up"]);
  });
});

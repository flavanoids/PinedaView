// SPDX-License-Identifier: Apache-2.0
import { describe, expect, it } from "vitest";

import { changes, pressed, pressedByPlayer, type PadLike } from "./nesPad";

function pad(down: number[], axes: number[] = [0, 0]): PadLike {
  return {
    buttons: Array.from({ length: 17 }, (_, i) => ({
      pressed: down.includes(i),
    })),
    axes,
  };
}

describe("nesPad", () => {
  it("maps the standard layout to the NES pad", () => {
    expect([...pressed(pad([0]))]).toEqual(["b"]);
    expect([...pressed(pad([1]))]).toEqual(["a"]);
    expect([...pressed(pad([9, 12]))].sort()).toEqual(["start", "up"]);
    expect([...pressed(pad([8, 15]))].sort()).toEqual(["right", "select"]);
    expect(pressed(pad([4, 5, 16])).size).toBe(0); // shoulders, home
  });

  it("uses the stick as the d-pad past halfway", () => {
    expect([...pressed(pad([], [-0.9, 0]))]).toEqual(["left"]);
    expect([...pressed(pad([], [0.2, 0.7]))]).toEqual(["down"]);
    expect(pressed(pad([], [0.3, -0.3])).size).toBe(0);
  });

  it("gives the first two connected pads a player each", () => {
    const [one, two] = pressedByPlayer([
      null,
      pad([0]),
      null,
      pad([9]),
      pad([1]),
    ]);
    expect([...one]).toEqual(["b"]);
    expect([...two]).toEqual(["start"]);
    const [solo, none] = pressedByPlayer([pad([12])]);
    expect([...solo]).toEqual(["up"]);
    expect(none.size).toBe(0);
  });

  it("reports what went down and up", () => {
    const d = changes(new Set(["a", "left"]), new Set(["a", "right"]));
    expect(d).toEqual({ down: ["right"], up: ["left"] });
  });
});

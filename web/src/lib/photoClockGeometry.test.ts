// SPDX-License-Identifier: Apache-2.0
import { describe, expect, it } from "vitest";

import {
  bestSpot,
  clearOfFaces,
  covered,
  coverPenalty,
  dateCorner,
  easeOut,
  figuresCovered,
  fit,
  HEAD_AT,
  lumaFrom,
  lumaIn,
  maskFrom,
  MAX_HIDDEN_DIGIT,
  spotOffset,
  tooTightToMove,
  type Face,
  type Mask,
  type Screen,
} from "./photoClockGeometry";

/** A w × h mask with the subject filling the given cells. */
function mask(
  w: number,
  h: number,
  on: (x: number, y: number) => boolean,
): Mask {
  const rgba = new Uint8Array(w * h * 4);
  for (let y = 0; y < h; y++)
    for (let x = 0; x < w; x++) rgba[(y * w + x) * 4 + 3] = on(x, y) ? 255 : 0;
  return maskFrom(rgba, w, h);
}

describe("maskFrom", () => {
  it("finds the subject's top and the middle of its width", () => {
    const m = mask(100, 100, (x, y) => x >= 60 && x < 80 && y >= 30);
    expect(m.top).toBeCloseTo(0.3);
    expect(m.mid).toBeCloseTo(0.7);
  });

  it("an empty cutout stands in the middle, its top at the bottom", () => {
    const m = mask(10, 10, () => false);
    expect(m.top).toBe(1);
    expect(m.mid).toBe(0.5);
  });
});

describe("fit", () => {
  it("slides a tall photo's crop so the subject's top lands at HEAD_AT", () => {
    // A portrait photo on a wide screen: plenty to crop off top and bottom.
    const m = mask(100, 200, (_x, y) => y >= 120);
    const { scale, y } = fit(m, 1000, 500);
    expect(scale).toBe(10);
    expect(0.6 * 200 * scale + y).toBeCloseTo(HEAD_AT * 500);
  });

  it("centres the subject across when the photo is wider than the screen", () => {
    const m = mask(200, 100, (x) => x >= 150 && x < 170);
    const { scale, x, pos } = fit(m, 500, 1000);
    expect(0.8 * 200 * scale + x).toBeCloseTo(250);
    expect(pos.endsWith("50%")).toBe(true);
  });
});

describe("covered", () => {
  it("is the share of the box the subject fills", () => {
    const m = mask(100, 100, (x) => x < 50);
    const box = { left: 0, top: 0, width: 100, height: 100 };
    expect(covered(m, 100, 100, box, 1)).toBeCloseTo(0.5);
  });
});

describe("figuresCovered", () => {
  const m = mask(100, 100, (x) => x < 20);
  const box = { left: 0, top: 0, width: 100, height: 100 };

  it("rates the worst digit, not the colon", () => {
    // Five cells of 20 px: the subject fills the first ("1") alone.
    const r = figuresCovered(m, 100, 100, box, "12:34");
    expect(r.worst).toBeCloseTo(1);
    expect(r.all).toBeCloseTo(0.2, 1);
  });

  it("stacked, the time is four cells, two rows of two", () => {
    const r = figuresCovered(m, 100, 100, box, "12\n34");
    expect(r.worst).toBeCloseTo(0.4, 1);
    expect(r.all).toBeCloseTo(0.2, 1);
  });

  it("ignores a subject over the colon", () => {
    const colon = mask(100, 100, (x) => x >= 40 && x < 60);
    const r = figuresCovered(colon, 100, 100, box, "12:34");
    expect(r.worst).toBe(0);
  });
});

describe("lumaIn", () => {
  it("is bright and calm over a flat white box, busy over stripes", () => {
    const w = 10;
    const flat = { w, h: w, L: new Float32Array(w * w).fill(1) };
    const box = { left: 0, top: 0, width: 100, height: 100 };
    expect(lumaIn(flat, 100, 100, box)).toEqual({ luma: 1, busy: 0 });
    const stripes = {
      w,
      h: w,
      L: Float32Array.from({ length: w * w }, (_, k) => k % 2),
    };
    expect(lumaIn(stripes, 100, 100, box).busy).toBeGreaterThan(0.5);
  });
});

describe("easeOut", () => {
  it("runs from 0 to 1, ahead of linear", () => {
    expect(easeOut(0)).toBeCloseTo(0);
    expect(easeOut(1)).toBeCloseTo(1);
    expect(easeOut(0.5)).toBeGreaterThan(0.5);
  });
});

const SCREEN: Screen = { width: 1000, height: 600, fx: 20, fy: 20 };
const FIG = { w: 300, h: 150, top: 100 };

describe("spotOffset", () => {
  it("stays put at the centre or before the figures are measured", () => {
    expect(spotOffset("centre", FIG, SCREEN)).toEqual([0, 0]);
    expect(spotOffset("left", null, SCREEN)).toEqual([0, 0]);
  });
  it("moves left and right by the room to the frame", () => {
    // 500 - 20 - 60 - 150
    expect(spotOffset("right", FIG, SCREEN)).toEqual([270, 0]);
    expect(spotOffset("left", FIG, SCREEN)).toEqual([-270, 0]);
  });
  it("moves down, the middle no further than the screen's middle", () => {
    // 600 - 20 - 66 - 100 - 150: above the line of text along the bottom
    expect(spotOffset("low", FIG, SCREEN)).toEqual([0, 264]);
    expect(spotOffset("low-left", FIG, SCREEN)).toEqual([-270, 264]);
    // 1000 - 20 - 60 - 100 - 150 on a tall screen
    const tall = { ...SCREEN, width: 600, height: 1000 };
    expect(spotOffset("low", FIG, tall)).toEqual([0, 670]);
    expect(spotOffset("middle", FIG, SCREEN)).toEqual([0, 125]);
  });
  it("calls a narrow screen too tight to move", () => {
    expect(tooTightToMove(SCREEN, FIG, false)).toBe(false);
    expect(tooTightToMove(SCREEN, { ...FIG, w: 800 }, false)).toBe(true);
  });
});

describe("bestSpot", () => {
  it("moves only for a clearly calmer side", () => {
    const busy = { centre: 0.4, left: 0.1, right: 0.38, middle: 0, low: 0 };
    expect(bestSpot(false, (s) => busy[s])).toBe("left");
    expect(bestSpot(false, (s) => ({ ...busy, left: 0.35 })[s])).toBe("centre");
    expect(
      bestSpot(true, (s) => ({ ...busy, middle: 0.5, low: 0.01 })[s]),
    ).toBe("low");
  });
});

describe("coverPenalty", () => {
  it("weighs a hidden digit above a mostly clear box", () => {
    expect(coverPenalty({ all: 0, worst: 0 })).toBe(0);
    expect(coverPenalty({ all: 0.1, worst: MAX_HIDDEN_DIGIT })).toBeCloseTo(
      0.8,
    );
    expect(coverPenalty({ all: 0.35, worst: 0.2 })).toBeCloseTo(0.26);
  });
});

describe("dateCorner", () => {
  it("goes opposite the time and around an avoided corner", () => {
    expect(dateCorner(null, SCREEN, "left", null)).toBe("tr");
    expect(dateCorner(null, SCREEN, "right", null)).toBe("tl");
    expect(dateCorner(null, SCREEN, "centre", "tl")).toBe("tr");
    expect(dateCorner(null, SCREEN, undefined, null)).toBe("tl");
  });
  it("picks the corner the subject leaves clear", () => {
    const leftSubject = mask(20, 12, (x, y) => x < 8 && y < 4);
    expect(dateCorner(leftSubject, SCREEN, "centre", null)).toBe("tr");
  });
});

describe("lumaFrom", () => {
  it("weighs green the most", () => {
    const rgba = [255, 0, 0, 255, 0, 255, 0, 255, 255, 255, 255, 255];
    const { w, h, L } = lumaFrom(rgba, 3, 1);
    expect([w, h]).toEqual([3, 1]);
    expect(L[0]).toBeCloseTo(0.2126);
    expect(L[1]).toBeCloseTo(0.7152);
    expect(L[2]).toBeCloseTo(1);
  });
});

describe("clearOfFaces", () => {
  const S: Screen = { width: 1600, height: 1000, fx: 0, fy: 0 };
  const F = { w: 800, h: 250, top: 90 };
  const luma = (w: number, h: number) => ({
    w,
    h,
    L: new Float32Array(w * h).fill(0.5),
  });
  const wide = luma(96, 60); // the screen's own shape: nothing cropped off
  const look = (faces: Face[], mask: Mask | null = null, lm = wide) =>
    clearOfFaces({ mask, luma: lm, faces }, S, F, "10:28", "centre");

  it("leaves the time alone when no face is under it", () => {
    expect(look([])).toBeNull();
    expect(look([[0.45, 0.6, 0.1, 0.2]])).toBeNull();
  });

  it("moves across when that clears the face", () => {
    // Under the figures' right end at the centre, clear of them on the left.
    expect(look([[0.68, 0.15, 0.07, 0.15]])?.spot).toBe("left");
  });

  it("drops to the bottom when faces fill the top", () => {
    const row: Face[] = [0.1, 0.3, 0.5, 0.7, 0.85].map((x) => [
      x,
      0.15,
      0.1,
      0.18,
    ]);
    expect(look(row)?.spot).toMatch(/^low/);
  });

  it("slides a photo with room to spare rather than move the time", () => {
    // Twice the screen's height; a face behind the subject, level with
    // the time in the photo's own crop.
    const m = mask(96, 120, (x, y) => x > 84 && y > 45);
    const face: Face = [0.44, 0.4, 0.1, 0.06];
    const got = clearOfFaces(
      { mask: m, luma: luma(96, 120), faces: [face] },
      S,
      F,
      "10:28",
      "centre",
    );
    expect(got?.spot).toBe("centre");
    const { y } = fit({ ...m, crop: got?.crop }, S.width, S.height);
    expect(y + face[1] * 2000).toBeGreaterThan(F.top + F.h - 10);
  });

  it("doesn't count a face the time goes behind", () => {
    const m = mask(96, 60, (x, y) => x >= 44 && x < 52 && y >= 14);
    expect(look([[0.47, 0.26, 0.06, 0.1]], m)).toBeNull();
  });
});

describe("fit with a chosen crop", () => {
  it("uses it instead of the subject's", () => {
    const m = mask(100, 200, () => true);
    const got = fit({ ...m, crop: [0.5, 1] }, 1000, 500);
    expect(got.y).toBe(-1500);
    expect(got.pos).toBe("50% 100%");
  });
});

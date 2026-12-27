// SPDX-License-Identifier: Apache-2.0
import { describe, expect, it } from "vitest";

import { chartView, decimalsFor, format, niceTicks } from "./chartView";

const box = {
  width: 1000,
  height: 500,
  left: 80,
  right: 20,
  top: 40,
  bottom: 50,
};
const week = ["Wed", "Thu", "Fri", "Sat", "Sun", "Mon", "Tue"];

describe("niceTicks", () => {
  it("covers the range in round steps", () => {
    expect(niceTicks(49, 74)).toEqual([40, 50, 60, 70, 80]);
    expect(niceTicks(0.3, 2.9)).toEqual([0, 1, 2, 3]);
    expect(niceTicks(181.2, 186.9)).toEqual([180, 182, 184, 186, 188]);
  });
  it("opens up a flat line", () => {
    const t = niceTicks(72, 72);
    expect(t[0]).toBeLessThan(72);
    expect(t.at(-1)).toBeGreaterThan(72);
  });
});

describe("format", () => {
  it("puts the unit where it's read", () => {
    expect(format(74, "°", 0)).toBe("74°");
    expect(format(1234.5, "$", 2)).toBe("$1,234.50");
    expect(format(-3, "$", 0)).toBe("-$3");
    expect(format(40, "%", 0)).toBe("40%");
    expect(format(0.25, "in", 2)).toBe("0.25 in");
    expect(format(42, "AQI", 0)).toBe("42 AQI");
  });
  it("uses as many decimals as the ticks need", () => {
    expect([
      decimalsFor(10),
      decimalsFor(2.5),
      decimalsFor(0.2),
      decimalsFor(0.25),
    ]).toEqual([0, 1, 1, 2]);
  });
});

describe("chartView", () => {
  const hi = [70, 74, 66, null, 61, 63, 68];
  const lo = [51, 55, 49, 45, 44, 47, 50];
  const series = [
    { name: "High", values: hi },
    { name: "Low", values: lo },
  ];

  it("runs a line edge to edge and breaks it at a gap", () => {
    const v = chartView(week, series, "line", "°", box);
    const runs = v.runs[0]!;
    expect(runs).toHaveLength(2);
    expect(runs[0]![0]!.x).toBe(80);
    expect(runs[1]!.at(-1)!.x).toBe(980);
    expect(v.runs[1]).toHaveLength(1);
    // Higher values sit higher on the screen.
    expect(runs[0]![1]!.y).toBeLessThan(runs[0]![0]!.y);
    expect(v.ticks.map((t) => t.label)).toEqual([
      "40°",
      "50°",
      "60°",
      "70°",
      "80°",
    ]);
    expect(v.ticks[0]!.y).toBe(450);
    expect(v.ticks.at(-1)!.y).toBe(40);
  });

  it("prints the first series' high and the last one's low", () => {
    const v = chartView(week, series, "line", "°", box);
    expect(v.callouts.map((c) => [c.label, c.above])).toEqual([
      ["74°", true],
      ["44°", false],
    ]);
    expect(v.callouts[0]!.x).toBe(v.runs[0]![0]![1]!.x);
  });

  it("stands bars on zero, grouped by label", () => {
    const v = chartView(
      ["Mon", "Tue"],
      [{ name: "Rain", values: [0.2, 1.4] }],
      "bar",
      "in",
      box,
    );
    expect(v.ticks[0]!.label).toBe("0.0 in");
    const [a, b] = v.bars[0]!;
    expect(a!.y + a!.h).toBeCloseTo(v.baseline);
    expect(b!.h).toBeGreaterThan(a!.h);
    expect(b!.x).toBeGreaterThan(a!.x + a!.w);
    expect(v.labelled).toBe(true);
    expect(v.bars[0]!.map((b) => b.label)).toEqual(["0.2 in", "1.4 in"]);
    expect(v.callouts).toEqual([]);
  });

  it("thins the x labels to what fits", () => {
    const hours = Array.from({ length: 24 }, (_, i) => `${i}`);
    const v = chartView(
      hours,
      [{ name: "Temp", values: hours.map(Number) }],
      "line",
      "°",
      box,
    );
    expect(v.labels.length).toBeLessThanOrEqual(10);
    expect(v.labels[0]!.label).toBe("0");
    const all = chartView(week, series, "line", "°", box);
    expect(all.labels.map((l) => l.label)).toEqual(week);
  });
});

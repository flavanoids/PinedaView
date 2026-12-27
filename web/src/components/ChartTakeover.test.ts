// SPDX-License-Identifier: Apache-2.0
import type { components } from "@pineda-web/protocol";
import { render } from "@testing-library/svelte";
import { beforeAll, describe, expect, it } from "vitest";

import ChartTakeover from "./ChartTakeover.svelte";

type Takeover = components["schemas"]["Takeover"];
type Chart = components["schemas"]["ChartTakeover"];

function chart(over: Partial<Chart> = {}): Takeover {
  return {
    card: {
      kind: "chart",
      title: "This week",
      takeaway: "Warmest Thursday at 74",
      unit: "°",
      x: ["Wed", "Thu", "Fri"],
      series: [
        { name: "High", values: [70, 74, null] },
        { name: "Low", values: [51, 55, 49] },
      ],
      style: "line",
      ...over,
    },
    shown_at: "2026-11-25T18:00:00Z",
    expires_at: new Date(Date.now() + 60_000).toISOString(),
  };
}

describe("ChartTakeover", () => {
  beforeAll(() => {
    // bind:clientWidth watches the plot's size; jsdom has no ResizeObserver.
    globalThis.ResizeObserver ??= class {
      observe(): void {}
      unobserve(): void {}
      disconnect(): void {}
    } as unknown as typeof ResizeObserver;
    window.matchMedia ??= ((query: string) => ({
      matches: query.includes("reduce"),
      media: query,
      addEventListener: () => {},
      removeEventListener: () => {},
    })) as unknown as typeof window.matchMedia;
  });

  it("leads with the takeaway and names each line where it ends", () => {
    const { container } = render(ChartTakeover, { takeover: chart() });
    expect(container.querySelector(".kicker")?.textContent).toBe("This week");
    expect(container.querySelector("h1")?.textContent).toBe(
      "Warmest Thursday at 74",
    );
    const ends = [...container.querySelectorAll("text.end")];
    expect(ends.map((e) => e.textContent)).toEqual(["High", "Low"]);
    expect(container.querySelector(".legend")).toBeNull();
    expect(container.querySelectorAll("path.line")).toHaveLength(2);
    expect(container.querySelectorAll("path.area")).toHaveLength(0);
    expect(container.querySelectorAll("circle.dot")).toHaveLength(5);
    const callouts = [...container.querySelectorAll(".callout")];
    expect(callouts.map((c) => c.textContent)).toEqual(["74°", "49°"]);
    expect(
      container.querySelector("svg[role=img]")?.getAttribute("aria-label"),
    ).toBe("This week: Warmest Thursday at 74");
  });

  it("puts each bar's value on it; one line gets a fill", () => {
    const { container } = render(ChartTakeover, {
      takeover: chart({
        style: "bar",
        unit: "%",
        takeaway: "",
        series: [{ name: "Rain", values: [10, 60, 30] }],
      }),
    });
    expect(container.querySelectorAll("rect.bar")).toHaveLength(3);
    const values = [...container.querySelectorAll("text.value")];
    expect(values.map((v) => v.textContent)).toEqual(["10%", "60%", "30%"]);
    expect(container.querySelector("h1")?.textContent).toBe("This week");
    expect(container.querySelector(".kicker")).toBeNull();
    expect(container.querySelectorAll("path.line")).toHaveLength(0);

    const one = render(ChartTakeover, {
      takeover: chart({ series: [{ name: "Temp", values: [60, 64, 62] }] }),
    });
    expect(one.container.querySelectorAll("path.area")).toHaveLength(1);
    expect(one.container.querySelectorAll("text.end")).toHaveLength(0);
  });
});

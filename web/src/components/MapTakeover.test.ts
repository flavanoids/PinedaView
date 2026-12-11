// SPDX-License-Identifier: Apache-2.0
import type { components } from "@pineda-web/protocol";
import { render } from "@testing-library/svelte";
import { beforeAll, describe, expect, it } from "vitest";

import MapTakeover from "./MapTakeover.svelte";

type Takeover = components["schemas"]["Takeover"];

function map(highlight: string | null = null, route = true): Takeover {
  return {
    card: {
      kind: "map",
      title: "Lowe's near you",
      pins: [
        {
          id: "A",
          lat: 39.8,
          lon: -105.4,
          label: "Lowe's",
          detail: "Main Street · North Loop",
          eta: "6 min",
        },
        {
          id: "B",
          lat: 39.9,
          lon: -105.6,
          label: "Lowe's",
          detail: "Oak Road · Riverside",
          eta: "",
        },
      ],
      route: route
        ? [
            [39.83, -105.47],
            [39.81, -105.43],
            [39.8, -105.4],
          ]
        : [],
      start: route ? [39.83, -105.47] : null,
      highlight,
    },
    shown_at: "2026-11-25T18:00:00Z",
    expires_at: new Date(Date.now() + 60_000).toISOString(),
  };
}

describe("MapTakeover", () => {
  beforeAll(() => {
    // bind:clientWidth watches the map's size; jsdom has no ResizeObserver.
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

  it("lists each letter with its drive time, else its street", () => {
    const { container } = render(MapTakeover, { props: { takeover: map() } });
    expect(container.querySelector("h1")?.textContent).toBe("Lowe's near you");
    const pins = [...container.querySelectorAll(".pin")];
    expect(pins.map((p) => p.textContent)).toEqual(["A", "B"]);
    const rows = [...container.querySelectorAll("li")];
    expect(rows.map((r) => r.querySelector(".lead")?.textContent)).toEqual([
      "6 min",
      "Oak Road",
    ]);
    // One chain: the name is in the title, not repeated on every row.
    expect(rows.map((r) => r.querySelector(".rest")?.textContent)).toEqual([
      "Main Street, North Loop",
      "Riverside",
    ]);
    expect(container.querySelector(".say")?.textContent).toContain(
      "how long to B",
    );
  });

  it("draws the tiles, the route and where it starts", () => {
    const { container } = render(MapTakeover, { props: { takeover: map() } });
    const base = container.querySelectorAll("img.base");
    expect(base.length).toBeGreaterThan(0);
    expect(container.querySelectorAll("img.labels").length).toBe(base.length);
    expect(base[0]?.getAttribute("src")).toContain("World_Dark_Gray_Base");
    expect(
      container.querySelector("polyline.route")?.getAttribute("points"),
    ).toMatch(/^[\d.-]+,[\d.-]+ [\d.-]+,[\d.-]+ [\d.-]+,[\d.-]+$/);
    expect(container.querySelector("circle.start")).not.toBeNull();

    const plain = render(MapTakeover, {
      props: { takeover: map(null, false) },
    });
    expect(plain.container.querySelector("polyline")).toBeNull();
    expect(plain.container.querySelector("circle.start")).toBeNull();
  });

  it("lights the pin that was asked about", () => {
    const { container } = render(MapTakeover, {
      props: { takeover: map("b") },
    });
    const lit = container.querySelectorAll(".pin.lit");
    expect(lit).toHaveLength(1);
    expect(lit[0]?.textContent).toBe("B");
    expect(container.querySelector("li.lit .lead")?.textContent).toBe(
      "Oak Road",
    );
  });
});

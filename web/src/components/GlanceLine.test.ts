// SPDX-License-Identifier: Apache-2.0
import { render } from "@testing-library/svelte";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import type { GlanceItem } from "../lib/glance";
import GlanceLine from "./GlanceLine.svelte";

const item = (key: string, text: string): GlanceItem => ({
  kind: "countdown",
  key,
  text,
  priority: 4,
});

describe("GlanceLine", () => {
  beforeEach(() => vi.useFakeTimers());
  afterEach(() => vi.useRealTimers());

  it("draws nothing with nothing to say", () => {
    const { container } = render(GlanceLine, { items: [] });
    expect(container.querySelector(".glance")).toBeNull();
  });

  it("takes turns every 10 s", async () => {
    const { container } = render(GlanceLine, {
      items: [item("a", "Trip tomorrow"), item("b", "Party in 3 days")],
    });
    expect(container.textContent).toContain("Trip tomorrow");
    await vi.advanceTimersByTimeAsync(10_000);
    expect(container.textContent).toContain("Party in 3 days");
    await vi.advanceTimersByTimeAsync(10_000);
    expect(container.textContent).toContain("Trip tomorrow");
  });

  it("steps aside mid-swipe", () => {
    const { container } = render(GlanceLine, {
      items: [item("a", "Trip tomorrow")],
      away: true,
    });
    expect(container.querySelector(".glance.away")).not.toBeNull();
  });
});

// SPDX-License-Identifier: Apache-2.0
import { render } from "@testing-library/svelte";
import { tick } from "svelte";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import {
  COOL_MS,
  HEAT_MS,
  LIGHT_STRINGS,
  PICTURE,
  SIDES,
  burning,
  dip,
  dipEnd,
  lightsUrl,
  nearTurn,
  twinklers,
  type LightString,
} from "../lib/holidayLights";
import HolidayLights from "./HolidayLights.svelte";

const strings = LIGHT_STRINGS.map((s) => s.value).filter(
  (v): v is LightString => v !== "off",
);

describe("holiday lights", () => {
  beforeEach(() => {
    vi.useFakeTimers();
    vi.stubGlobal(
      "ResizeObserver",
      class {
        observe = vi.fn();
        unobserve = vi.fn();
        disconnect = vi.fn();
      },
    );
    vi.spyOn(HTMLElement.prototype, "clientWidth", "get").mockReturnValue(2048);
    vi.spyOn(HTMLElement.prototype, "clientHeight", "get").mockReturnValue(
      1280,
    );
  });
  afterEach(() => {
    vi.useRealTimers();
    vi.unstubAllGlobals();
    vi.restoreAllMocks();
  });

  const dimmed = (el: Element): number =>
    [...el.querySelectorAll<HTMLElement>(".bulb")].filter(
      (b) => Number(b.style.opacity || 1) < 1,
    ).length;

  it("has every picture of every string", () => {
    for (const kind of strings)
      for (const part of [...SIDES, "bulbs", "mirror"] as const)
        expect(lightsUrl(kind, part)).toContain(`${kind}-${part}`);
  });

  it("knows bulbs to twinkle all round the picture", () => {
    for (const kind of strings) {
      const { size, bulbs } = twinklers(kind);
      const xs = bulbs.map((b) => b.x + size / 2);
      const ys = bulbs.map((b) => b.y + size / 2);
      expect(Math.min(...xs)).toBeLessThan(100);
      expect(Math.max(...xs)).toBeGreaterThan(PICTURE.width - 100);
      expect(Math.min(...ys)).toBeLessThan(150);
      expect(Math.max(...ys)).toBeGreaterThan(PICTURE.height - 150);
    }
  });

  it("lays the strips, then a picture for each bulb that twinkles", async () => {
    const { container } = render(HolidayLights, { kind: "c9" });
    await tick();
    expect(container.querySelectorAll("img")).toHaveLength(4);
    expect(container.querySelectorAll(".bulb")).toHaveLength(
      twinklers("c9").bulbs.length,
    );
  });

  it("dips a few bulbs at a time, but none as the minute turns", async () => {
    vi.setSystemTime(new Date("2026-12-24T10:00:10"));
    const { container } = render(HolidayLights, { kind: "c9" });
    await tick();
    let most = 0;
    for (let i = 0; i < 100; i++) {
      vi.advanceTimersByTime(100);
      most = Math.max(most, dimmed(container));
    }
    expect(most).toBeGreaterThan(0);
    expect(most).toBeLessThan(twinklers("c9").bulbs.length / 2);
    vi.setSystemTime(new Date("2026-12-24T10:00:59.950"));
    vi.advanceTimersByTime(1_000);
    expect(dimmed(container)).toBe(0);
  });

  it("stays lit when told to hold steady", async () => {
    vi.setSystemTime(new Date("2026-12-24T10:00:10"));
    const { container, rerender } = render(HolidayLights, { kind: "c9" });
    await tick();
    vi.advanceTimersByTime(5_000);
    await rerender({ steady: true });
    vi.advanceTimersByTime(5_000);
    expect(dimmed(container)).toBe(0);
  });

  it("cools slower than it heats, and always comes back", () => {
    const d = dip(1_000, () => 0.5);
    expect(COOL_MS).toBeGreaterThan(HEAT_MS);
    expect(burning(d, 1_000)).toBe(1);
    expect(burning(d, 1_000 + COOL_MS)).toBeCloseTo(d.floor);
    expect(burning(d, 1_000 + COOL_MS / 2)).toBeLessThan((1 + d.floor) / 2);
    expect(burning(d, dipEnd(d))).toBe(1);
  });

  it("knows when a dip would meet the minute turning", () => {
    expect(nearTurn(30_000, 1_000)).toBe(false);
    expect(nearTurn(59_500, 1_000)).toBe(true);
    expect(nearTurn(60_500, 1_000)).toBe(true);
  });
});

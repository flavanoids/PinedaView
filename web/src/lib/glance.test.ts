// SPDX-License-Identifier: Apache-2.0
import { describe, expect, it } from "vitest";
import {
  RADAR_REST_MS,
  glanceText,
  radarDue,
  sinceWords,
  type GlanceItem,
} from "./glance";

const now = new Date("2026-11-14T15:00:00-06:00");
const ago = (min: number): string =>
  new Date(now.getTime() - min * 60_000).toISOString();
const ahead = (min: number): string =>
  new Date(now.getTime() + min * 60_000).toISOString();

const door: GlanceItem = {
  kind: "door",
  key: "door:Garage door",
  text: "Garage door open {since}",
  priority: 1,
  since: ago(25),
};
const rain = (min: number): GlanceItem => ({
  kind: "rain",
  key: `rain:${min}`,
  text: "Rain around 3:15",
  priority: 3,
  at: ahead(min),
});

describe("glance", () => {
  it("says how long a door has been open", () => {
    expect(glanceText(door, now)).toBe("Garage door open 25 min");
    expect(sinceWords(ago(65), now)).toBe("1 hr 5 min");
    expect(sinceWords(ago(120), now)).toBe("2 hr");
    expect(sinceWords(ago(0), now)).toBe("1 min");
  });

  it("leaves text without {since} alone", () => {
    expect(glanceText(rain(10), now)).toBe("Rain around 3:15");
  });

  it("flashes the radar only just before rain, once a spell", () => {
    expect(radarDue([door, rain(15)], now, null)?.key).toBe("rain:15");
    expect(radarDue([rain(45)], now, null)).toBeNull();
    expect(radarDue([rain(-5)], now, null)).toBeNull();
    expect(radarDue([door], now, null)).toBeNull();
    expect(radarDue(null, now, null)).toBeNull();
    const shown = now.getTime() - 60_000;
    expect(radarDue([rain(15)], now, shown)).toBeNull();
    const longAgo = now.getTime() - RADAR_REST_MS - 1;
    expect(radarDue([rain(15)], now, longAgo)).not.toBeNull();
  });
});

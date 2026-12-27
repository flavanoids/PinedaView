// SPDX-License-Identifier: Apache-2.0
/**
 * The string lights round the Photo Clock (components/HolidayLights.svelte):
 * path traced ahead of time (scripts/holiday-lights/), so the screen only
 * lays pictures over the photo. Each string is one picture, cut into four
 * strips so nothing is drawn over the empty middle, and a sheet of the bulbs
 * that twinkle. In the strips those are down to an ember; each one's own
 * picture, laid over it, lights it with all its glow.
 */
import places from "../assets/lights/twinklers.json";
import type { PhotoClockLights } from "./clockface.svelte";

export type LightString = Exclude<PhotoClockLights, "off">;
export const SIDES = ["top", "right", "bottom", "left"] as const;
export type Side = (typeof SIDES)[number];

/** The pictures' size; the places in twinklers.json are in its pixels. */
export const PICTURE = { width: 2048, height: 1280 } as const;
/** How far the strips reach in, as a share of the picture's height (the
    glow has faded to nothing by then); scripts/holiday-lights/strips.py
    cuts to it. */
export const STRIP = 230 / PICTURE.height;

export const LIGHT_STRINGS: { value: PhotoClockLights; label: string }[] = [
  { value: "off", label: "Off" },
  { value: "c9", label: "Big bulbs" },
  { value: "fairy", label: "Fairy lights" },
  { value: "garland", label: "Garland" },
];

const files = import.meta.glob<string>("../assets/lights/*.webp", {
  eager: true,
  query: "?url&no-inline",
  import: "default",
});

export function lightsUrl(
  kind: LightString,
  part: Side | "bulbs" | "mirror",
): string {
  return files[`../assets/lights/${kind}-${part}.webp`] ?? "";
}

/** A bulb that twinkles: its square in the picture and in the sheet. */
export interface Twinkler {
  x: number;
  y: number;
  sheetX: number;
  sheetY: number;
}

export function twinklers(kind: LightString): {
  size: number;
  /** The sheet's width and height, in squares. */
  sheet: [number, number];
  bulbs: Twinkler[];
} {
  const { size, at } = places[kind];
  const across = Math.ceil(Math.sqrt(at.length));
  return {
    size,
    sheet: [across, Math.ceil(at.length / across)],
    bulbs: at.map(([x = 0, y = 0], i) => ({
      x: x - size / 2,
      y: y - size / 2,
      sheetX: i % across,
      sheetY: Math.floor(i / across),
    })),
  };
}

/** The whole string, small and soft, for the glass to mirror; null if it
    won't load. */
export function lightsMirror(
  kind: LightString,
): Promise<HTMLImageElement | null> {
  return new Promise((done) => {
    const img = new Image();
    img.onload = () => {
      done(img);
    };
    img.onerror = () => {
      done(null);
    };
    img.src = lightsUrl(kind, "mirror");
  });
}

/** How lively the string is. */
export interface Twinkle {
  /** From one bulb dipping to the next (ms), shortest and longest. */
  gap: readonly [number, number];
  /** How long it stays down. */
  hold: readonly [number, number];
  /** How low it goes, 0 an ember. */
  floor: readonly [number, number];
}
export const TWINKLE: Twinkle = {
  gap: [120, 650],
  hold: [80, 500],
  floor: [0, 0.3],
};

/** A filament cools slower than it heats. */
export const COOL_MS = 480;
export const HEAT_MS = 170;

export const between = (
  [low, high]: readonly [number, number],
  at: number,
): number => low + (high - low) * at;

/** How often the fading bulbs move on, all of them together. Each time costs
    a Pi the whole screen drawn again, however small the bulbs: left to fade
    smoothly, each on its own, they kept half its GPU busy. */
export const BEAT_MS = 1000 / 15;

/** One bulb going down and coming back. */
export interface Dip {
  start: number;
  floor: number;
  hold: number;
}
export function dip(start: number, random: () => number = Math.random): Dip {
  return {
    start,
    floor: between(TWINKLE.floor, random()),
    hold: between(TWINKLE.hold, random()),
  };
}
export const dipEnd = (d: Dip): number => d.start + COOL_MS + d.hold + HEAT_MS;

/** How brightly a dipping bulb burns: down fast then ever slower, as a
    filament cools, and back up. */
export function burning(d: Dip, now: number): number {
  const t = now - d.start;
  if (t <= 0 || now >= dipEnd(d)) return 1;
  if (t < COOL_MS) return d.floor + (1 - d.floor) * (1 - t / COOL_MS) ** 3;
  if (t < COOL_MS + d.hold) return d.floor;
  const up = (t - COOL_MS - d.hold) / HEAT_MS;
  return d.floor + (1 - d.floor) * up * up * (3 - 2 * up);
}

/** Whether a dip lasting `ms` from `now` would run into the minute turning,
    when the glass needs the GPU to itself. */
export function nearTurn(now: number, ms: number): boolean {
  const into = now % 60_000;
  return into < 1_600 || into + ms > 59_900;
}

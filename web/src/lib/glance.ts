// SPDX-License-Identifier: Apache-2.0
/**
 * The glance line's items (the server's `glance` store, core glance.py) and
 * the bits of it the screen works out itself: how long ago `since` was, and
 * when rain is close enough for the radar to take a look.
 */

export interface GlanceItem {
  kind: "door" | "leave" | "rain" | "countdown" | "nice" | "bedtime";
  key: string;
  /** `{since}` is filled in here, from `since`. */
  text: string;
  priority: number;
  since?: string | null;
  at?: string | null;
}

/** "25 min", "1 hr 5 min": how long it's been open. */
export function sinceWords(sinceIso: string, now: Date): string {
  const minutes = Math.max(
    1,
    Math.floor((now.getTime() - Date.parse(sinceIso)) / 60_000),
  );
  if (minutes < 60) return `${minutes} min`;
  const h = Math.floor(minutes / 60);
  const m = minutes % 60;
  return m ? `${h} hr ${m} min` : `${h} hr`;
}

export function glanceText(item: GlanceItem, now: Date): string {
  return item.since
    ? item.text.replace("{since}", sinceWords(item.since, now))
    : item.text.replace("{since}", "").trim();
}

/** The radar covers the photo when rain starts within this. */
export const RADAR_LEAD_MS = 20 * 60_000;
/** One flash per rain spell: another start this close is the same rain. */
export const RADAR_REST_MS = 3 * 3600_000;

/** The rain item worth a radar flash right now, if any, and not one this
    screen already showed (`shownAt`: when the last flash was). */
export function radarDue(
  items: GlanceItem[] | null | undefined,
  now: Date,
  shownAt: number | null,
): GlanceItem | null {
  const rain = items?.find((i) => i.kind === "rain" && i.at);
  if (!rain?.at) return null;
  const lead = Date.parse(rain.at) - now.getTime();
  if (lead < 0 || lead > RADAR_LEAD_MS) return null;
  if (shownAt !== null && now.getTime() - shownAt < RADAR_REST_MS) return null;
  return rain;
}

// SPDX-License-Identifier: Apache-2.0
/**
 * What a screen tells the server about how its animations run
 * (POST /api/now-showing/motion; docs/DEBUGGING.md), and how much.
 *
 * A kiosk can't be watched with a debugger without slowing it, so it
 * reports frame timing itself. Most of it is only worth sending while
 * someone is looking, so by default ("anomalies") a screen sends the first
 * few of each kind after it loads (enough to check a deploy) and after that
 * only what went wrong (a slow melt, clips dropping frames). The `?diag=`
 * launch flag changes it, and the screen remembers it like `?pi=`:
 * `?diag=all` reports everything, `?diag=off` nothing, `?diag=anomalies`
 * back to the default.
 */

import { readLocal } from "./storage";

export type DiagLevel = "off" | "anomalies" | "all";

export const DIAG_KEY = "pineda.diag";

export function isDiagLevel(v: unknown): v is DiagLevel {
  return v === "off" || v === "anomalies" || v === "all";
}

/** The screen's level: the remembered launch flag, else the default. */
export function diagLevel(): DiagLevel {
  const saved = readLocal(DIAG_KEY);
  return isDiagLevel(saved) ? saved : "anomalies";
}

/** The kinds of report, and how many of each a screen sends after it
    loads before only anomalies go. */
export const FIRST_REPORTS = {
  /** The Photo Clock's minute melt. */
  melt: 5,
  /** Frames with nothing drawn and with the still glass redrawn, after
      the first melts: what the screen can do at all. */
  baseline: 3,
  /** The music display's clips, per 30 s window. */
  clips: 4,
  /** A NES game's frame pace, per 30 s of play. */
  game: 4,
} as const;

export type ReportKind = keyof typeof FIRST_REPORTS;

const sent: Record<ReportKind, number> = {
  melt: 0,
  baseline: 0,
  clips: 0,
  game: 0,
};

/** Whether to send a report of `kind` now; `anomaly` when it shows
    something wrong. Counts it as sent when it says yes. */
export function shouldReport(
  kind: ReportKind,
  anomaly: boolean,
  level: DiagLevel = diagLevel(),
): boolean {
  if (level === "off") return false;
  const ok = level === "all" || anomaly || sent[kind] < FIRST_REPORTS[kind];
  if (ok) sent[kind]++;
  return ok;
}

/** A melt slower than this (fps) is an anomaly: under the 40 fps floor. */
export const SLOW_MELT_FPS = 40;

/** A game slower than this (fps) is an anomaly: the NES runs at 60. */
export const SLOW_GAME_FPS = 55;

/** For tests: start counting afresh. */
export function resetReports(): void {
  for (const k of Object.keys(sent) as ReportKind[]) sent[k] = 0;
}

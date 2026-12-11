// SPDX-License-Identifier: Apache-2.0
/**
 * The music display's clip order and its Pi guard (components/MusicVideos).
 * The server (core music_videos.py) hands over the playing artist's clips
 * in the `musicVideos` store; this decides which plays next.
 */

export interface MusicVideosData {
  artist: string;
  slug: string;
  state: "ready" | "fetching" | "none";
  clips: string[];
  /** The video each clip was cut from, in step with `clips` ("" unknown). */
  videos?: string[];
  /** Clips from the playing track's own video. */
  song?: string[];
  /** Whether the playing track's own video is available. */
  focus?: boolean;
}

/** How often a clip from the playing song's own video comes up, when it has one. */
export const SONG_SHARE = 0.5;

/**
 * Which clip plays next. A shuffle bag: every clip once before any comes
 * round again, never the same clip twice running, and never two from the
 * same video back to back while another video has clips left. When the
 * playing song has its own video, about half the picks come from it.
 */
export class ClipPicker {
  private played = new Set<string>();
  private bad = new Set<string>();

  constructor(private random: () => number = Math.random) {}

  /** A clip that wouldn't load: left out until the artist changes. */
  drop(clip: string): void {
    this.bad.add(clip);
  }

  /** A new artist: a fresh bag. */
  reset(): void {
    this.played.clear();
    this.bad.clear();
  }

  next(data: MusicVideosData | null, last: string | null): string | null {
    const clips = (data?.clips ?? []).filter((c) => !this.bad.has(c));
    if (!clips.length) return null;
    if (clips.length === 1) return clips[0] ?? null;
    const videoOf = new Map<string, string>();
    (data?.clips ?? []).forEach((c, i) => {
      const v = data?.videos?.[i];
      if (v) videoOf.set(c, v);
    });
    const lastVideo = last ? videoOf.get(last) : undefined;
    const other = (pool: string[]): string[] => {
      const fresh = pool.filter((c) => c !== last);
      const apart = fresh.filter(
        (c) => !lastVideo || videoOf.get(c) !== lastVideo,
      );
      return apart.length ? apart : fresh;
    };

    const song = other((data?.song ?? []).filter((c) => clips.includes(c)));
    let pool: string[];
    if (song.length && this.random() < SONG_SHARE) {
      pool = song;
    } else {
      let left = clips.filter((c) => !this.played.has(c));
      if (!left.length || (left.length === 1 && left[0] === last)) {
        this.played.clear();
        left = clips;
      }
      pool = other(left);
    }
    const pick = pool[Math.floor(this.random() * pool.length)] ?? pool[0];
    if (!pick) return null;
    this.played.add(pick);
    return pick;
  }
}

export type MusicDisplay = "album_art" | "video" | "off";

/** A clip other than `last` (never the same one twice running), at random. */
export function nextClip(
  clips: string[],
  last: string | null,
  random: () => number = Math.random,
): string | null {
  if (!clips.length) return null;
  const pool = clips.length > 1 ? clips.filter((c) => c !== last) : clips;
  return pool[Math.floor(random() * pool.length)] ?? pool[0] ?? null;
}

/** Dropped frames over this share of a 30 s window: the Pi can't keep up
    with two videos crossfading, so the display switches to hard cuts. */
export const DROP_LIMIT = 0.15;

export function struggling(
  before: { total: number; dropped: number },
  now: { total: number; dropped: number },
): boolean {
  const total = now.total - before.total;
  if (total < 120) return false; // too little played to judge
  return (now.dropped - before.dropped) / total > DROP_LIMIT;
}

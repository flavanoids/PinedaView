// SPDX-License-Identifier: Apache-2.0
// Plays the Photo Clock's drawn minutes (core clock_video.py) in step with
// the wall clock: two-second pieces, fetched a few seconds ahead and dropped
// once played, so a kiosk's small video buffer never fills. It only says
// when there's a picture worth showing; whoever owns it keeps the live clock
// under it for every other moment. See docs/CLOCK_VIDEO.md.
import type { ClockVideoMinute, ClockVideoStatus } from "@pineda-web/protocol";

export const CODEC = 'video/mp4; codecs="avc1.64002A"';
/** Seconds fetched ahead, and kept behind. */
const AHEAD_S = 7;
const BEHIND_S = 3;
/** Enough in hand to start on. */
const START_S = 2.5;
/** Out by more than this, it isn't the time: hide, and jump. */
const LOST_S = 0.35;
/** Out by less, leave it; in between, run a shade fast or slow. */
const TRUE_S = 0.03;
const TICK_MS = 250;
const ASK_MS = 20_000;
/** Sooner while there's nothing to play yet. */
const HURRY_MS = 5_000;
/** After trouble, the live clock has the screen for a while. */
const REST_MS = 15_000;
/** Ticks a picture may be late: the decoder's first takes a Pi seconds. */
const PATIENCE = 8;
const FIRST_PATIENCE = 28;

export interface Piece {
  minute: number;
  index: number;
  from: number;
  to: number;
  /** When it starts and ends, Unix seconds. */
  starts: number;
  ends: number;
}

/** The piece on at `at` (Unix seconds), if its minute has been drawn. */
export function pieceAt(
  minutes: readonly ClockVideoMinute[],
  pieceS: number,
  at: number,
): Piece | null {
  const minute = Math.floor(at / 60);
  const m = minutes.find((x) => x.minute === minute);
  if (!m) return null;
  const index = Math.floor((at - minute * 60) / pieceS);
  const from = m.pieces[index];
  const to = m.pieces[index + 1];
  if (from === undefined || to === undefined) return null;
  const starts = minute * 60 + index * pieceS;
  return { minute, index, from, to, starts, ends: starts + pieceS };
}

/** How fast to run to come back in step, `behind` seconds late. */
export function paceFor(behind: number): number {
  if (Math.abs(behind) < TRUE_S) return 1;
  return 1 + Math.max(-0.05, Math.min(0.05, behind * 0.25));
}

/** The photo on at `at`. */
export function photoAt(
  minutes: readonly ClockVideoMinute[],
  at: number,
): string | null {
  const m = minutes.find((x) => x.minute === Math.floor(at / 60));
  return m?.turns.filter((t) => t.at <= at).at(-1)?.name ?? null;
}

export interface ClockVideoHost {
  ask: () => Promise<ClockVideoStatus>;
  /** Bytes [from, to) of a drawn minute. */
  fetch: (
    job: string,
    minute: number,
    from: number,
    to: number,
  ) => Promise<ArrayBuffer>;
  /** There's a picture in step with the clock, or there no longer is. */
  onShow: (on: boolean) => void;
  onPhoto: (name: string) => void;
  /** Something went wrong: a line for the log. */
  onTrouble: (what: string) => void;
  now?: () => number;
}

export class ClockVideoPlayer {
  private status: ClockVideoStatus | null = null;
  private source: MediaSource | null = null;
  private buffer: SourceBuffer | null = null;
  private url = "";
  /** Unix time at the video's zero. */
  private base = 0;
  /** Unix time fetched up to. */
  private upTo = 0;
  private headed = -1;
  private busy = false;
  private shown = false;
  private photo = "";
  private restUntil = 0;
  private lastTime = -1;
  private stuck = 0;
  /** This video has been on screen. */
  private begun = false;
  private epoch = 0;
  private running = false;
  private ticker: ReturnType<typeof setInterval> | undefined;
  private asker: ReturnType<typeof setTimeout> | undefined;

  constructor(
    private readonly el: HTMLVideoElement,
    private readonly host: ClockVideoHost,
  ) {}

  static get supported(): boolean {
    return "MediaSource" in globalThis && MediaSource.isTypeSupported(CODEC);
  }

  private get now(): number {
    return (this.host.now?.() ?? Date.now()) / 1000;
  }

  start(): void {
    this.running = true;
    void this.askAgain();
    this.ticker = setInterval(() => {
      this.tick();
    }, TICK_MS);
  }

  stop(): void {
    this.running = false;
    clearInterval(this.ticker);
    clearTimeout(this.asker);
    this.close();
  }

  /** Give the screen to the live clock for `ms`. */
  rest(ms: number): void {
    this.restUntil = this.now + ms / 1000;
    this.close();
  }

  private async askAgain(): Promise<void> {
    await this.ask();
    if (!this.running) return;
    const wait = this.status?.enabled && !this.source ? HURRY_MS : ASK_MS;
    this.asker = setTimeout(() => void this.askAgain(), wait);
  }

  private async ask(): Promise<void> {
    try {
      const said = await this.host.ask();
      if (this.status && said.job !== this.status.job) this.close();
      this.status = said;
    } catch {
      // What's listed is still good; the next ask may get through.
    }
  }

  private show(on: boolean): void {
    if (this.shown === on) return;
    this.shown = on;
    this.host.onShow(on);
  }

  private close(): void {
    this.epoch++;
    this.show(false);
    this.buffer = null;
    this.source = null;
    this.busy = false;
    this.headed = -1;
    this.stuck = 0;
    this.begun = false;
    this.photo = "";
    if (!this.url) return;
    this.el.pause();
    this.el.removeAttribute("src");
    this.el.load();
    URL.revokeObjectURL(this.url);
    this.url = "";
  }

  private trouble(what: string): void {
    this.host.onTrouble(what);
    this.rest(REST_MS);
  }

  private open(): void {
    const source = new MediaSource();
    this.source = source;
    this.base = Math.floor(this.now / 60) * 60;
    this.upTo = 0;
    this.url = URL.createObjectURL(source);
    this.el.src = this.url;
    source.addEventListener(
      "sourceopen",
      () => {
        if (this.source !== source) return;
        try {
          this.buffer = source.addSourceBuffer(CODEC);
        } catch (e) {
          this.trouble(`no buffer: ${String(e)}`);
        }
      },
      { once: true },
    );
  }

  private tick(): void {
    const now = this.now;
    const s = this.status;
    if (!s?.enabled || now < this.restUntil) return;
    if (!this.source) {
      // Only once there's this moment and the next few seconds to play.
      if (
        pieceAt(s.minutes, s.piece_s, now) &&
        pieceAt(s.minutes, s.piece_s, now + AHEAD_S)
      )
        this.open();
      return;
    }
    if (!this.buffer) return;
    if (this.el.error) {
      this.trouble(`decode: ${this.el.error.message}`);
      return;
    }
    void this.feed(s, now);
    this.keepTime(now);
  }

  private async feed(s: ClockVideoStatus, now: number): Promise<void> {
    if (this.busy || this.upTo > now + AHEAD_S) return;
    const piece = pieceAt(
      s.minutes,
      s.piece_s,
      Math.max(this.upTo, now) + 0.001,
    );
    if (!piece) return; // not drawn: keepTime() hides it when it runs dry
    this.busy = true;
    const mine = this.epoch;
    try {
      if (this.headed !== piece.minute) {
        const first = pieceAt(s.minutes, s.piece_s, piece.minute * 60);
        const head = await this.host.fetch(
          s.job,
          piece.minute,
          0,
          first?.from ?? 0,
        );
        if (mine !== this.epoch) return;
        if (this.buffer)
          this.buffer.timestampOffset = piece.minute * 60 - this.base;
        await this.append(head);
        this.headed = piece.minute;
      }
      const bytes = await this.host.fetch(
        s.job,
        piece.minute,
        piece.from,
        piece.to,
      );
      if (mine !== this.epoch) return;
      await this.append(bytes);
      if (mine !== this.epoch) return;
      this.upTo = piece.ends;
      await this.drop(this.el.currentTime - BEHIND_S);
    } catch (e) {
      if (mine === this.epoch) this.trouble(`feed: ${String(e)}`);
    } finally {
      if (mine === this.epoch) this.busy = false;
    }
  }

  private settled(b: SourceBuffer): Promise<void> {
    return new Promise((ok, no) => {
      const done = (e: Event): void => {
        b.removeEventListener("updateend", done);
        b.removeEventListener("error", done);
        if (e.type === "error") no(new Error("append"));
        else ok();
      };
      b.addEventListener("updateend", done);
      b.addEventListener("error", done);
    });
  }

  private async append(bytes: ArrayBuffer): Promise<void> {
    const b = this.buffer;
    if (!b) return;
    const settled = this.settled(b);
    b.appendBuffer(bytes);
    await settled;
  }

  private async drop(before: number): Promise<void> {
    const b = this.buffer;
    if (!b?.buffered.length || b.buffered.start(0) >= before) return;
    const settled = this.settled(b);
    b.remove(0, before);
    await settled;
  }

  private keepTime(now: number): void {
    const { el } = this;
    const want = now - this.base;
    const left = this.upTo - now;
    if (el.paused) {
      if (left < START_S) return;
      el.currentTime = want;
      el.play().catch((e: unknown) => {
        if (this.source) this.trouble(`play: ${String(e)}`);
      });
      return;
    }
    if (left < 0.1) {
      this.trouble("ran dry");
      return;
    }
    const patience = this.begun ? PATIENCE : FIRST_PATIENCE;
    if (el.seeking || el.readyState < 3) {
      if (++this.stuck > patience) this.trouble("stalled");
      return;
    }
    const behind = want - el.currentTime;
    if (Math.abs(behind) > LOST_S) {
      this.show(false);
      if (++this.stuck > patience)
        this.trouble(`out by ${behind.toFixed(2)} s`);
      else el.currentTime = want + 0.05;
      return;
    }
    // Said to be playing, but not moving.
    if (el.currentTime === this.lastTime) {
      if (++this.stuck > 4) this.trouble("stuck");
      return;
    }
    this.lastTime = el.currentTime;
    this.stuck = 0;
    const pace = paceFor(behind);
    if (el.playbackRate !== pace) el.playbackRate = pace;
    if (Math.abs(behind) < 0.12) {
      this.begun = true;
      this.show(true);
    }
    const name = photoAt(this.status?.minutes ?? [], now);
    if (name && name !== this.photo) {
      this.photo = name;
      this.host.onPhoto(name);
    }
  }
}

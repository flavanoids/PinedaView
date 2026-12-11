// SPDX-License-Identifier: Apache-2.0
/**
 * The Settings sheet's shared state: the display and the household config it
 * edits, and one place to save through. Plain changes show at once and say
 * nothing — the control moving is the confirmation — and go back if the save
 * fails; actions (restore, delete) pass the words to confirm them with.
 */
import { getContext, setContext } from "svelte";
import {
  createClient,
  type ConfigUpdate,
  type ConfigView,
  type Display,
  type DisplayUpdate,
} from "@pineda-web/protocol";

const CONTEXT = Symbol("settings");
/** How long an "Undo" stays offered — and so how long a delete waits. */
export const UNDO_MS = 5000;

export interface NoticeAction {
  label: string;
  run: () => void;
}

export class SettingsState {
  readonly client = createClient(import.meta.env.VITE_API_URL ?? "");

  display = $state<Display | null>(null);
  config = $state<ConfigView | null>(null);
  notice = $state<{
    text: string;
    error: boolean;
    /** A button on the toast — "Undo" after a delete. */
    action?: NoticeAction;
  } | null>(null);

  #noticeTimer: ReturnType<typeof setTimeout> | undefined;

  async load(): Promise<void> {
    [this.display, this.config] = await Promise.all([
      this.client.display(),
      this.client.getConfig(),
    ]);
  }

  flash(text: string, error = false, action?: NoticeAction): void {
    clearTimeout(this.#noticeTimer);
    this.notice = { text, error, action };
    this.#noticeTimer = setTimeout(
      () => (this.notice = null),
      error || action ? UNDO_MS : 1600,
    );
  }

  /** Press the toast's button, and put the toast away. */
  act(): void {
    const action = this.notice?.action;
    clearTimeout(this.#noticeTimer);
    this.notice = null;
    action?.run();
  }

  /** Run a save, then say how it went. Returns the result, or undefined. */
  async save<T>(work: () => Promise<T>, done = ""): Promise<T | undefined> {
    try {
      const result = await work();
      if (done) this.flash(done);
      return result;
    } catch {
      this.flash(
        "Couldn't save that. Check the connection and try again.",
        true,
      );
      return undefined;
    }
  }

  /** As `save`, for work with no result: did it succeed? */
  async attempt(work: () => Promise<unknown>, done = ""): Promise<boolean> {
    try {
      await work();
      if (done) this.flash(done);
      return true;
    } catch {
      this.flash(
        "Couldn't save that. Check the connection and try again.",
        true,
      );
      return false;
    }
  }

  async saveDisplay(patch: DisplayUpdate): Promise<void> {
    const before = this.display;
    if (before) this.display = merged(before, patch);
    const updated = await this.save(() => this.client.updateDisplay(patch));
    this.display = updated ?? before;
  }

  async saveConfig(patch: ConfigUpdate): Promise<void> {
    const before = this.config;
    if (before) this.config = merged(before, patch);
    const updated = await this.save(() => this.client.updateConfig(patch));
    this.config = updated ?? before;
  }
}

/** `item` as it will be once `patch` saves — so the control moves at once. */
function merged<T extends object>(item: T, patch: object): T {
  const set = Object.entries(patch).filter(([, v]) => v != null);
  return { ...item, ...Object.fromEntries(set) };
}

export function provideSettings(state: SettingsState): SettingsState {
  return setContext(CONTEXT, state);
}

export function useSettings(): SettingsState {
  return getContext<SettingsState>(CONTEXT);
}

// SPDX-License-Identifier: Apache-2.0
import {
  createClient,
  type Client,
  type PairCodeEvent,
  type VoiceLevelEvent,
  type UpdateStatus,
  type ViewModel,
} from "@pineda-web/protocol";

import { readLocal, writeLocal } from "./storage";

const CACHE_KEY = "pineda.lastView";
const UPDATE_CACHE_KEY = "pineda.updateStatus";
/** The update this screen already showed "success" for (and reloaded on). */
const UPDATE_SEEN_KEY = "pineda.updateSeen";

/** Which install a status is about: the commit and when it was written. */
export function installOf(s: UpdateStatus): string {
  return `${s.target_commit ?? ""}@${s.updated_at ?? ""}`;
}

/** The status as this screen should show it. The server says "success"
    until its next check (up to 5 minutes), and the screen reloads when it
    dismisses that: shown again after the reload, it reloaded every few
    seconds until then. A success it already showed is idle. */
export function asSeen(s: UpdateStatus, seen: string | null): UpdateStatus {
  return s.state === "success" && seen === installOf(s)
    ? { ...s, state: "idle" }
    : s;
}

export type ConnectionStatus =
  "connecting" | "live" | "reconnecting" | "offline";

function readJson<T>(key: string): T | null {
  try {
    const raw = readLocal(key);
    return raw ? (JSON.parse(raw) as T) : null;
  } catch {
    return null;
  }
}

/**
 * Holds the current view model, fed by the SSE stream. `EventSource` handles
 * its own reconnect backoff; we surface that as `status` and keep the last good
 * model in `localStorage` so a reload or a blip never shows a blank screen.
 */
export class Connection {
  view = $state<ViewModel | null>(readJson(CACHE_KEY));
  status = $state<ConnectionStatus>("connecting");
  updateStatus = $state<UpdateStatus | null>(
    this.#seen(readJson(UPDATE_CACHE_KEY)),
  );

  /** The pairing code on the screen right now, or the browser that just
      used it (see components/PairCode.svelte). */
  pairCode = $state<PairCodeEvent | null>(null);

  /** The kitchen mic during a voice-training recording
      (components/VoiceTrainingTakeover.svelte). */
  voiceLevel = $state<VoiceLevelEvent | null>(null);

  #unsubscribe: (() => void) | null = null;

  #seen(s: UpdateStatus | null): UpdateStatus | null {
    return s && asSeen(s, readLocal(UPDATE_SEEN_KEY));
  }
  #client: Client;

  constructor(baseUrl: string) {
    this.#client = createClient(baseUrl);
  }

  start(): void {
    void this.checkUpdate();
    this.#unsubscribe = this.#client.stream({
      onView: (view) => {
        this.status = "live";
        this.view = view;
        writeLocal(CACHE_KEY, JSON.stringify(view));
        const busy = this.updateStatus?.state;
        if (busy === "updating" || busy === "checking") void this.checkUpdate();
      },
      onUpdateStatus: (status) => {
        this.updateStatus = this.#seen(status);
        writeLocal(UPDATE_CACHE_KEY, JSON.stringify(status));
      },
      onPairCode: (event) => {
        this.pairCode = event.code || event.paired ? event : null;
      },
      onVoiceLevel: (event) => {
        this.voiceLevel = event;
      },
      onError: () => {
        this.status = this.view ? "reconnecting" : "connecting";
      },
    });
  }

  async checkUpdate(): Promise<void> {
    try {
      const s = await this.#client.getUpdateStatus();
      this.updateStatus = this.#seen(s);
      writeLocal(UPDATE_CACHE_KEY, JSON.stringify(s));
    } catch {
      /* ignore */
    }
  }

  dismissUpdate(): void {
    if (this.updateStatus) {
      if (this.updateStatus.state === "success")
        writeLocal(UPDATE_SEEN_KEY, installOf(this.updateStatus));
      this.updateStatus = { ...this.updateStatus, state: "idle" };
      writeLocal(UPDATE_CACHE_KEY, JSON.stringify(this.updateStatus));
    }
  }

  stop(): void {
    this.#unsubscribe?.();
    this.#unsubscribe = null;
  }
}

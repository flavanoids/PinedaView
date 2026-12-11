// SPDX-License-Identifier: Apache-2.0
/**
 * `/?preview`: the phone menu's live miniature of the display.
 *
 * The page draws the display's live view, read-only: it never reports what it
 * shows, and copies the display's own clock face, Pi mode and text scale
 * (which live in the kiosk's browser, so it reports them — see App's
 * reportLook). The photo follows whatever the display says it's showing
 * rather than running a slideshow of its own.
 */
import type { Client } from "@pineda-web/protocol";

import { clockFace, isClockFace } from "./clockface.svelte";
import { forceScale } from "./display.svelte";
import { platform } from "./platform.svelte";

export const isPreview: boolean = (() => {
  if (typeof location === "undefined") return false;
  // Older menus sent a screen id as the value; any value is the preview.
  const on = new URLSearchParams(location.search).has("preview");
  if (on && typeof document !== "undefined") {
    document.documentElement.dataset.preview = "true";
  }
  return on;
})();

/** The photo the real screen has up, by name. */
export const mirror = $state<{ photo: string | null }>({ photo: null });

const POLL_MS = 10_000;

/** Keep copying the display's look and photo. Returns a stop function. */
export function startMirror(client: Client): () => void {
  async function poll(): Promise<void> {
    try {
      const shown = await client.nowShowing();
      const look = shown.look;
      if (look) {
        if (isClockFace(look.clock_face)) clockFace.face = look.clock_face;
        platform.isPi = look.pi;
        forceScale(look.scale);
      }
      mirror.photo = shown.photo?.name ?? null;
    } catch {
      /* next poll */
    }
  }
  void poll();
  const id = setInterval(() => {
    if (!document.hidden) void poll();
  }, POLL_MS);
  return () => clearInterval(id);
}

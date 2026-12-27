// SPDX-License-Identifier: Apache-2.0
import type { Client } from "@pineda-web/protocol";

/** Tell the server the display's current size, now and whenever it's turned
 *  or resized, so the phone menu draws it the right shape. The server keeps
 *  only the kiosk's (a mirror's size isn't the display's). */
export function reportViewport(client: Client): () => void {
  let timer: ReturnType<typeof setTimeout> | undefined;
  const send = (): void => {
    void client
      .reportViewport(window.innerWidth, window.innerHeight)
      .catch(() => {});
  };
  const later = (): void => {
    clearTimeout(timer);
    timer = setTimeout(send, 1000);
  };
  send();
  window.addEventListener("resize", later);
  return () => {
    clearTimeout(timer);
    window.removeEventListener("resize", later);
  };
}

/** On the kiosk, turning between wide and tall reloads the page behind a
 *  quick fade, so what's measured once at load (the Photo Clock's crop, the
 *  time's spot, its glass) starts over in the new shape. */
export function reloadOnTurn(): () => void {
  let tall = window.innerHeight > window.innerWidth;
  const check = (): void => {
    const now = window.innerHeight > window.innerWidth;
    if (now === tall) return;
    tall = now;
    const reload = (): void => location.reload();
    document.documentElement
      .animate({ opacity: [1, 0] }, { duration: 250, fill: "forwards" })
      .finished.then(reload, reload);
  };
  window.addEventListener("resize", check);
  return () => window.removeEventListener("resize", check);
}

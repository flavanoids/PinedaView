// SPDX-License-Identifier: Apache-2.0
import { mount } from "svelte";

import App from "./App.svelte";
import { initPlatform } from "./lib/platform.svelte";
import "./styles/base.css";

initPlatform();

// A deploy replaces the hashed chunks, so a page loaded before it 404s on
// its next lazy import (a blank music-video screen, say). Reload to pick up
// the new build, at most once a minute so a broken deploy can't loop.
window.addEventListener("vite:preloadError", (event) => {
  let last = 0;
  try {
    last = Number(sessionStorage.getItem("pineda-chunk-reload") ?? 0);
    sessionStorage.setItem("pineda-chunk-reload", String(Date.now()));
  } catch {
    // no storage: still reload once; the guard is best effort
  }
  if (Date.now() - last < 60_000) return;
  event.preventDefault();
  location.reload();
});

const target = document.getElementById("app");
if (!target) {
  throw new Error("mount target #app is missing from index.html");
}

// /layout is the phone-side layout builder (linked from the QR menu). It must
// not run the dashboard, which would pair the phone as a screen. It loads
// on its own, so a screen never parses the builder.
if (location.pathname === "/layout") {
  void import("./builder/LayoutBuilder.svelte").then(({ default: Builder }) =>
    mount(Builder, { target }),
  );
} else {
  mount(App, { target });
}

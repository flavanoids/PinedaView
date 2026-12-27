// SPDX-License-Identifier: Apache-2.0
// The page clock-render/ draws the Photo Clock's video in:
//   pnpm --filter @pineda-web/client run build:clock-video
import { svelte } from "@sveltejs/vite-plugin-svelte";
import { fileURLToPath } from "node:url";
import { defineConfig } from "vite";

const at = (p: string) => fileURLToPath(new URL(p, import.meta.url));

export default defineConfig({
  root: at("."),
  plugins: [svelte({ configFile: false })],
  build: {
    target: "es2022",
    outDir: at("../../clock-render/dist"),
    emptyOutDir: true,
  },
  worker: { format: "es" },
});

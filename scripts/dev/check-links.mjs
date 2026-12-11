// SPDX-License-Identifier: Apache-2.0
// Fails if a tracked Markdown file links to a repo file that doesn't exist.
// Checks relative links only (`[text](path)` and `[text](path#anchor)`);
// URLs, mailto: and same-page `#anchor` links are skipped. CHANGELOG.md is
// history and keeps the paths that were true at the time, so it's skipped too.
import { execSync } from "node:child_process";
import { existsSync, readFileSync } from "node:fs";
import { dirname, join, normalize } from "node:path";

const SKIP = new Set(["CHANGELOG.md"]);
const LINK = /\[[^\]]*\]\(([^)\s]+)(?:\s+"[^"]*")?\)/g;

const files = execSync("git ls-files '*.md'", { encoding: "utf8" })
  .split("\n")
  .filter(Boolean)
  .filter((f) => !SKIP.has(f) && existsSync(f));

const broken = [];
for (const file of files) {
  // Drop fenced code blocks: their brackets aren't links.
  const text = readFileSync(file, "utf8").replace(/```[\s\S]*?```/g, "");
  for (const [, raw] of text.matchAll(LINK)) {
    if (/^([a-z]+:|#|<)/i.test(raw)) continue;
    const target = decodeURIComponent(raw.split("#")[0]);
    if (!target) continue;
    const resolved = normalize(join(dirname(file), target));
    if (!existsSync(resolved)) broken.push(`${file}: ${raw}`);
  }
}

if (broken.length) {
  console.error(`Broken relative links in ${broken.length} place(s):`);
  for (const b of broken) console.error(`  ${b}`);
  process.exit(1);
}
console.log(`Relative links resolve in all ${files.length} Markdown files.`);

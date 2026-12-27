// SPDX-License-Identifier: Apache-2.0
// Every route in the API's contract (packages/protocol/openapi.json) has a
// row in docs/API.md, so the human docs can't fall behind the code. Run by
// `pnpm check` (check:api-docs); regenerate the contract first when routes
// change (scripts/dev/export-openapi.py).
//
// A row names a route as `METHOD /path`, or several methods on one path as
// `PUT`/`DELETE /path`. Path parameters match whatever they're called
// ({deviceId} in the docs, {device_id} in the code).
import { readFileSync } from "node:fs";

const root = new URL("../..", import.meta.url);
const spec = JSON.parse(
  readFileSync(new URL("packages/protocol/openapi.json", root), "utf8"),
);
const doc = readFileSync(new URL("docs/API.md", root), "utf8");

const norm = (p) => p.replace(/\{[^}]+\}/g, "{}");
const documented = new Set();
const row = /((?:`[A-Z]+`\s*\/\s*)*)`([A-Z]+) (\/[^`\s?]*)/g;
for (const m of doc.matchAll(row)) {
  const methods = [m[2], ...[...m[1].matchAll(/`([A-Z]+)`/g)].map((x) => x[1])];
  for (const method of methods) documented.add(`${method} ${norm(m[3])}`);
}

const missing = [];
for (const [path, ops] of Object.entries(spec.paths)) {
  for (const method of Object.keys(ops)) {
    const m = method.toUpperCase();
    if (!["GET", "POST", "PUT", "PATCH", "DELETE"].includes(m)) continue;
    if (!documented.has(`${m} ${norm(path)}`)) missing.push(`${m} ${path}`);
  }
}

if (missing.length) {
  console.error(
    `docs/API.md has no row for ${missing.length} route(s):\n  ` +
      missing.sort().join("\n  "),
  );
  process.exit(1);
}
console.log("docs/API.md covers every route in the contract.");

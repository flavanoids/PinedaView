// SPDX-License-Identifier: Apache-2.0
/** What has to be there: a missing one stops the minute being drawn, and
    the display keeps its live clock. */
export function must<T>(v: T | null | undefined): T {
  if (v === null || v === undefined) throw new Error("missing");
  return v;
}

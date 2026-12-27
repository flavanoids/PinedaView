// SPDX-License-Identifier: Apache-2.0
import { beforeEach, describe, expect, it } from "vitest";

import { FIRST_REPORTS, resetReports, shouldReport } from "./diagnostics";

describe("what a screen reports", () => {
  beforeEach(() => resetReports());

  it("sends the first few after a load, then only anomalies", () => {
    const n = FIRST_REPORTS.melt;
    const sent = Array.from({ length: n + 3 }, () =>
      shouldReport("melt", false, "anomalies"),
    );
    expect(sent.filter(Boolean)).toHaveLength(n);
    expect(shouldReport("melt", true, "anomalies")).toBe(true);
  });

  it("counts each kind on its own", () => {
    for (let i = 0; i < FIRST_REPORTS.melt; i++)
      shouldReport("melt", false, "anomalies");
    expect(shouldReport("clips", false, "anomalies")).toBe(true);
  });

  it("sends everything with ?diag=all and nothing with ?diag=off", () => {
    for (let i = 0; i < 20; i++)
      expect(shouldReport("melt", false, "all")).toBe(true);
    expect(shouldReport("melt", true, "off")).toBe(false);
  });
});

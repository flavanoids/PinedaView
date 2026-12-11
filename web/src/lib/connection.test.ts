// SPDX-License-Identifier: Apache-2.0
import type { UpdateStatus } from "@pineda-web/protocol";
import { describe, expect, it } from "vitest";

import { asSeen, installOf } from "./connection.svelte";

const success: UpdateStatus = {
  state: "success",
  current_version: "1.0.1",
  current_commit: "67134d8",
  target_commit: "4adcb62",
  updated_at: "2026-11-22T21:03:16Z",
};

describe("an update's success, once shown", () => {
  it("is shown the first time", () => {
    expect(asSeen(success, null).state).toBe("success");
  });

  it("isn't shown again after the reload it caused", () => {
    // The server keeps saying "success" until its next check.
    expect(asSeen(success, installOf(success)).state).toBe("idle");
  });

  it("a later install's success is shown", () => {
    const next = {
      ...success,
      target_commit: "9f00baa",
      updated_at: "2026-11-23T03:30:40Z",
    };
    expect(asSeen(next, installOf(success)).state).toBe("success");
  });

  it("other states pass through", () => {
    const failed = { ...success, state: "failed" as const };
    expect(asSeen(failed, installOf(success)).state).toBe("failed");
  });
});

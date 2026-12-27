// SPDX-License-Identifier: Apache-2.0
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { createClient } from "@pineda-web/protocol";

class FakeSource {
  static CLOSED = 2;
  static made: FakeSource[] = [];
  readyState = 0;
  onerror: ((e: Event) => void) | null = null;
  closed = false;
  listeners: Record<string, (e: MessageEvent<string>) => void> = {};
  constructor(public url: string) {
    FakeSource.made.push(this);
  }
  addEventListener(type: string, fn: (e: MessageEvent<string>) => void) {
    this.listeners[type] = fn;
  }
  close() {
    this.closed = true;
    this.readyState = FakeSource.CLOSED;
  }
  fail(closed: boolean) {
    if (closed) this.readyState = FakeSource.CLOSED;
    this.onerror?.(new Event("error"));
  }
}

describe("stream reconnects a closed EventSource", () => {
  beforeEach(() => {
    FakeSource.made = [];
    vi.useFakeTimers();
    vi.stubGlobal("EventSource", FakeSource);
  });
  afterEach(() => {
    vi.useRealTimers();
    vi.unstubAllGlobals();
  });

  it("leaves a dropped stream to EventSource's own retry", () => {
    const onError = vi.fn();
    createClient("").stream({ onView: () => {}, onError });
    FakeSource.made[0]!.fail(false);
    vi.advanceTimersByTime(60_000);
    expect(onError).toHaveBeenCalledOnce();
    expect(FakeSource.made).toHaveLength(1);
  });

  it("opens a new one after an error response, backing off", () => {
    const onView = vi.fn();
    createClient("").stream({ onView });
    FakeSource.made[0]!.fail(true); // a 502 while failing over
    vi.advanceTimersByTime(1_999);
    expect(FakeSource.made).toHaveLength(1);
    vi.advanceTimersByTime(1);
    expect(FakeSource.made).toHaveLength(2);
    FakeSource.made[1]!.fail(true);
    vi.advanceTimersByTime(3_999);
    expect(FakeSource.made).toHaveLength(2);
    vi.advanceTimersByTime(1);
    expect(FakeSource.made).toHaveLength(3);
    // A view resets the backoff.
    FakeSource.made[2]!.listeners.view!(
      new MessageEvent("view", { data: "{}" }),
    );
    expect(onView).toHaveBeenCalledOnce();
    FakeSource.made[2]!.fail(true);
    vi.advanceTimersByTime(2_000);
    expect(FakeSource.made).toHaveLength(4);
  });

  it("stops retrying once unsubscribed", () => {
    const stop = createClient("").stream({ onView: () => {} });
    FakeSource.made[0]!.fail(true);
    stop();
    vi.advanceTimersByTime(60_000);
    expect(FakeSource.made).toHaveLength(1);
    expect(FakeSource.made[0]!.closed).toBe(true);
  });
});

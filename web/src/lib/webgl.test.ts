// SPDX-License-Identifier: Apache-2.0
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { releaseWhenDetached } from "./webgl";

function fakeContext(canvas: HTMLCanvasElement, lost = false) {
  const loseContext = vi.fn();
  const gl = {
    canvas,
    isContextLost: () => lost,
    getExtension: (name: string) =>
      name === "WEBGL_lose_context" ? { loseContext } : null,
  } as unknown as WebGLRenderingContext;
  return { gl, loseContext };
}

describe("releaseWhenDetached", () => {
  beforeEach(() => vi.useFakeTimers());
  afterEach(() => vi.useRealTimers());

  it("loses the context once its canvas has left the page", () => {
    const canvas = document.createElement("canvas");
    document.body.append(canvas);
    const { gl, loseContext } = fakeContext(canvas);
    releaseWhenDetached(gl);
    canvas.remove();
    vi.runAllTimers();
    expect(loseContext).toHaveBeenCalledOnce();
  });

  it("keeps the context of a canvas still on the page", () => {
    const canvas = document.createElement("canvas");
    document.body.append(canvas);
    const { gl, loseContext } = fakeContext(canvas);
    releaseWhenDetached(gl);
    vi.runAllTimers();
    expect(loseContext).not.toHaveBeenCalled();
    canvas.remove();
  });

  it("leaves an already lost context alone", () => {
    const { gl, loseContext } = fakeContext(
      document.createElement("canvas"),
      true,
    );
    releaseWhenDetached(gl);
    vi.runAllTimers();
    expect(loseContext).not.toHaveBeenCalled();
  });
});

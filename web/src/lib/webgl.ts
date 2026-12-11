// SPDX-License-Identifier: Apache-2.0
/**
 * Give a WebGL context's GPU memory back once its canvas has left the page.
 *
 * A renderer's dispose() deletes its textures and programs, but the context
 * itself (and its drawing buffer, ~16 MB for a full-screen canvas) stays until
 * the canvas is garbage collected, and Chromium holds at most 16 live contexts,
 * dropping the oldest. On the Pi kiosk, which runs for days, that is memory
 * held for nothing.
 *
 * The context is lost only if the canvas is gone a tick later: a canvas that
 * is still on the page (the same element getting a new renderer, or one
 * mid-transition) keeps a working context, since getContext() would return
 * the lost one forever after.
 */
export function releaseWhenDetached(
  gl: WebGLRenderingContext | WebGL2RenderingContext,
): void {
  const canvas = gl.canvas;
  if (
    typeof HTMLCanvasElement === "undefined" ||
    !(canvas instanceof HTMLCanvasElement)
  )
    return;
  setTimeout(() => {
    if (!canvas.isConnected && !gl.isContextLost())
      gl.getExtension("WEBGL_lose_context")?.loseContext();
  }, 0);
}

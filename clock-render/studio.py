# SPDX-License-Identifier: Apache-2.0
"""The browser the clock is drawn in: serves it the page and the layers,
tells it what to draw and takes its frames. Used by render.py and preview.py.

The browser is started here, not by an automation library: those watch the
page's sockets, and so copy every frame sent (3.4 MB, 40 a second).
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import os
import shutil
import tempfile
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any

from aiohttp import WSMsgType, web

W, H = 1920, 1200
FRAME_BYTES = W * H * 3 // 2
HERE = Path(__file__).resolve().parent
_ARGS = [
    "--headless=new",
    "--no-sandbox",  # root in a container of its own; only our page is opened
    "--no-first-run",
    "--no-default-browser-check",
    "--disable-extensions",
    "--disable-background-networking",
    "--disable-component-update",
    "--disable-sync",
    "--disable-background-timer-throttling",
    "--disable-renderer-backgrounding",
    "--disable-dev-shm-usage",
    "--ignore-gpu-blocklist",
    "--enable-gpu",
    "--use-angle=gl-egl",
    "--force-color-profile=srgb",
]

Sink = Callable[[memoryview], Awaitable[None]]


def find_browser() -> Path:
    """$CLOCK_RENDER_BROWSER, else the newest one playwright installed."""
    if named := os.environ.get("CLOCK_RENDER_BROWSER"):
        return Path(named)
    root = Path(os.environ.get("PLAYWRIGHT_BROWSERS_PATH", HERE.parent / "browsers"))
    found = sorted(root.glob("chromium-*/chrome-linux*/chrome"))
    if not found:
        raise FileNotFoundError(f"no chromium under {root}")
    return found[-1]


class Studio:
    """One page, drawing one minute at a time."""

    def __init__(
        self, layers: Path, *, dist: Path = HERE / "dist", device: str | None = None
    ) -> None:
        self._layers, self._dist, self._device = layers, dist, device
        self._sink: Sink | None = None
        self._next = 0
        self._turn = asyncio.Condition()
        self._orders: web.WebSocketResponse | None = None
        self._here = asyncio.Event()
        self._waiting: dict[int, asyncio.Future[Any]] = {}
        self._calls = 0
        self.errors: list[str] = []
        self.renderer = ""

    async def __aenter__(self) -> Studio:
        app = web.Application()
        app.router.add_get("/frames", self._frames)
        app.router.add_get("/orders", self._listen)
        app.router.add_static("/layers", self._layers)
        app.router.add_get("/", self._index)
        app.router.add_static("/", self._dist)
        self._runner = web.AppRunner(app, access_log=None)
        await self._runner.setup()
        await web.TCPSite(self._runner, "127.0.0.1", 0).start()
        self._url = f"127.0.0.1:{self._runner.addresses[0][1]}"
        self._profile = tempfile.mkdtemp(prefix="clock-render-")
        # Which GPU, on a box with two: DRI_PRIME alone doesn't move it.
        gpu = [f"--render-node-override={self._device}"] if self._device else []
        self._browser = await asyncio.create_subprocess_exec(
            str(find_browser()), *_ARGS, *gpu, f"--user-data-dir={self._profile}", f"http://{self._url}/",
            stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.DEVNULL,
            start_new_session=True,
        )  # fmt: skip
        try:
            await asyncio.wait_for(self._here.wait(), 30)
        except TimeoutError:
            await self.__aexit__()
            raise RuntimeError("the page never opened") from None
        return self

    async def __aexit__(self, *_: object) -> None:
        if self._browser.returncode is None:
            self._browser.terminate()
            try:
                await asyncio.wait_for(self._browser.wait(), 5)
            except TimeoutError:
                with contextlib.suppress(ProcessLookupError):
                    os.killpg(self._browser.pid, 9)
                await self._browser.wait()
        await self._runner.cleanup()
        shutil.rmtree(self._profile, ignore_errors=True)

    async def _index(self, _: web.Request) -> web.FileResponse:
        return web.FileResponse(self._dist / "index.html")

    async def _listen(self, request: web.Request) -> web.WebSocketResponse:
        ws = web.WebSocketResponse(max_msg_size=64 << 20)
        await ws.prepare(request)
        self._orders = ws
        self._here.set()
        async for msg in ws:
            got = json.loads(msg.data)
            reply = self._waiting.pop(got.get("id", 0), None)
            if reply is None:
                self.errors.append(str(got.get("error")))
            elif "error" in got:
                reply.set_exception(RuntimeError(got["error"]))
            else:
                reply.set_result(got.get("said"))
        for reply in self._waiting.values():
            if not reply.done():
                reply.set_exception(RuntimeError("the page went away"))
        self._waiting.clear()
        return ws

    async def _call(self, call: str, *args: Any) -> Any:
        assert self._orders
        self._calls += 1
        reply: asyncio.Future[Any] = asyncio.get_running_loop().create_future()
        self._waiting[self._calls] = reply
        await self._orders.send_str(json.dumps({"id": self._calls, "call": call, "args": args}))
        return await reply

    async def _frames(self, request: web.Request) -> web.WebSocketResponse:
        """One lane of frames (web clock-video/post.ts): each waits its turn."""
        ws = web.WebSocketResponse(max_msg_size=FRAME_BYTES + 1024, compress=False)
        await ws.prepare(request)
        async for msg in ws:
            if msg.type != WSMsgType.BINARY:
                break
            frame = int.from_bytes(msg.data[:4], "big")
            async with self._turn:
                await self._turn.wait_for(lambda f=frame: self._next == f or self._sink is None)
                if self._sink is None:
                    break
                try:
                    await self._sink(memoryview(msg.data)[4:])
                except Exception as e:  # the encoder's gone, or a bad frame
                    self.errors.append(repr(e))
                    self._sink = None
                    self._turn.notify_all()
                    break
                self._next += 1
                self._turn.notify_all()
            await ws.send_str("k")
        return ws

    async def figures(self, at: float, *, hour24: bool) -> str:
        return str(await self._call("figures", at * 1000, hour24))

    async def pick(
        self, photos: list[dict[str, Any]], was: str, recent: list[str], at: float
    ) -> str:
        return str(await self._call("pick", photos, was, recent, at * 1000))

    async def open(self, spec: dict[str, Any]) -> str:
        """Set the scene; the GPU it's drawn by."""
        self.renderer = await self._call("open", spec)
        return self.renderer

    async def minute(self, minute: dict[str, Any], sink: Sink) -> dict[str, Any]:
        """Draw `minute` (web clock-video/main.ts Minute), each frame to `sink`."""
        self._sink, self._next = sink, 0
        try:
            return await self._call("minute", minute, f"ws://{self._url}/frames")
        finally:
            self._sink = None
            async with self._turn:
                self._turn.notify_all()

    async def stills(self, minute: dict[str, Any], at: list[float]) -> dict[str, Any]:
        return await self._call("minute", minute, None, at)


def meta_for(layers: Path, key: str, photo: dict[str, Any]) -> dict[str, Any]:
    """What the page needs to know of a prepared photo; `photo` is
    pineda-web's record of it."""
    m = json.loads((layers / key / "meta.json").read_text())
    keep = ("w", "h", "depth", "move", "subject", "bulbs")
    return {
        "key": key,
        "tint": photo.get("tint"),
        "faces": photo.get("faces") or [],
        **{k: m[k] for k in keep},
    }

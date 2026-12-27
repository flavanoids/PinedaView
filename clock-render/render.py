#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Draws the Photo Clock's next few minutes as video, for a display that has
asked for it, and keeps doing so. See docs/CLOCK_VIDEO.md.

    render.py --server http://127.0.0.1:8080 --layers DIR --out DIR

The display tells pineda-web how its clock is laid out; this asks
pineda-web, draws each coming minute into OUT/<job>/<minute>.mp4, checks it,
and lists it in OUT/index.json, which pineda-web serves from. Nobody asking:
nothing drawn. Anything going wrong: that minute isn't listed, and the
display draws its clock live, as it does without any of this.
"""

from __future__ import annotations

import argparse
import asyncio
import contextlib
import json
import logging
import shutil
import signal
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import aiohttp
from encoder import Encoder, command
from layers import key as layer_key
from plan import HOLD_S, Plan, direction, starts
from segment import BadSegmentError, blank, pieces
from studio import H, Studio, W, meta_for

log = logging.getLogger("clock-render")

PIECE_S = 2
LEAVE_S = 90
"""The display asks every 20 s; not for this long, and it's gone."""
CLOSE_S = 300
RESTART_S = 6 * 3600
"""A new browser now and then, whatever it may have leaked."""


@dataclass
class Options:
    server: str
    layers: Path
    out: Path
    device: str | None
    encoder: str
    fps: int
    mbps: int
    ahead: int
    hot: int


@dataclass
class Job:
    """The clock being drawn: one layout, one browser."""

    id: str
    spec: dict[str, Any]
    studio: Studio
    opened: float


def temperature() -> int | None:
    """The CPU's, °C."""
    for h in Path("/sys/class/hwmon").glob("hwmon*"):
        with contextlib.suppress(OSError, ValueError):
            if (h / "name").read_text().strip() in ("coretemp", "k10temp"):
                return int((h / "temp1_input").read_text()) // 1000
    return None


class Renderer:
    """One display's clock, kept a few minutes ahead."""

    def __init__(self, o: Options) -> None:
        self.o = o
        self.job: Job | None = None
        self.minutes: dict[int, dict[str, Any]] = {}
        """What's drawn, for the job `drawn_for`: it outlives a browser."""
        self.drawn_for = ""
        self.plan = Plan(o.out / "plan.json").load()
        self.photos: dict[str, dict[str, Any]] = {}
        self._photos_at = 0.0
        self.cost = 25.0
        """Seconds a minute takes to draw, as measured."""
        self.trouble = 0
        self._hot = False

    # ── What's wanted ──────────────────────────────────────────────────────

    async def screen(self, http: aiohttp.ClientSession) -> dict[str, Any] | None:
        async with http.get(f"{self.o.server}/api/clock-video/screen") as r:
            if r.status == 404:
                return None
            r.raise_for_status()
            got: dict[str, Any] = await r.json()
            return got if got["seen_s"] < LEAVE_S else None

    async def library(self, http: aiohttp.ClientSession) -> None:
        """The photos that can be drawn: approved, unturned, layers made."""
        if time.monotonic() - self._photos_at < 30 and self.photos:
            return
        async with http.get(f"{self.o.server}/api/photos") as r:
            r.raise_for_status()
            listed = await r.json()
        ready = {
            p["name"]: p
            for p in listed
            if not p.get("rotation")
            and (self.o.layers / layer_key(p["name"]) / "meta.json").is_file()
        }
        if self.photos:
            added = [n for n in ready if n not in self.photos and n not in self.plan.recent]
            # A batch joins the shuffle; a few go straight on.
            self.plan.new += added[:5]
        self.photos = ready
        self._photos_at = time.monotonic()

    def next_minute(self, now: float) -> int | None:
        """The first coming minute not drawn yet that can still be in time."""
        this = int(now // 60)
        for m in range(this + 1, this + 1 + self.o.ahead):
            if m not in self.minutes and m * 60 - now > self.cost * 1.15:
                return m
        return None

    # ── Drawing ────────────────────────────────────────────────────────────

    async def open(self, want: dict[str, Any]) -> Job:
        await self.close()
        studio = await Studio(self.o.layers, device=self.o.device).__aenter__()
        job = Job(want["job"], want["spec"], studio, time.monotonic())
        self.job = job
        if job.id != self.drawn_for:
            self.minutes, self.drawn_for = {}, job.id
        gpu = await studio.open(want["spec"])
        (self.o.out / job.id).mkdir(exist_ok=True)
        log.info("job %s: %s glass, drawn by %s", job.id, want["spec"]["glass"], gpu)
        return job

    async def close(self) -> None:
        if self.job:
            job, self.job = self.job, None
            await job.studio.__aexit__(None, None, None)

    async def draw(self, job: Job, minute: int) -> None:
        """One minute, start to listed."""
        o, st = self.o, job.studio
        by_name = self.photos
        listed = list(by_name.values())

        async def pick(was: str, recent: list[str], at: float) -> str:
            return await st.pick(listed, was, recent, at)

        turns = await self.plan.fill(minute, set(by_name), pick)
        hour24 = bool(job.spec["hour24"])
        t0 = minute * 60
        order = {
            "start": t0, "seconds": 60, "fps": o.fps, "hold": HOLD_S,
            "was": await st.figures(t0 - 60, hour24=hour24),
            "now": await st.figures(t0, hour24=hour24),
            "turns": [
                {"meta": meta_for(o.layers, layer_key(n), by_name[n]),
                 "at": starts(t), "dir": direction(t)}
                for t, n in turns
            ],
        }  # fmt: skip
        part = o.out / job.id / f"{minute}.part"
        frames = 0

        async def sink(data: memoryview) -> None:
            nonlocal frames
            if frames % (o.fps * PIECE_S) == 0 and blank(data, W, H):
                raise BadSegmentError(f"frame {frames} is blank")
            frames += 1
            await enc.frame(data)

        device = o.device if o.encoder == "gpu" else None
        began = time.monotonic()
        try:
            async with Encoder(
                command(part, device=device, size=(W, H), fps=o.fps, mbps=o.mbps)
            ) as enc:
                await st.minute(order, sink)
            at = await asyncio.to_thread(pieces, part, frames=60 * o.fps, per_piece=o.fps * PIECE_S)
            part.replace(part.with_suffix(".mp4"))
        finally:
            part.unlink(missing_ok=True)
        took = time.monotonic() - began
        self.cost = self.cost * 0.7 + took * 0.3
        self.minutes[minute] = {
            "minute": minute, "pieces": at,
            "turns": [{"at": starts(t), "name": n} for t, n in turns],
        }  # fmt: skip
        self.plan.save()
        self.publish()
        log.info("%s drawn in %.1f s, %d MB", order["now"], took, at[-1] >> 20)

    # ── What's on offer ────────────────────────────────────────────────────

    def publish(self) -> None:
        """List what's ready, and clear away what's been."""
        this = int(time.time() // 60)
        self.minutes = {m: v for m, v in self.minutes.items() if m >= this - 1}
        index = {
            "job": self.drawn_for,
            "piece_s": PIECE_S,
            "minutes": list(self.minutes.values()),
        }
        tmp = self.o.out / "index.tmp"
        tmp.write_text(json.dumps(index))
        tmp.replace(self.o.out / "index.json")
        for d in self.o.out.iterdir():
            if not d.is_dir():
                continue
            if d.name != self.drawn_for:
                shutil.rmtree(d, ignore_errors=True)
                continue
            for f in d.glob("*.mp4"):
                if int(f.stem) not in self.minutes:
                    f.unlink(missing_ok=True)

    def cool(self) -> bool:
        """Whether this box can take the work; the live clock does till it can."""
        t = temperature()
        if t is None:
            return True
        hot = t >= self.o.hot or (self._hot and t >= self.o.hot - 10)
        if hot != self._hot:
            log.warning("CPU %d°C: %s", t, "resting" if hot else "carrying on")
        self._hot = hot
        return not hot

    async def once(self, http: aiohttp.ClientSession) -> float:
        """Do the next thing there is to do; seconds till there may be more."""
        want = await self.screen(http)
        if want is None:
            if self.job and time.monotonic() - self.job.opened > CLOSE_S:
                log.info("no display asking: resting")
                await self.close()
                self.drawn_for = ""
                self.publish()
            return 5
        await self.library(http)
        if len(self.photos) < 2 or not self.cool():
            return 10
        job = self.job
        if not job or job.id != want["job"]:
            job = await self.open(want)
            self.publish()
        elif time.monotonic() - job.opened > RESTART_S:
            job = await self.open(want)
        minute = self.next_minute(time.time())
        if minute is None:
            self.publish()
            return 3
        limit = max(55.0, self.cost * 2)
        await asyncio.wait_for(self.draw(job, minute), limit)
        self.trouble = 0
        return 0.2

    async def run(self, stop: asyncio.Event) -> None:
        self.publish()
        timeout = aiohttp.ClientTimeout(total=10)
        async with aiohttp.ClientSession(timeout=timeout) as http:
            while not stop.is_set():
                try:
                    wait = await self.once(http)
                except aiohttp.ClientError as e:
                    log.warning("pineda-web: %s", e)
                    wait = 10
                except (BadSegmentError, RuntimeError, OSError, TimeoutError) as e:
                    self.trouble += 1
                    said = self.job.studio.errors[-3:] if self.job else []
                    log.exception("a minute failed (%d in a row): %r %s", self.trouble, e, said)
                    await self.close()  # what's drawn is still good
                    wait = min(300, 2**self.trouble)
                with contextlib.suppress(TimeoutError):
                    await asyncio.wait_for(stop.wait(), wait)
        await self.close()
        self.publish()


def options() -> Options:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--server", default="http://127.0.0.1:8080")
    p.add_argument("--layers", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--device", help="the GPU, e.g. /dev/dri/renderD128")
    p.add_argument("--encoder", choices=["gpu", "cpu"], default="gpu")
    p.add_argument("--fps", type=int, default=40)
    p.add_argument("--mbps", type=int, default=14)
    p.add_argument("--ahead", type=int, default=3, help="minutes kept ready")
    p.add_argument("--hot", type=int, default=88, help="rest while the CPU is this hot, C")
    return Options(**vars(p.parse_args()))


async def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    o = options()
    o.out.mkdir(parents=True, exist_ok=True)
    stop = asyncio.Event()
    for s in (signal.SIGTERM, signal.SIGINT):
        asyncio.get_running_loop().add_signal_handler(s, stop.set)
    await Renderer(o).run(stop)


if __name__ == "__main__":
    asyncio.run(main())

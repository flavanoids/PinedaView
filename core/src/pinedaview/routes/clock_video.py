# SPDX-License-Identifier: Apache-2.0
"""The Photo Clock as video: what a display asks for and plays."""

from __future__ import annotations

import asyncio

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse

from pinedaview.clock_video import ClockVideoScreen, ClockVideoSpec, ClockVideoStatus
from pinedaview.routes.deps import RuntimeDep

router = APIRouter()


@router.post("/api/clock-video/screen")
async def ask_for_clock_video(body: ClockVideoSpec, runtime: RuntimeDep) -> ClockVideoStatus:
    """Ask for this layout's clock as video, and see what's ready.

    A display playing it asks every 20 s; drawing stops when none has for a
    while.
    """
    photos = await asyncio.to_thread(runtime.photos.all)
    return runtime.clock_video.ask(body, {p.name for p in photos})


@router.get("/api/clock-video/screen")
async def clock_video_screen(runtime: RuntimeDep) -> ClockVideoScreen:
    """The layout to draw, for clock-render."""
    screen = runtime.clock_video.screen()
    if screen is None:
        raise HTTPException(status_code=404, detail="no display has asked")
    return screen


@router.get("/api/clock-video/{job}/{minute}.mp4")
async def clock_video_minute(job: str, minute: int, runtime: RuntimeDep) -> FileResponse:
    """A minute of the clock (fetched a piece at a time, by Range)."""
    path = runtime.clock_video.file(job, minute)
    if path is None:
        raise HTTPException(status_code=404, detail="not drawn")
    # Played once and gone: no copy on the kiosk's SD card.
    return FileResponse(path, media_type="video/mp4", headers={"Cache-Control": "no-store"})

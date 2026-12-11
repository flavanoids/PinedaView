# SPDX-License-Identifier: Apache-2.0
"""Playback control and the pictures the cards proxy (covers, cameras, news)."""

from __future__ import annotations

import asyncio
import logging
import time
from typing import TYPE_CHECKING

import httpx
from fastapi import (
    APIRouter,
    HTTPException,
    Response,
)
from fastapi.responses import (
    FileResponse,
    StreamingResponse,
)
from pydantic import BaseModel

from pinedaview.media_control import Action as MediaAction
from pinedaview.media_control import MediaError
from pinedaview.providers.news import NEWS_CACHE
from pinedaview.providers.news import valid_id as valid_news_id
from pinedaview.providers.traffic_cams import CAM_CACHE, valid_file
from pinedaview.routes.deps import RuntimeDep
from pinedaview.takeover import (
    CameraTakeover,
)

if TYPE_CHECKING:
    from collections.abc import AsyncIterator, Callable

    from pinedaview.runtime import Runtime

logger = logging.getLogger(__name__)

router = APIRouter()


class MediaResult(BaseModel):
    """What the kiosk speaker does after a controller press."""

    action: MediaAction
    state: str
    volume: int | None = None


@router.post(
    "/api/media/{action}",
    responses={
        404: {"description": "media_off: no Music Assistant configured"},
        409: {"description": "nothing, elsewhere (a phone is playing) or away"},
    },
)
async def media_action(action: MediaAction, runtime: RuntimeDep) -> MediaResult:
    """Play, pause or skip what's playing (the kiosk's controller outside a game)."""
    # The kiosk's game controller outside a game (web/src/lib/padControls).
    if runtime.media is None:
        raise HTTPException(status_code=404, detail="media_off")
    store = runtime.stores.get("nowPlaying")
    snap = store.snapshot() if store is not None else None
    playing = bool(snap is not None and (snap.value or {}).get("playing"))
    try:
        return MediaResult(**await runtime.media.act(action, playing))
    except MediaError as exc:
        # 409 for every refusal, "away" too: a 502/503 would send the
        # kiosk's nginx to the standby (proxy_next_upstream).
        raise HTTPException(status_code=409, detail=exc.code) from exc


def _camera_showing(runtime: Runtime, name: str) -> bool:
    """Whether camera ``name`` is in the takeover on screen (main or picture-in-picture)."""
    cur = runtime.takeover.current()
    if cur is None or not isinstance(cur.card, CameraTakeover):
        return False
    return name in (cur.card.camera, cur.card.pip_camera)


async def _open_camera(
    client: httpx.AsyncClient, request: httpx.Request, still_wanted: Callable[[], bool]
) -> httpx.Response:
    """Open go2rtc's stream, asking again for up to 15 s while it is still wanted.

    A battery camera's video reaches go2rtc a few seconds after Home
    Assistant says the stream started; until then go2rtc answers 500. Keep
    asking while the card is up rather than fail the screen, which would
    only try again after its own back-off.

    Raises:
        HTTPException: 502 when the stream doesn't open in time.
    """
    deadline = time.monotonic() + 15
    while True:
        try:
            upstream = await client.send(request, stream=True)
            upstream.raise_for_status()
        except httpx.HTTPError as exc:
            if isinstance(exc, httpx.HTTPStatusError):
                await exc.response.aclose()
            if time.monotonic() < deadline and still_wanted():
                await asyncio.sleep(0.5)
                continue
            raise HTTPException(status_code=502, detail="camera stream unavailable") from exc
        return upstream


@router.get("/api/cameras/{name}/stream.mp4")
async def camera_stream(name: str, runtime: RuntimeDep) -> StreamingResponse:
    """A camera's live video while its takeover is on screen."""
    # The camera's live video (fragmented MP4 from go2rtc), and only
    # while its takeover is up — the server has no auth, so this isn't a
    # way to watch the cameras from anywhere on the LAN. Ends when the
    # takeover comes down.
    cams = runtime.settings.cameras
    if name not in cams.streams or not _camera_showing(runtime, name):
        raise HTTPException(status_code=404, detail="camera not showing")
    await runtime.cameras.started(name)
    client = httpx.AsyncClient(timeout=httpx.Timeout(10, read=None))
    request = client.build_request(
        "GET", f"{cams.go2rtc}/api/stream.mp4", params={"src": cams.streams[name]}
    )
    try:
        upstream = await _open_camera(client, request, lambda: _camera_showing(runtime, name))
    except HTTPException:
        await client.aclose()
        raise

    async def relay() -> AsyncIterator[bytes]:
        try:
            async for chunk in upstream.aiter_bytes():
                if not _camera_showing(runtime, name):
                    return
                yield chunk
        finally:
            await upstream.aclose()
            await client.aclose()

    return StreamingResponse(
        relay(),
        media_type=upstream.headers.get("content-type", "video/mp4"),
        headers={"Cache-Control": "no-store"},
    )


@router.get("/api/nowplaying/cover", include_in_schema=False)
async def now_playing_cover(runtime: RuntimeDep) -> Response:
    """The cover art of what's playing."""
    data = runtime.mqtt.cover() if runtime.mqtt is not None else None
    if not data:
        raise HTTPException(status_code=404, detail="no album art")
    media = "image/png" if data[:8] == b"\x89PNG\r\n\x1a\n" else "image/jpeg"
    return Response(content=data, media_type=media, headers={"Cache-Control": "no-cache"})


@router.get("/api/cams/{name}", include_in_schema=False)
async def traffic_cam(name: str) -> Response:
    """A traffic camera's latest picture."""
    # The traffic provider's in-memory copy — one per camera, replaced
    # every ~3 min. The URL carries ?v=<capture time>, so a new capture is
    # a new URL and each one can be cached for its whole lifetime.
    data = CAM_CACHE.get(name) if valid_file(name) else None
    if not data:
        raise HTTPException(status_code=404, detail="no such camera image")
    return Response(
        content=data,
        media_type="image/jpeg",
        headers={"Cache-Control": "public, max-age=900, immutable"},
    )


@router.get("/api/news/{story_id}.jpg", include_in_schema=False)
async def news_picture(story_id: str) -> Response:
    """A news story's picture."""
    # The news provider's blurred copy of a story's picture, kept while the
    # story is in the rotation. A story id is a hash of its article URL,
    # so each picture is cached for its whole lifetime.
    data = NEWS_CACHE.get(story_id) if valid_news_id(story_id) else None
    if not data:
        raise HTTPException(status_code=404, detail="no such news picture")
    return Response(
        content=data,
        media_type="image/jpeg",
        headers={"Cache-Control": "public, max-age=86400, immutable"},
    )


@router.get("/api/home-cams/{name}.jpg", include_in_schema=False)
async def home_cam(name: str, runtime: RuntimeDep) -> FileResponse:
    """Antigua's latest picture from a home camera."""
    # Antigua's latest photo from the doorbell or the garage camera, for
    # the home-cams card. Only configured camera names, so the path can't
    # wander out of the directory.
    cams = runtime.settings.cameras
    path = cams.snapshots_dir / f"{name}.jpg" if cams.snapshots_dir else None
    if name not in cams.streams or path is None or not path.is_file():
        raise HTTPException(status_code=404, detail="no such camera photo")
    return FileResponse(
        path,
        media_type="image/jpeg",
        headers={"Cache-Control": "no-cache, must-revalidate"},
    )

# SPDX-License-Identifier: Apache-2.0
"""The music-video library and its preferences."""

from __future__ import annotations

import logging

from fastapi import (
    APIRouter,
    HTTPException,
    Response,
)
from fastapi.responses import (
    FileResponse,
)
from pydantic import BaseModel, Field

from pinedaview.household import (
    MusicVideoPrefs,
)
from pinedaview.music_videos import ArtistView
from pinedaview.routes.deps import RuntimeDep, broadcast_view_change

logger = logging.getLogger(__name__)

router = APIRouter()


class MusicVideoEdit(BaseModel):
    """Changes to one artist's music videos."""

    hidden: bool | None = None
    hidden_clips: list[str] | None = None
    pinned: bool | None = None
    """Keep in the hot cache whatever its heat; pinning an archived artist
    brings it back."""


class MusicVideoFetchError(BaseModel):
    """Why a music video couldn't be fetched."""

    artist: str
    error: str
    at: float
    """Unix seconds."""
    permanent: bool
    """True: the artist has nothing usable (not tried for 30 days). False: a
    passing failure, usually YouTube or an out-of-date yt-dlp (tried again
    in a couple of hours)."""


class MusicVideoUsage(BaseModel):
    """The music-video library: settings and the space it uses."""

    configured: bool
    """``[music_videos] hot_dir`` is set; without it nothing is fetched."""
    prefs: MusicVideoPrefs
    hot_bytes: int
    hot_artists: int
    cold_bytes: int
    cold_artists: int
    cold_available: bool
    pinned_bytes: int = 0
    """Of ``hot_bytes``, what pinned artists hold."""
    up_next: str | None = None
    """The slug Music Assistant says plays next (kept ready), if any."""
    fetching: str | None
    queue: list[str]
    """Artists waiting their turn to be fetched, next first."""
    last_error: MusicVideoFetchError | None = None
    """The latest fetch that failed, until one works again."""
    artists: list[ArtistView]


class PrefetchRequest(BaseModel):
    """Artists whose videos to fetch ahead of time."""

    artists: list[str] = Field(min_length=1, max_length=60)
    """Names as they play; "Selena (Selena Quintanilla)" adds search words."""


class PrefetchResult(BaseModel):
    """Which artists were queued, already cached or already waiting."""

    queued: list[str]
    cached: list[str]
    """Already there in full."""
    waiting: list[str]
    """Already lined up or being fetched."""


@router.get("/api/music-videos/prefs")
async def music_video_prefs(runtime: RuntimeDep) -> MusicVideoPrefs:
    """The music-video settings."""
    return runtime.household.music_videos


@router.put("/api/music-videos/prefs")
async def set_music_video_prefs(body: MusicVideoPrefs, runtime: RuntimeDep) -> MusicVideoPrefs:
    """Change the music-video settings."""
    runtime.household = runtime.household.model_copy(update={"music_videos": body})
    runtime.save_household()
    await runtime.music_videos.follow()
    broadcast_view_change(runtime, "music-videos")
    return body


@router.get("/api/music-videos")
async def music_video_library(runtime: RuntimeDep) -> MusicVideoUsage:
    """The music-video library."""
    usage = await runtime.music_videos.usage()
    return MusicVideoUsage(
        **usage,
        configured=runtime.settings.music_videos.hot_dir is not None,
        prefs=runtime.household.music_videos,
    )


@router.get("/api/music-videos/{slug}/{name}", include_in_schema=False)
async def music_video_clip(slug: str, name: str, runtime: RuntimeDep) -> FileResponse:
    """One music-video file."""
    path = await runtime.music_videos.clip_path(slug, name)
    if path is None:
        raise HTTPException(status_code=404, detail="no such clip")
    kind = "image/jpeg" if name.endswith(".jpg") else "video/mp4"
    return FileResponse(path, media_type=kind, headers={"Cache-Control": "public, max-age=604800"})


@router.patch("/api/music-videos/{slug}")
async def edit_music_videos(slug: str, body: MusicVideoEdit, runtime: RuntimeDep) -> ArtistView:
    """Change an artist's music videos."""
    row = await runtime.music_videos.edit(slug, body.hidden, body.hidden_clips, body.pinned)
    if row is None:
        raise HTTPException(status_code=404, detail="no clips for that artist")
    return row


@router.delete("/api/music-videos/{slug}", status_code=204)
async def delete_music_videos(slug: str, runtime: RuntimeDep) -> Response:
    """Delete an artist's music videos."""
    if not await runtime.music_videos.delete(slug):
        raise HTTPException(status_code=404, detail="no clips for that artist")
    return Response(status_code=204)


@router.post("/api/music-videos/prefetch", status_code=202)
async def prefetch_music_videos(body: PrefetchRequest, runtime: RuntimeDep) -> PrefetchResult:
    """Fetch artists' music videos ahead of time."""
    if runtime.settings.music_videos.hot_dir is None:
        raise HTTPException(status_code=409, detail="music videos aren't set up")
    lines = [a[:120] for a in body.artists if a.strip()]
    return PrefetchResult(**await runtime.music_videos.prefetch(lines))


@router.post("/api/music-videos/{slug}/refetch", status_code=202)
async def refetch_music_videos(slug: str, runtime: RuntimeDep) -> Response:
    """Fetch an artist's music videos again."""
    if not await runtime.music_videos.refetch(slug):
        raise HTTPException(status_code=404, detail="no clips for that artist")
    return Response(status_code=202)


@router.post("/api/music-videos/{slug}/archive", status_code=204)
async def archive_music_videos(slug: str, runtime: RuntimeDep) -> Response:
    """Move an artist to the archive now (unpins it)."""
    result = await runtime.music_videos.archive(slug)
    if result == "missing":
        raise HTTPException(status_code=404, detail="no clips for that artist")
    if result == "busy":
        raise HTTPException(status_code=409, detail="playing or being fetched right now")
    if result == "unavailable":
        raise HTTPException(status_code=503, detail="the archive isn't reachable")
    return Response(status_code=204)


@router.post("/api/music-videos/{slug}/restore", status_code=202)
async def restore_music_videos(slug: str, runtime: RuntimeDep) -> Response:
    """Bring an archived artist back to the hot cache."""
    if not await runtime.music_videos.restore(slug):
        raise HTTPException(status_code=404, detail="no archived clips for that artist")
    return Response(status_code=202)

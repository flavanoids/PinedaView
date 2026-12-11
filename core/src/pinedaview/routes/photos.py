# SPDX-License-Identifier: Apache-2.0
"""The photo library, uploads and approvals, and the wallpaper."""

from __future__ import annotations

import asyncio
import logging
from typing import TYPE_CHECKING, Annotated

from fastapi import (
    APIRouter,
    File,
    HTTPException,
    Response,
    UploadFile,
)
from fastapi.responses import (
    FileResponse,
)
from pydantic import BaseModel

from pinedaview.photos import DuplicatePhotoError, Photo, TooLongError
from pinedaview.routes.deps import RuntimeDep, broadcast_view_change

if TYPE_CHECKING:
    from pinedaview.runtime import Runtime

logger = logging.getLogger(__name__)

router = APIRouter()


# Fire-and-forget tasks (photo cutouts), held so they aren't garbage-collected.
_background: set[asyncio.Task[None]] = set()


class PhotoOrder(BaseModel):
    """The photos in the order to show them."""

    names: list[str]


@router.get("/api/photos")
async def list_photos(runtime: RuntimeDep) -> list[Photo]:
    """The photo library."""
    return await asyncio.to_thread(runtime.photos.all)


def _cut_out_subject(runtime: Runtime, name: str) -> None:
    """Make the Photo Clock's cutout in the background.

    Screens pick it up from the next photos push.
    """

    async def run() -> None:
        if await asyncio.to_thread(runtime.photos.make_subjects, [name]):
            broadcast_view_change(runtime, "photos")

    _background.add(task := asyncio.create_task(run(), name=f"photo-subject-{name}"))
    task.add_done_callback(_background.discard)


async def _add_photo(runtime: Runtime, file: UploadFile, *, pending: bool) -> Photo:
    data = await file.read()
    try:
        photo = await asyncio.to_thread(
            runtime.photos.add, file.filename or "photo.jpg", data, pending=pending
        )
    except DuplicatePhotoError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except TooLongError as exc:
        raise HTTPException(status_code=413, detail=str(exc)) from exc
    except ValueError as exc:
        logger.warning(
            "photo rejected: %r (%d bytes, starts %s): %s",
            file.filename,
            len(data),
            data[:16].hex(),
            exc,
        )
        raise HTTPException(status_code=415, detail=str(exc)) from exc
    if not pending:
        runtime.resolve_cards()
        _cut_out_subject(runtime, photo.name)
    broadcast_view_change(runtime, "photos")
    return photo


@router.post("/api/photos", status_code=201)
async def upload_photo(runtime: RuntimeDep, file: Annotated[UploadFile, File()]) -> Photo:
    """Upload a photo from the guest drop-off (the QR code and /upload).

    Follows Settings → Photos → Guest uploads.
    """
    policy = runtime.household.guest_uploads
    if policy == "off":
        raise HTTPException(status_code=403, detail="guest uploads are turned off")
    return await _add_photo(runtime, file, pending=policy == "review")


@router.post("/api/photos/library", status_code=201)
async def add_to_library(runtime: RuntimeDep, file: Annotated[UploadFile, File()]) -> Photo:
    """Upload a photo from Settings, straight into the slideshow.

    Whatever the guest policy. Needs the write token when one is set.
    """
    return await _add_photo(runtime, file, pending=False)


@router.get("/api/photos/pending")
async def pending_photos(runtime: RuntimeDep) -> list[Photo]:
    """Uploaded photos waiting for approval."""
    return await asyncio.to_thread(runtime.photos.pending)


@router.post("/api/photos/{name}/approve")
async def approve_photo(name: str, runtime: RuntimeDep) -> Photo:
    """Approve an uploaded photo."""
    try:
        photo = await asyncio.to_thread(runtime.photos.approve, name)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="unknown photo") from exc
    runtime.resolve_cards()
    broadcast_view_change(runtime, "photos")
    _cut_out_subject(runtime, photo.name)
    return photo


@router.delete("/api/photos/{name}")
async def delete_photo(name: str, runtime: RuntimeDep) -> Response:
    """Delete a photo."""
    if not await asyncio.to_thread(runtime.photos.delete, name):
        raise HTTPException(status_code=404, detail="unknown photo")
    runtime.resolve_cards()
    broadcast_view_change(runtime, "photos")
    return Response(status_code=204)


@router.post("/api/photos/{name}/rotate")
async def rotate_photo(name: str, degrees: int, runtime: RuntimeDep) -> Photo:
    """Rotate a photo."""
    try:
        photo = await asyncio.to_thread(runtime.photos.rotate, name, degrees)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="unknown photo") from exc
    broadcast_view_change(runtime, "photos")
    return photo


@router.post("/api/photos/reorder")
async def reorder_photos(body: PhotoOrder, runtime: RuntimeDep) -> list[Photo]:
    """Put the photos in a new order."""
    photos = await asyncio.to_thread(runtime.photos.reorder, body.names)
    broadcast_view_change(runtime, "photos")
    return photos


@router.post("/api/photos/{name}/use-as-wallpaper", status_code=204)
async def photo_to_wallpaper(name: str, runtime: RuntimeDep) -> Response:
    """Use a photo as the wallpaper."""
    if not runtime.photos.original_path(name).is_file():
        raise HTTPException(status_code=404, detail="unknown photo")
    data = await asyncio.to_thread(runtime.photos.render, name)
    await asyncio.to_thread(runtime.wallpaper.set, data)
    broadcast_view_change(runtime, "wallpaper")
    return Response(status_code=204)


_PHOTO_CACHE_HEADERS = {"Cache-Control": "public, max-age=86400"}


@router.get("/api/photos/{name}")
async def get_photo(name: str, runtime: RuntimeDep) -> FileResponse:
    """A photo, full size."""
    path = runtime.photos.original_path(name)
    if not path.is_file():
        raise HTTPException(status_code=404, detail="unknown photo")
    return FileResponse(path, headers=_PHOTO_CACHE_HEADERS)


@router.get("/api/photos/{name}/display")
async def get_photo_display(name: str, runtime: RuntimeDep) -> FileResponse:
    """A photo, sized for the screen."""
    path = runtime.photos.display_path(name)
    if not path.is_file():
        raise HTTPException(status_code=404, detail="unknown photo")
    return FileResponse(path, headers=_PHOTO_CACHE_HEADERS)


@router.get("/api/photos/{name}/subject")
async def get_photo_subject(name: str, runtime: RuntimeDep) -> FileResponse:
    """A photo's subject, cut out."""
    path = runtime.photos.subject_path(name)
    if not path.is_file():
        raise HTTPException(status_code=404, detail="no subject cutout")
    return FileResponse(path, media_type="image/webp", headers=_PHOTO_CACHE_HEADERS)


@router.get("/api/photos/{name}/mask")
async def get_photo_mask(name: str, runtime: RuntimeDep) -> FileResponse:
    """A photo's subject mask."""
    path = await asyncio.to_thread(runtime.photos.mask, name)
    if path is None:
        raise HTTPException(status_code=404, detail="no subject cutout")
    return FileResponse(path, media_type="image/png", headers=_PHOTO_CACHE_HEADERS)


@router.get("/api/photos/{name}/motion")
async def get_photo_motion(name: str, runtime: RuntimeDep) -> FileResponse:
    """A photo's motion clip (MP4)."""
    path = runtime.photos.motion_path(name)
    if not path.is_file():
        raise HTTPException(status_code=404, detail="no motion clip")
    return FileResponse(path, media_type="video/mp4", headers=_PHOTO_CACHE_HEADERS)


@router.get("/api/photos/{name}/thumb")
async def get_photo_thumb(name: str, runtime: RuntimeDep) -> FileResponse:
    """A photo's thumbnail."""
    path = runtime.photos.thumb_path(name)
    if not path.is_file():
        raise HTTPException(status_code=404, detail="no thumbnail")
    return FileResponse(path, media_type="image/jpeg", headers=_PHOTO_CACHE_HEADERS)


@router.get("/api/wallpaper")
@router.head("/api/wallpaper", include_in_schema=False)
async def get_wallpaper(runtime: RuntimeDep) -> FileResponse:
    """The wallpaper image."""
    # FastAPI, unlike plain Starlette, doesn't add HEAD to a GET route
    # automatically — client.hasWallpaper() (and the new /settings page)
    # depend on HEAD to check for a wallpaper without fetching the image.
    path = runtime.wallpaper.path()
    if path is None:
        raise HTTPException(status_code=404, detail="no wallpaper set")
    return FileResponse(
        path,
        media_type=runtime.wallpaper.content_type(),
        headers={"Cache-Control": "no-cache"},
    )


@router.put("/api/wallpaper", status_code=204)
async def set_wallpaper(runtime: RuntimeDep, file: Annotated[UploadFile, File()]) -> Response:
    """Upload a wallpaper image."""
    try:
        await asyncio.to_thread(runtime.wallpaper.set, await file.read())
    except ValueError as exc:
        raise HTTPException(status_code=415, detail=str(exc)) from exc
    broadcast_view_change(runtime, "wallpaper")
    return Response(status_code=204)


@router.delete("/api/wallpaper")
async def clear_wallpaper(runtime: RuntimeDep) -> Response:
    """Remove the wallpaper image."""
    if not await asyncio.to_thread(runtime.wallpaper.clear):
        raise HTTPException(status_code=404, detail="no wallpaper set")
    broadcast_view_change(runtime, "wallpaper")
    return Response(status_code=204)

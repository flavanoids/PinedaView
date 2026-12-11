# SPDX-License-Identifier: Apache-2.0
"""Full-screen takeovers (image search, recipes, movies) and their images."""

from __future__ import annotations

import logging

from fastapi import (
    APIRouter,
    HTTPException,
    Response,
)

from pinedaview.image_proxy import ImageFetchError, Size
from pinedaview.routes.deps import RuntimeDep
from pinedaview.takeover import (
    AlarmTakeover,
    CameraTakeover,
    GameTakeover,
    PictureCard,
    Takeover,
    TakeoverRequest,
    TakeoverUpdate,
)

logger = logging.getLogger(__name__)

router = APIRouter()


@router.get("/api/takeover")
async def get_takeover(runtime: RuntimeDep) -> Takeover | None:
    """The full-screen takeover on screen, if any."""
    return runtime.takeover.current()


@router.put("/api/takeover")
async def show_takeover(body: TakeoverRequest, runtime: RuntimeDep) -> Takeover:
    """Put a full-screen takeover on screen."""
    # A full-screen card (Antigua's recipe view) on the screens whose
    # pop-ups allow it (_popup_for); a new one replaces the old, and it
    # comes down by itself at expires_at.
    if isinstance(body.card, CameraTakeover):
        if body.card.camera not in runtime.settings.cameras.streams:
            raise HTTPException(status_code=422, detail="unknown camera")
        if (
            body.card.pip_camera is not None
            and body.card.pip_camera not in runtime.settings.cameras.streams
        ):
            raise HTTPException(status_code=422, detail="unknown pip camera")
    if isinstance(body.card, GameTakeover) and runtime.games.get(body.card.game) is None:
        raise HTTPException(status_code=422, detail="unknown game")
    return runtime.takeover.show(body.card, body.seconds)


@router.patch("/api/takeover")
async def update_takeover(body: TakeoverUpdate, runtime: RuntimeDep) -> Takeover | None:
    """Change the takeover on screen."""
    # What's being read moved on (a step, an ingredient). Changes only
    # the fields sent, never brings back a dismissed or expired card
    # (null then), and keeps the time left.
    return runtime.takeover.update(body)


@router.get(
    "/api/takeover/images/{image_id}",
    response_class=Response,
    responses={200: {"content": {"image/webp": {}}}, 404: {}},
)
async def takeover_image(image_id: str, runtime: RuntimeDep, size: Size = "full") -> Response:
    """A picture in the takeover on screen."""
    # An image search or recipe choices picture, fetched and shrunk by
    # this server (image_proxy) — only the pictures on the card that's
    # up, or one a camera has set aside, so this can't fetch anything else.
    up = runtime.takeover.current()
    cards = [up.card if up is not None else None, runtime.takeover.covering]
    card = next((c for c in cards if isinstance(c, PictureCard)), None)
    item = None
    if card is not None:
        item = next((i for i in card.images if i.id.upper() == image_id.upper()), None)
    if item is None:
        raise HTTPException(status_code=404, detail="no such picture on screen")
    try:
        data, media_type = await runtime.images.picture(item, size)
    except ImageFetchError as exc:
        # 404, not 502: the kiosk's nginx fails over to the standby on a
        # 502 (proxy_next_upstream), and the rest of the collage's
        # pictures would follow it there and miss.
        logger.info("image search %s (%s): %s", item.id, size, exc)
        raise HTTPException(status_code=404, detail="picture unavailable") from exc
    return Response(
        content=data, media_type=media_type, headers={"Cache-Control": "private, max-age=600"}
    )


@router.delete("/api/takeover", status_code=204)
async def clear_takeover(runtime: RuntimeDep) -> Response:
    """Take the takeover off the screen."""
    up = runtime.takeover.current()
    runtime.takeover.clear()
    # An alarm turned off on the screen or the phone stops Antigua
    # ringing it on the speaker too.
    if up is not None and isinstance(up.card, AlarmTakeover) and runtime.mqtt is not None:
        runtime.mqtt.publish("antigua/alarm_stop", {})
    return Response(status_code=204)

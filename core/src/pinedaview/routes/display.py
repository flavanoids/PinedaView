# SPDX-License-Identifier: Apache-2.0
"""The view and its event stream, the display's settings, cards and glance line."""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any, Literal

from fastapi import (
    APIRouter,
    HTTPException,
    Request,
    Response,
)
from fastapi.responses import (
    StreamingResponse,
)
from pydantic import BaseModel, Field

from pinedaview.cards.manifest import Setting, Slots
from pinedaview.household import (
    GlancePrefs,
)
from pinedaview.registry import (
    Display,
    Grid,
    GridItem,
    LayoutSnapshot,
)
from pinedaview.routes.deps import DisplayUpdate, RuntimeDep, broadcast_view_change, from_display
from pinedaview.themes import (
    custom_rev,
    find_theme,
)
from pinedaview.updates import (
    get_update_status,
)
from pinedaview.view import ViewModel, build_view_model

if TYPE_CHECKING:
    from collections.abc import AsyncGenerator

    from pinedaview.cards.manifest import CardManifest
    from pinedaview.runtime import Runtime
    from pinedaview.timers import Timer

logger = logging.getLogger(__name__)

router = APIRouter()


_HEARTBEAT_SECONDS = 15.0


class CardView(BaseModel):
    """A card the display can show."""

    id: str
    name: str
    description: str
    status: Literal["ready", "blocked"]
    reason: str | None
    provides: list[str]
    needs: list[str]
    slots: Slots
    settings: dict[str, Setting]
    tier_min: str
    has_provider: bool
    detail: bool


class CardSettings(BaseModel):
    """One card's settings."""

    values: dict[str, Any]


Shows = Literal["photo", "cameras", "cards", "mix"]


class ShowsRequest(BaseModel):
    """What the screen shows: a photo, cameras, cards or a mix."""

    shows: Shows


class ViewportUpdate(BaseModel):
    """The screen's size, as it reports it."""

    w: int = Field(ge=100, le=10000)
    h: int = Field(ge=100, le=10000)


class GridUpdate(BaseModel):
    """The layout of the cards on screen."""

    grid: Grid | None
    """The new hand-placed layout, or null to go back to the automatic one."""


def _tidy_words(words: list[str]) -> list[str]:
    """Trimmed, de-duplicated (case-blind), in the order given."""
    seen: set[str] = set()
    kept: list[str] = []
    for word in (w.strip() for w in words):
        if word and word.lower() not in seen:
            seen.add(word.lower())
            kept.append(word)
    return kept


async def _view_for(runtime: Runtime) -> ViewModel:
    return build_view_model(
        display=await runtime.devices.display(),
        settings=runtime.settings,
        stores=runtime.stores,
        state=runtime.state.current(),
        ready_cards=set(runtime.cards.ready_ids()),
        detail_cards={m.id for m in runtime.cards.all() if m.detail},
        wallpaper_rev=runtime.wallpaper.revision(),
        theme_rev=custom_rev(),
        timers=_on_screen(runtime.timers.list()),
        takeover=runtime.takeover.current(),
        card_settings=runtime.card_settings,
        household=runtime.household,
    )


_ALARM_HORIZON_S = 12 * 3600


def _on_screen(timers: list[Timer]) -> list[Timer]:
    """The timers the screens show.

    Every timer, and alarms and reminders due in the next 12 hours: a weekly
    one days off would just read "7:00 AM".
    """
    now = datetime.now(UTC)
    return [
        t
        for t in timers
        if t.kind == "timer" or (t.fires_at - now).total_seconds() <= _ALARM_HORIZON_S
    ]


def _card_view(runtime: Runtime, manifest: CardManifest) -> CardView:
    status = runtime.cards.status(manifest.id)
    return CardView(
        id=manifest.id,
        name=manifest.name,
        description=manifest.description,
        status="ready" if status.ready else "blocked",
        reason=status.reason,
        provides=manifest.provides,
        needs=manifest.needs,
        slots=manifest.slots,
        settings=manifest.settings,
        tier_min=manifest.tier.min,
        has_provider=manifest.provider is not None,
        detail=manifest.detail,
    )


def _sse(event: str, event_id: int, payload: BaseModel | dict[str, Any]) -> str:
    body = payload.model_dump_json() if isinstance(payload, BaseModel) else json.dumps(payload)
    return f"id: {event_id}\nevent: {event}\ndata: {body}\n\n"


async def _stream(runtime: Runtime, *, touch: bool) -> AsyncGenerator[str, None]:
    try:
        async for chunk in _stream_views(runtime):
            yield chunk
    finally:
        # last_seen is when the display was last on; a mirror doesn't count.
        if touch:
            with contextlib.suppress(Exception):
                await runtime.devices.touch()


async def _stream_views(runtime: Runtime) -> AsyncGenerator[str, None]:
    with runtime.broadcaster.subscription() as queue:
        first = await _view_for(runtime)
        # Most pushes (a provider re-polling the same forecast) rebuild an
        # identical view; skip those so the screen doesn't re-render and
        # rewrite its localStorage copy for nothing. generated_at always differs.
        last = first.model_dump_json(exclude={"generated_at"})
        yield _sse("view", 0, first)
        counter = 1
        cur_update = get_update_status(runtime.settings)
        if cur_update.state == "updating":
            yield _sse("update_status", counter, cur_update)
            counter += 1
        while True:
            try:
                event = await asyncio.wait_for(queue.get(), timeout=_HEARTBEAT_SECONDS)
            except TimeoutError:
                yield ": ping\n\n"
                continue
            if event.get("type") == "update_status":
                yield _sse("update_status", counter, event.get("status") or {})
                counter += 1
                continue
            if event.get("type") == "pair_code":
                yield _sse("pair_code", counter, {k: v for k, v in event.items() if k != "type"})
                counter += 1
                continue
            if event.get("type") == "voice_level":
                yield _sse("voice_level", counter, {k: v for k, v in event.items() if k != "type"})
                counter += 1
                continue
            view = await _view_for(runtime)
            same = view.model_dump_json(exclude={"generated_at"})
            if same == last:
                continue
            last = same
            yield _sse("view", counter, view)
            counter += 1


def _shows_grid(shows: Shows, *, tall: bool) -> Grid | None:
    """The hand-placed layout behind the Cameras and Mix choices.

    In the layout editor's two-units-a-cell grid, so it opens there as drawn.
    """
    if shows == "cameras":
        return Grid(cols=2, items=[GridItem(card="home-cams", x=0, y=0, w=2, h=2)])
    if shows != "mix":
        return None
    side = ["weather", "clock", "calendar"]
    if tall:  # the cameras across the top, three cards under them
        cams = GridItem(card="home-cams", x=0, y=0, w=6, h=4)
        rest = [GridItem(card=c, x=2 * i, y=4, w=2, h=2) for i, c in enumerate(side)]
        return Grid(cols=6, items=[cams, *rest])
    cams = GridItem(card="home-cams", x=0, y=0, w=4, h=6)
    rest = [GridItem(card=c, x=4, y=2 * i, w=2, h=2) for i, c in enumerate(side)]
    return Grid(cols=6, items=[cams, *rest])


async def _set_shows(runtime: Runtime, shows: Shows) -> Display:
    device = await runtime.devices.display()
    photo = shows == "photo"
    await runtime.devices.update_display(
        night_clock_hold=photo,
        night_clock_photo=photo or device.night_clock_photo,
        alternate=False,
    )
    tall = (device.viewport_h or 0) > (device.viewport_w or 0)
    if not photo:
        await runtime.devices.set_grid(_shows_grid(shows, tall=tall))
    broadcast_view_change(runtime, "device")
    return await runtime.devices.display()


@router.get("/api/cards")
async def list_cards(runtime: RuntimeDep) -> list[CardView]:
    """Every card and whether it is on."""
    return [_card_view(runtime, manifest) for manifest in runtime.cards.all()]


@router.get("/api/cards/{card_id}/settings")
async def get_card_settings(card_id: str, runtime: RuntimeDep) -> CardSettings:
    """A card's settings."""
    if runtime.cards.manifest(card_id) is None:
        raise HTTPException(status_code=404, detail="unknown card")
    return CardSettings(values=runtime.card_settings.get(card_id, {}))


@router.put("/api/cards/{card_id}/settings")
async def put_card_settings(card_id: str, body: CardSettings, runtime: RuntimeDep) -> CardSettings:
    """Change a card's settings."""
    manifest = runtime.cards.manifest(card_id)
    if manifest is None:
        raise HTTPException(status_code=404, detail="unknown card")
    allowed = set(manifest.settings)
    merged = {**runtime.card_settings.get(card_id, {}), **body.values}
    runtime.card_settings[card_id] = {k: v for k, v in merged.items() if k in allowed}
    runtime.save_card_settings()
    for key in manifest.provides:
        runtime.scheduler.refresh(key)
    broadcast_view_change(runtime, "card-settings")
    return CardSettings(values=runtime.card_settings[card_id])


@router.get("/api/view")
async def get_view(request: Request, runtime: RuntimeDep, *, touch: bool = True) -> ViewModel:
    """Everything the screen draws, as one view model."""
    # touch=false: the phone menu looking, which isn't the screen being on.
    view = await _view_for(runtime)
    if touch and from_display(runtime, request):
        await runtime.devices.touch()
    return view


@router.get("/api/stream")
async def stream(request: Request, runtime: RuntimeDep) -> StreamingResponse:
    """Server-sent events: the view whenever it changes."""
    return StreamingResponse(
        _stream(runtime, touch=from_display(runtime, request)),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.get("/api/display")
async def get_display(runtime: RuntimeDep) -> Display:
    """The display's settings."""
    return await runtime.devices.display()


@router.patch("/api/display")
async def update_display(body: DisplayUpdate, runtime: RuntimeDep) -> Display:
    """Change the display's settings."""
    night = body.night_theme
    if night not in (None, "", "off") and find_theme(night) is None:
        raise HTTPException(status_code=400, detail=f"unknown theme: {night}")
    if body.hide_words is not None:
        body.hide_words = _tidy_words(body.hide_words)
    unknown = [c for c in body.circle_stack or [] if runtime.cards.manifest(c) is None]
    if unknown:
        raise HTTPException(status_code=422, detail=f"unknown card: {unknown[0]}")
    updated = await runtime.devices.update_display(**body.model_dump(exclude_none=True))
    broadcast_view_change(runtime, "display")
    return updated


@router.put("/api/display/shows")
async def set_shows(body: ShowsRequest, runtime: RuntimeDep) -> Display:
    """Choose what the screen shows."""
    return await _set_shows(runtime, body.shows)


@router.post("/api/display/awake", status_code=204)
async def display_awake(runtime: RuntimeDep) -> Response:
    """A screen reports it is showing its dashboard.

    A peek past the held clock, Settings, or no clock at all; it says so every
    30 s while it does. Card-only
    feeds keep their own pace meanwhile, and any that idled under the
    clock poll now (DECISIONS 0054). From any screen: a phone mirroring
    the dashboard wants fresh cards too.
    """
    runtime.note_awake()
    return Response(status_code=204)


@router.put("/api/display/viewport", status_code=204)
async def set_viewport(body: ViewportUpdate, request: Request, runtime: RuntimeDep) -> Response:
    """Record the screen's size."""
    # The display reports its size on load and when turned (a mirror's
    # size isn't the display's). Turned while on Mix, the layout turns with it.
    if not from_display(runtime, request):
        return Response(status_code=204)
    device = await runtime.devices.display()
    if (device.viewport_w, device.viewport_h) == (body.w, body.h):
        return Response(status_code=204)
    await runtime.devices.update_display(viewport_w=body.w, viewport_h=body.h)
    was_tall = (device.viewport_h or 0) > (device.viewport_w or 0)
    tall = body.h > body.w
    if tall != was_tall and device.grid == _shows_grid("mix", tall=was_tall):
        await runtime.devices.set_grid(_shows_grid("mix", tall=tall))
        broadcast_view_change(runtime, "device")
    return Response(status_code=204)


@router.put("/api/display/grid")
async def set_display_grid(body: GridUpdate, runtime: RuntimeDep) -> Display:
    """Save the card layout."""
    if body.grid is not None:
        unknown = [i.card for i in body.grid.items if runtime.cards.manifest(i.card) is None]
        if unknown:
            raise HTTPException(status_code=422, detail=f"unknown card: {unknown[0]}")
    await runtime.devices.set_grid(body.grid)
    broadcast_view_change(runtime, "device")
    return await runtime.devices.display()


@router.get("/api/display/grid/history")
async def display_grid_history(runtime: RuntimeDep) -> list[LayoutSnapshot]:
    """Earlier card layouts."""
    return await runtime.devices.layout_history()


@router.get("/api/glance")
async def glance_prefs(runtime: RuntimeDep) -> GlancePrefs:
    """The glance line's settings."""
    return runtime.household.glance


@router.put("/api/glance")
async def set_glance_prefs(body: GlancePrefs, runtime: RuntimeDep) -> GlancePrefs:
    """Change the glance line's settings."""
    runtime.household = runtime.household.model_copy(update={"glance": body})
    runtime.save_household()
    runtime.glance.poke()
    return body

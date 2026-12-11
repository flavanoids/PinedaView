# SPDX-License-Identifier: Apache-2.0
"""What the route modules share: the runtime dependency and the view helpers."""

from __future__ import annotations

import logging
import re
from datetime import UTC, datetime
from typing import Annotated, Any, Literal

from fastapi import (
    Depends,
    HTTPException,
    Request,
)
from pydantic import BaseModel, Field

from pinedaview import alarms
from pinedaview.alarms import AntiguaError
from pinedaview.now_showing import (
    ScreenLook,
)
from pinedaview.registry import (
    CircleStack,
    Pace,
    PhotoClock,
    PhotoFit,
    PhotoOrderSetting,
)
from pinedaview.runtime import Runtime
from pinedaview.themes import (
    FontSetting,
)

logger = logging.getLogger(__name__)


HHMM = Annotated[str, Field(pattern=r"^([01]\d|2[0-3]):[0-5]\d$")]


OptionalHHMM = Annotated[str, Field(pattern=r"^(([01]\d|2[0-3]):[0-5]\d)?$")]


HexColour = Annotated[str, Field(pattern=r"^(#[0-9a-fA-F]{6})?$")]


ClockTint = Annotated[str, Field(pattern=r"^(auto|#[0-9a-fA-F]{6})?$")]


# Mirrors FACES in web/src/lib/clockface.svelte.ts; "" clears the push.
ClockFaceSetting = Literal[
    "",
    "stack",
    "words",
    "poster",
    "flip",
    "seg",
    "analog",
    "contour",
    "bulge",
    "qlock",
]


class DisplayUpdate(BaseModel):
    """Any of the display's settings (registry.update_display).

    None leaves a field alone; an empty string puts it back to its default.
    """

    name: str | None = None
    tier: str | None = None
    card_stack: list[str] | None = None
    layout: str | None = None
    locked: bool | None = None
    brightness: float | None = Field(default=None, ge=0.1, le=1.0)
    blackout_start: OptionalHHMM | None = None
    blackout_end: OptionalHHMM | None = None
    hero_card: str | None = None
    cards_off: list[str] | None = None
    night_clock: bool | None = None
    night_clock_hold: bool | None = None
    alternate: bool | None = None
    night_clock_font: FontSetting | None = None
    """The night clock's typeface, or "" for its own."""
    night_clock_color: HexColour | None = None
    """The night clock's colour, or "" for its own."""
    night_clock_photo: bool | None = None
    night_clock_tint: ClockTint | None = None
    """The Photo Clock's glass tint: #rrggbb, "auto", or "" for clear."""
    photo_clock: PhotoClock | None = None
    """The Photo Clock's font, size and glass, all at once."""
    night_weeknight_start: HHMM | None = None
    night_weekend_start: HHMM | None = None
    night_end: HHMM | None = None
    night_weekend_end: OptionalHHMM | None = None
    """When the dashboard comes back at the weekend, or "" for night_end."""
    peek_s: int | None = Field(default=None, ge=10, le=600)
    dim_start: OptionalHHMM | None = None
    dim_end: OptionalHHMM | None = None
    dim_level: float | None = Field(default=None, ge=0.1, le=1.0)
    shape: Literal["rect", "circle"] | None = None
    circle_stack: CircleStack | None = None
    """The round face's cards in slot order, or [] for the default."""
    frame_inset: int | None = Field(default=None, ge=0, le=20)
    dynamic_shuffle: bool | None = None
    shuffle_hold_s: int | None = Field(default=None, ge=5, le=300)
    ambient_cycle_m: int | None = Field(default=None, ge=1, le=120)
    theme: str | None = None
    clock_face: ClockFaceSetting | None = None
    """One of the SPA's clock faces, or "" to stop pushing one."""
    animated_background: bool | None = None
    font: FontSetting | None = None
    """The typeface for everything but the clock, or "" for the theme's own."""
    pace: Pace | None = None
    photo_hold_s: int | None = Field(default=None, ge=5, le=3600)
    photo_order: PhotoOrderSetting | None = None
    photo_fit: PhotoFit | None = None
    night_theme: str | None = None
    """A theme name, "off" to keep the day theme, or "" for the theme's own."""
    accent: HexColour | None = None
    wallpaper_everywhere: bool | None = None
    hide_words: list[Annotated[str, Field(min_length=1, max_length=60)]] | None = Field(
        default=None, max_length=50
    )


class ShownPhoto(BaseModel):
    """The photo on screen."""

    name: str
    since: datetime
    taken_local: str | None
    """The camera's own clock (EXIF), as naive ISO local time — no zone is
    known, so don't convert it. None when the photo has no EXIF date."""


class ShownQuote(BaseModel):
    """The quote on screen."""

    text: str
    author: str | None
    year: int | None
    since: datetime


class DailyPhrase(BaseModel):
    """The day's phrase in another language."""

    english: str
    spanish: str | None
    pron: str | None
    note: str | None


class NowShowingView(BaseModel):
    """What the screen says it is showing."""

    photo: ShownPhoto | None
    quote: ShownQuote | None
    phrase: DailyPhrase | None
    look: ScreenLook | None = None
    """How the named screen draws itself (its own clock face, Pi mode, text
    scale), when it has said; None without a device_id."""


def get_runtime(request: Request) -> Runtime:
    """The app's runtime, for route handlers."""
    runtime: Runtime = request.app.state.runtime
    return runtime


RuntimeDep = Annotated[Runtime, Depends(get_runtime)]


def from_display(runtime: Runtime, request: Request) -> bool:
    """Whether ``request`` comes from the display itself.

    Not a phone or a browser mirroring it: ``[control] screen_addresses``, else
    ``host``; with neither, anyone is.
    """
    control = runtime.settings.control
    allowed = set(control.screen_addresses) or ({control.host} if control.host else set())
    return not allowed or (request.client is not None and request.client.host in allowed)


SHOWN = "display"


def now_showing_view(runtime: Runtime) -> NowShowingView:
    """What the screen last reported showing, with the day's content."""
    daily = runtime.stores.get("dailyContent")
    snap = daily.snapshot() if daily is not None else None
    content: dict[str, Any] = snap.value if snap is not None else {}

    photo = None
    if shown := runtime.now_showing.get("photo", SHOWN):
        meta = next((p for p in runtime.photos.all() if p.name == shown.item), None)
        taken = meta.taken_at if meta is not None else None
        photo = ShownPhoto(
            name=shown.item,
            since=shown.since,
            # _extract_taken_at stamps the camera's naive local time as UTC,
            # so reading it back as UTC recovers the camera's wall clock.
            taken_local=(
                datetime.fromtimestamp(taken, UTC).replace(tzinfo=None).isoformat()
                if taken is not None
                else None
            ),
        )

    quote = None
    if shown := runtime.now_showing.get("quote", SHOWN):
        known: dict[str, Any] = next(
            (q for q in content.get("affirmations", []) if q.get("text") == shown.item), {}
        )
        quote = ShownQuote(
            text=shown.item, author=known.get("author"), year=known.get("year"), since=shown.since
        )

    phrase = None
    # A retired phrase card isn't on any screen, so it isn't "showing".
    if "phrase" not in runtime.settings.disabled_cards and (word := content.get("word")):
        es: dict[str, Any] = next(
            (lang for lang in word.get("languages", []) if lang.get("code") == "es"), {}
        )
        phrase = DailyPhrase(
            english=word.get("english", ""),
            spanish=es.get("text"),
            pron=es.get("pron"),
            note=word.get("note"),
        )
    return NowShowingView(
        photo=photo, quote=quote, phrase=phrase, look=runtime.now_showing.look(SHOWN)
    )


def broadcast_view_change(runtime: Runtime, reason: str) -> None:
    """Tell every connected screen to fetch the view again."""
    runtime.broadcaster.publish({"type": "config", "reason": reason})


def existing_calendar_selection(runtime: Runtime) -> dict[str, bool]:
    """Which calendars are already chosen, by calendar id."""
    sources = runtime.card_settings.get("calendar", {}).get("sources", [])
    return {
        s["calendarId"]: bool(s.get("selected"))
        for s in sources
        if isinstance(s, dict) and s.get("calendarId")
    }


# Alarms and reminders, and the recipe box, kept by Antigua (see
# pinedaview.alarms and pinedaview.recipes).
async def antigua(
    runtime: Runtime, method: str, path: str, body: dict[str, object] | None = None
) -> dict[str, Any]:
    """Call Antigua's alarms or recipes API (main, then backup); 404 for other paths."""
    if not re.fullmatch(r"/alarms(/[A-Za-z0-9]+)?|/recipes(/[0-9a-f]{10}/(favorite|show))?", path):
        raise HTTPException(status_code=404, detail="no such alarm or recipe")
    try:
        antigua = runtime.settings.antigua
        answer: dict[str, Any] = await alarms.call_any(
            runtime.http, [antigua.url, antigua.fallback_url], method, path, body
        )
    except AntiguaError as exc:
        raise HTTPException(status_code=exc.status, detail=exc.detail) from exc
    return answer

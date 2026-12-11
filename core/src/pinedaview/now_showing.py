# SPDX-License-Identifier: Apache-2.0
"""What each screen is showing right now, as reported by the screen itself.

The photo slideshow and the quote rotation run client-side, so only the
browser knows which photo or quote is up. The cards report each change here
(``POST /api/now-showing``) and a voice assistant asks (``GET``) to answer
"when was this photo taken?" or "who said that?". Held in memory only — a
restart forgets it until the next swap, at most one dwell later.
"""

from __future__ import annotations

from collections import deque
from datetime import UTC, datetime
from typing import Literal

from pydantic import BaseModel, Field

ShownCard = Literal["photo", "quote"]


class ShownItem(BaseModel):
    item: str
    since: datetime


class NowShowingReport(BaseModel):
    device_id: str
    card: ShownCard
    item: str


class ScreenLook(BaseModel):
    """The bits of a screen's look that live in its own browser (launch-URL
    flags and localStorage), reported so the phone menu's live miniature can
    draw it the same way."""

    clock_face: str = Field(max_length=24)
    pi: bool
    scale: float = Field(gt=0, le=4)


class ScreenLookReport(ScreenLook):
    device_id: str


class MotionReport(BaseModel):
    """How one of a screen's animations ran, frame by frame (the Photo
    Clock's minute melt, the music display's clips), so its smoothness on
    the kiosk can be checked without a debugger attached to the browser.
    What a screen sends, and when, is web/src/lib/diagnostics.ts; reading
    them is docs/DEBUGGING.md."""

    device_id: str = Field(max_length=64)
    what: str = Field(max_length=32)
    frames: int = Field(ge=0, le=100_000)
    ms: float = Field(ge=0, le=600_000)
    fps: float = Field(ge=0, le=1000)
    p50: float = Field(ge=0, le=600_000)
    p95: float = Field(ge=0, le=600_000)
    worst: float = Field(ge=0, le=600_000)
    anomaly: bool = False
    """Something went wrong (a slow melt, clips dropping frames): logged at
    INFO. The rest is logged at DEBUG only, and kept here either way."""
    detail: str = Field(default="", max_length=200)


class MotionSample(MotionReport):
    at: datetime


MOTION_KEEP = 200


class NowShowingStore:
    def __init__(self) -> None:
        self._by_device: dict[str, dict[str, ShownItem]] = {}
        self._looks: dict[str, ScreenLook] = {}
        self._motion: deque[MotionSample] = deque(maxlen=MOTION_KEEP)

    def report_motion(self, report: MotionReport) -> MotionSample:
        sample = MotionSample(**report.model_dump(), at=datetime.now(UTC))
        self._motion.append(sample)
        return sample

    def motion(self, device_id: str | None = None) -> list[MotionSample]:
        """The latest reports, newest last; one screen's with ``device_id``."""
        return [m for m in self._motion if device_id is None or m.device_id == device_id]

    def report_look(self, device_id: str, look: ScreenLook) -> None:
        self._looks[device_id] = look

    def look(self, device_id: str | None) -> ScreenLook | None:
        return self._looks.get(device_id) if device_id is not None else None

    def report(self, device_id: str, card: ShownCard, item: str) -> None:
        shown = ShownItem(item=item, since=datetime.now(UTC))
        self._by_device.setdefault(device_id, {})[card] = shown

    def get(self, card: ShownCard, device_id: str | None = None) -> ShownItem | None:
        """The item on ``device_id``, or — with no device named — the most
        recent report from any screen."""
        if device_id is not None:
            return self._by_device.get(device_id, {}).get(card)
        reports = [cards[card] for cards in self._by_device.values() if card in cards]
        return max(reports, key=lambda s: s.since, default=None)

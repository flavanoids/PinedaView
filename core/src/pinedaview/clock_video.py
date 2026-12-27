# SPDX-License-Identifier: Apache-2.0
"""The Photo Clock as video, for a kiosk too small to draw it moving.

``clock-render/`` (its own service, on a box with a GPU) draws each coming
minute into ``[clock_video] dir``; this passes the display's layout to it and
serves what it lists. Nothing here is needed for the clock itself: whenever a
minute isn't there, the display draws the clock live. See docs/CLOCK_VIDEO.md.
"""

from __future__ import annotations

import hashlib
import json
import re
import time
from typing import TYPE_CHECKING, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

if TYPE_CHECKING:
    from pathlib import Path

_JOB = re.compile(r"^[0-9a-f]{16}$")


class ClockVideoSpec(BaseModel):
    """How a display's Photo Clock is laid out, in its own px."""

    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    width: float = Field(ge=320, le=7680)
    height: float = Field(ge=320, le=7680)
    family: str = Field(min_length=1, max_length=200, pattern=r"^[\w\s\"',.-]+$")
    """The figures' font-family."""
    weight: int = Field(ge=1, le=1000)
    size: float = Field(gt=10, le=2000)
    spacing: float = Field(ge=-200, le=200)
    line_height: float = Field(gt=10, le=3000)
    top: float = Field(ge=-500, le=3000)
    """The top of the figures' line."""
    fx: float = Field(ge=0, le=1000)
    fy: float = Field(ge=0, le=1000)
    """What a picture frame hides at each side, and top and bottom."""
    glass: Literal["liquid", "frosted", "crystal", "holly", "cane", "ice"]
    opacity: float = Field(ge=0, le=1)
    tint: str | None = Field(default=None, pattern=r"^(auto|#[0-9a-fA-F]{6})$")
    depth: bool
    """The time stands behind the photo's subject."""
    transition: Literal["swipe", "fade"]
    hour24: bool


class ClockVideoTurn(BaseModel):
    """A photo's turn in a minute."""

    at: int
    """When it comes on, Unix seconds."""
    name: str


class ClockVideoMinute(BaseModel):
    """A minute of the clock, ready to play."""

    minute: int
    """Unix time in minutes."""
    pieces: list[int]
    """Byte offsets in its file: the header is before the first, and each
    piece runs to the next."""
    turns: list[ClockVideoTurn]


class ClockVideoStatus(BaseModel):
    """What there is to play."""

    enabled: bool
    """``[clock_video] dir`` is set, and something is drawing into it."""
    job: str
    """This layout's folder of minutes."""
    piece_s: int = 2
    minutes: list[ClockVideoMinute] = []


class ClockVideoScreen(BaseModel):
    """The layout to draw, for clock-render."""

    job: str
    spec: ClockVideoSpec
    seen_s: float
    """How long ago the display last asked."""


class _Index(BaseModel):
    job: str
    piece_s: int = 2
    minutes: list[ClockVideoMinute]


class ClockVideo:
    """The layout asked for, and the minutes drawn of it."""

    def __init__(self, directory: Path | None) -> None:
        """Serve what's drawn into ``directory``; without one, nothing."""
        self._dir = directory
        self._spec: ClockVideoSpec | None = None
        self._asked = 0.0

    def ask(self, spec: ClockVideoSpec, photos: set[str]) -> ClockVideoStatus:
        """A display wants this clock: what's ready of it.

        Only minutes whose photos are all still in the library (``photos``),
        so one that's been taken down isn't shown again.
        """
        self._spec, self._asked = spec, time.monotonic()
        job = self.job(spec)
        index = self._index()
        if index is None:
            return ClockVideoStatus(enabled=False, job=job)
        minutes = index.minutes if index.job == job else []
        return ClockVideoStatus(
            enabled=True,
            job=job,
            piece_s=index.piece_s,
            minutes=[m for m in minutes if all(t.name in photos for t in m.turns)],
        )

    def screen(self) -> ClockVideoScreen | None:
        """What to draw, if a display has asked since this server started."""
        if self._spec is None:
            return None
        return ClockVideoScreen(
            job=self.job(self._spec),
            spec=self._spec,
            seen_s=round(time.monotonic() - self._asked, 1),
        )

    @staticmethod
    def job(spec: ClockVideoSpec) -> str:
        """A name for this layout: any change makes another."""
        said = json.dumps(spec.model_dump(), sort_keys=True)
        return hashlib.sha256(said.encode()).hexdigest()[:16]

    def file(self, job: str, minute: int) -> Path | None:
        """A drawn minute, or None."""
        if self._dir is None or not _JOB.match(job):
            return None
        path = self._dir / job / f"{minute}.mp4"
        return path if path.is_file() else None

    def _index(self) -> _Index | None:
        if self._dir is None:
            return None
        try:
            return _Index.model_validate_json((self._dir / "index.json").read_text())
        except (OSError, ValidationError):
            return None

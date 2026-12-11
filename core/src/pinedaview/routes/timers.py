# SPDX-License-Identifier: Apache-2.0
"""Timers, Antigua's alarms and the countdowns."""

from __future__ import annotations

import logging
import secrets
from datetime import datetime
from typing import TYPE_CHECKING, Literal

from fastapi import (
    APIRouter,
    HTTPException,
    Response,
)
from pydantic import BaseModel, Field

from pinedaview.alarms import Alarm, AlarmRequest, AlarmSwitch
from pinedaview.glance import days_until
from pinedaview.household import (
    Countdown,
)
from pinedaview.routes.deps import RuntimeDep, antigua
from pinedaview.timers import SyncedTimer, Timer

if TYPE_CHECKING:
    from pinedaview.runtime import Runtime

logger = logging.getLogger(__name__)

router = APIRouter()


class TimerRequest(BaseModel):
    """A timer to start."""

    seconds: float = Field(gt=0)
    label: str = "Timer"
    kind: Literal["timer", "alarm"] = "timer"
    name: str | None = Field(default=None, max_length=60)


class TimerSync(BaseModel):
    """A voice assistant's running timers."""

    timers: list[SyncedTimer]


class CountdownIn(BaseModel):
    """A countdown to add."""

    name: str = Field(min_length=1, max_length=40)
    date: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}$")
    yearly: bool = False
    lead_days: int = Field(7, ge=0, le=60)


class CountdownPatch(BaseModel):
    """Changes to a countdown."""

    name: str | None = Field(default=None, min_length=1, max_length=40)
    date: str | None = Field(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$")
    yearly: bool | None = None
    lead_days: int | None = Field(default=None, ge=0, le=60)


class CountdownView(Countdown):
    """A countdown and the days left."""

    days: int | None = None
    """Days until the next time it comes round (0 today); None once it's past."""


@router.get("/api/timers")
async def list_timers(runtime: RuntimeDep) -> list[Timer]:
    """The running timers."""
    return runtime.timers.list()


@router.post("/api/timers", status_code=201)
async def add_timer(body: TimerRequest, runtime: RuntimeDep) -> Timer:
    """Start a timer."""
    return runtime.timers.add(body.seconds, body.label, body.kind, body.name)


@router.put("/api/timers/sync/{source}", status_code=204)
async def sync_timers(source: str, body: TimerSync, runtime: RuntimeDep) -> Response:
    """Replace a voice assistant's timers with its current list."""
    # A voice assistant mirrors its own timers here (see TimerService.sync).
    if not source.replace("-", "").replace("_", "").isalnum():
        raise HTTPException(status_code=400, detail="bad source name")
    runtime.timers.sync(source, body.timers)
    return Response(status_code=204)


@router.get("/api/alarms")
async def list_alarms(runtime: RuntimeDep) -> list[Alarm]:
    """Antigua's alarms and reminders."""
    rows = (await antigua(runtime, "GET", "/alarms"))["alarms"]
    return [Alarm.model_validate(r) for r in rows]


@router.post("/api/alarms", status_code=201)
async def set_alarm(body: AlarmRequest, runtime: RuntimeDep) -> Alarm:
    """Set an alarm through Antigua."""
    row = await antigua(runtime, "POST", "/alarms", body.model_dump(exclude_none=True))
    return Alarm.model_validate(row)


@router.patch("/api/alarms/{alarm_id}")
async def switch_alarm(alarm_id: str, body: AlarmSwitch, runtime: RuntimeDep) -> Alarm:
    """Turn an alarm on or off."""
    row = await antigua(runtime, "PATCH", f"/alarms/{alarm_id}", body.model_dump())
    return Alarm.model_validate(row)


@router.delete("/api/alarms/{alarm_id}", status_code=204)
async def delete_alarm(alarm_id: str, runtime: RuntimeDep) -> Response:
    """Delete an alarm."""
    await antigua(runtime, "DELETE", f"/alarms/{alarm_id}")
    return Response(status_code=204)


def _countdown_view(cd: Countdown) -> CountdownView:
    days = days_until(cd, datetime.now().astimezone().date())
    return CountdownView(**cd.model_dump(), days=days)


def _save_countdowns(runtime: Runtime, countdowns: list[Countdown]) -> None:
    runtime.household = runtime.household.model_copy(update={"countdowns": countdowns})
    runtime.save_household()
    runtime.glance.poke()


@router.get("/api/countdowns")
async def list_countdowns(runtime: RuntimeDep) -> list[CountdownView]:
    """The countdowns."""
    views = [_countdown_view(cd) for cd in runtime.household.countdowns]
    return sorted(views, key=lambda v: (v.days is None, v.days or 0, v.name.lower()))


@router.post("/api/countdowns", status_code=201)
async def add_countdown(body: CountdownIn, runtime: RuntimeDep) -> CountdownView:
    """Add a countdown."""
    cd = Countdown(id=secrets.token_hex(4), **body.model_dump())
    _save_countdowns(runtime, [*runtime.household.countdowns, cd])
    return _countdown_view(cd)


@router.patch("/api/countdowns/{countdown_id}")
async def edit_countdown(
    countdown_id: str, body: CountdownPatch, runtime: RuntimeDep
) -> CountdownView:
    """Change a countdown."""
    found = next((c for c in runtime.household.countdowns if c.id == countdown_id), None)
    if found is None:
        raise HTTPException(status_code=404, detail="no such countdown")
    edited = Countdown.model_validate(
        {**found.model_dump(), **body.model_dump(exclude_unset=True, exclude_none=True)}
    )
    _save_countdowns(
        runtime,
        [edited if c.id == countdown_id else c for c in runtime.household.countdowns],
    )
    return _countdown_view(edited)


@router.delete("/api/countdowns/{countdown_id}", status_code=204)
async def delete_countdown(countdown_id: str, runtime: RuntimeDep) -> Response:
    """Delete a countdown."""
    kept = [c for c in runtime.household.countdowns if c.id != countdown_id]
    if len(kept) == len(runtime.household.countdowns):
        raise HTTPException(status_code=404, detail="no such countdown")
    _save_countdowns(runtime, kept)
    return Response(status_code=204)


@router.delete("/api/timers/{timer_id}")
async def cancel_timer(timer_id: str, runtime: RuntimeDep) -> Response:
    """Cancel a timer."""
    if not runtime.timers.cancel(timer_id):
        raise HTTPException(status_code=404, detail="unknown timer")
    return Response(status_code=204)

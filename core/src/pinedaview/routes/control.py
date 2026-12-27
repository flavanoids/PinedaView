# SPDX-License-Identifier: Apache-2.0
"""Phone control of the screen: state, snapshot, restarts and rotation (PIN-gated)."""

from __future__ import annotations

import asyncio
import logging
import time
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Literal

from fastapi import (
    APIRouter,
    HTTPException,
    Request,
    Response,
)
from pydantic import BaseModel

from pinedaview.control import (
    ControlError,
    PinGate,
    restart_display,
    restart_system,
    rotate,
    rotation,
    snapshot,
)
from pinedaview.routes.deps import RuntimeDep, broadcast_view_change
from pinedaview.state import DisplayState
from pinedaview.updates import (
    UpdateStatus,
    run_update,
)

if TYPE_CHECKING:
    from pinedaview.runtime import Runtime

logger = logging.getLogger(__name__)

router = APIRouter()


class RotationBody(BaseModel):
    """The kiosk screen's direction.

    "normal", or the picture turned 90, 180 or 270 degrees (wlr-randr's names).
    """

    rotation: Literal["normal", "90", "180", "270"]


class StateRequest(BaseModel):
    """Playback and forced-card state for the screen."""

    playing: bool | None = None
    forced: DisplayState | None = None


@router.post("/api/control/state")
async def set_state(body: StateRequest, runtime: RuntimeDep) -> Response:
    """Pause, play or pin a card on the screen."""
    if body.playing is not None:
        runtime.state.playing = body.playing
    runtime.state.forced = body.forced
    broadcast_view_change(runtime, "state")
    return Response(status_code=204)


SNAPSHOT_TTL_S = 5.0


@dataclass
class _ControlState:
    """One app's PIN gate and last snapshot.

    One capture serves every phone looking within SNAPSHOT_TTL_S, and the
    lock keeps phones that ask at once from each running grim on the Pi.
    """

    pin_gate: PinGate = field(default_factory=PinGate)
    snapshot_lock: asyncio.Lock = field(default_factory=asyncio.Lock)
    snapshot_at: float = 0.0
    snapshot_jpeg: bytes | None = None


def _control_state(request: Request) -> _ControlState:
    """This app's control state, made on first use."""
    state: _ControlState | None = getattr(request.app.state, "control", None)
    if state is None:
        state = request.app.state.control = _ControlState()
    return state


def _require_pin(runtime: Runtime, request: Request) -> None:
    # The phone menu sends the PIN typed on its keypad; a wrong one is a
    # 403 the page can shake at, a lockout a 429 it can explain.
    pin_gate = _control_state(request).pin_gate
    if pin_gate.locked_for():
        raise HTTPException(status_code=429, detail="too many wrong PINs")
    if not pin_gate.check(runtime.settings.control.pin, request.headers.get("x-control-pin")):
        raise HTTPException(status_code=403, detail="wrong PIN")


@router.get("/api/control")
async def control_info(runtime: RuntimeDep) -> dict[str, bool]:
    """What the phone menu can control here: PIN, live snapshot."""
    return {
        "pin_required": runtime.settings.control.pin is not None,
        # Only the kiosk has a live snapshot (/api/control/snapshot).
        "snapshot": bool(runtime.settings.control.host and runtime.settings.control.screen),
    }


@router.get("/api/control/snapshot")
async def control_snapshot(runtime: RuntimeDep, request: Request) -> Response:
    """A small JPEG of what the kiosk shows right now."""
    # The phone menu's mini screen: what the kiosk really shows, as a
    # small JPEG. Not a live dashboard in an iframe — that drew the whole
    # 2048x1280 screen at the phone's 3x and crashed iOS Safari.
    state = _control_state(request)
    async with state.snapshot_lock:
        stale = time.monotonic() - state.snapshot_at > SNAPSHOT_TTL_S
        if state.snapshot_jpeg is None or stale:
            try:
                state.snapshot_jpeg = await asyncio.to_thread(snapshot, runtime.settings.control)
            except ControlError as exc:
                raise HTTPException(status_code=503, detail=str(exc)) from exc
            state.snapshot_at = time.monotonic()
    return Response(
        state.snapshot_jpeg, media_type="image/jpeg", headers={"Cache-Control": "no-store"}
    )


@router.post("/api/control/restart-display", status_code=202)
async def control_restart_display(runtime: RuntimeDep, request: Request) -> Response:
    """Restart the kiosk's browser (PIN required)."""
    _require_pin(runtime, request)
    # Restarts pineda-kiosk.service (cage + Chromium) on the kiosk
    # device — locally, or over SSH per [control].host — never this
    # server's own host if that differs. Needs the polkit rule in
    # packaging/server/pineda-restart.rules installed on the kiosk device.
    try:
        await asyncio.to_thread(restart_display, runtime.settings.control)
    except ControlError as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc
    return Response(status_code=202)


@router.post("/api/control/restart-system", status_code=202)
async def control_restart_system(runtime: RuntimeDep, request: Request) -> Response:
    """Reboot the kiosk (PIN required)."""
    _require_pin(runtime, request)
    try:
        await asyncio.to_thread(restart_system, runtime.settings.control)
    except ControlError as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc
    return Response(status_code=202)


@router.post("/api/control/update", status_code=202)
async def control_update(runtime: RuntimeDep, request: Request) -> UpdateStatus:
    """Install the latest version now (PIN required)."""
    _require_pin(runtime, request)
    status = await run_update(runtime.settings, check_only=False)
    runtime.broadcaster.publish({"type": "update_status", "status": status.model_dump()})
    return status


# Which way the kiosk's screen is turned. No PIN: it's as harmless as a
# theme, and the voice assistant turns it too.
@router.get("/api/control/rotation")
async def control_rotation(runtime: RuntimeDep) -> RotationBody:
    """The kiosk screen's rotation."""
    try:
        turn = await asyncio.to_thread(rotation, runtime.settings.control)
    except ControlError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    return RotationBody.model_validate({"rotation": turn})


@router.put("/api/control/rotation")
async def control_rotate(body: RotationBody, runtime: RuntimeDep) -> RotationBody:
    """Turn the kiosk screen."""
    try:
        await asyncio.to_thread(rotate, runtime.settings.control, body.rotation)
    except ControlError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    return body

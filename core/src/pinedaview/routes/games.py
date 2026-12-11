# SPDX-License-Identifier: Apache-2.0
"""The NES games: cores, ROMs and saved states."""

from __future__ import annotations

import logging

from fastapi import (
    APIRouter,
    HTTPException,
    Request,
    Response,
)
from fastapi.responses import (
    FileResponse,
)

from pinedaview.games import MAX_STATE_BYTES, GameInfo
from pinedaview.routes.deps import RuntimeDep

logger = logging.getLogger(__name__)

router = APIRouter()


# Games (pinedaview.games): the ROMs, the emulator core and each game's
# save state, for the screen that's playing. 404, never 502, for a file
# that isn't there: the kiosk's nginx fails over to the standby on a 502.
@router.get("/api/games")
async def list_games(runtime: RuntimeDep) -> list[GameInfo]:
    """The games on this display."""
    return runtime.games.all()


@router.get(
    "/api/games/core/{name}",
    response_class=FileResponse,
    responses={200: {"content": {"application/wasm": {}, "text/javascript": {}}}, 404: {}},
)
async def game_core(name: str, runtime: RuntimeDep) -> FileResponse:
    """An emulator core file."""
    path = runtime.games.core_file(name)
    if path is None:
        raise HTTPException(status_code=404, detail="no such core file")
    media = "application/wasm" if path.suffix == ".wasm" else "text/javascript"
    return FileResponse(path, media_type=media, headers={"Cache-Control": "public, max-age=86400"})


@router.get(
    "/api/games/{slug}/rom",
    response_class=FileResponse,
    responses={200: {"content": {"application/octet-stream": {}}}, 404: {}},
)
async def game_rom(slug: str, runtime: RuntimeDep) -> FileResponse:
    """A game's ROM."""
    path = runtime.games.rom(slug)
    if path is None:
        raise HTTPException(status_code=404, detail="unknown game")
    return FileResponse(
        path, media_type="application/octet-stream", headers={"Cache-Control": "no-store"}
    )


@router.get(
    "/api/games/{slug}/state",
    response_class=Response,
    responses={200: {"content": {"application/octet-stream": {}}}, 404: {}},
)
async def game_state(slug: str, runtime: RuntimeDep) -> Response:
    """A game's saved state."""
    data = runtime.games.read_state(slug)
    if data is None:
        raise HTTPException(status_code=404, detail="no save state")
    return Response(
        content=data,
        media_type="application/octet-stream",
        headers={"Cache-Control": "no-store"},
    )


@router.put("/api/games/{slug}/state", status_code=204)
async def save_game_state(slug: str, request: Request, runtime: RuntimeDep) -> Response:
    """Save a game's state."""
    # The screen's save: on pause, every minute of play, when the game
    # is put away and before it closes after five idle minutes.
    if runtime.games.get(slug) is None:
        raise HTTPException(status_code=404, detail="unknown game")
    data = await request.body()
    if not data or len(data) > MAX_STATE_BYTES:
        raise HTTPException(status_code=413, detail="save state is empty or too big")
    runtime.games.write_state(slug, data)
    return Response(status_code=204)


@router.delete("/api/games/{slug}/state", status_code=204)
async def forget_game_state(slug: str, runtime: RuntimeDep) -> Response:
    """Delete a game's saved state."""
    runtime.games.forget_state(slug)
    return Response(status_code=204)

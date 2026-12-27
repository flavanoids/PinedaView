# SPDX-License-Identifier: Apache-2.0
"""Built-in, file and custom themes."""

from __future__ import annotations

import logging
import secrets
from typing import TYPE_CHECKING

from fastapi import (
    APIRouter,
    HTTPException,
)
from pydantic import BaseModel

from pinedaview.routes.deps import RuntimeDep, broadcast_view_change
from pinedaview.themes import (
    CustomColours,
    Theme,
    all_themes,
    custom_theme,
    find_theme,
    set_custom_themes,
)

if TYPE_CHECKING:
    from pinedaview.runtime import Runtime

logger = logging.getLogger(__name__)

router = APIRouter()


class ThemeList(BaseModel):
    """The themes and which one is in use."""

    current: str
    themes: list[Theme]


class ThemeApply(BaseModel):
    """The theme to use."""

    name: str


@router.get("/api/themes")
async def list_themes(runtime: RuntimeDep) -> ThemeList:
    """The themes and which one is in use."""
    return ThemeList(current=runtime.settings.theme, themes=all_themes())


@router.post("/api/themes/apply")
async def apply_theme(body: ThemeApply, runtime: RuntimeDep) -> ThemeList:
    """Use a theme."""
    if find_theme(body.name) is None:
        raise HTTPException(status_code=400, detail=f"unknown theme: {body.name}")
    runtime.settings.theme = body.name
    broadcast_view_change(runtime, "theme")
    return ThemeList(current=body.name, themes=all_themes())


async def _store_custom(runtime: Runtime, theme: Theme) -> Theme:
    await runtime.devices.save_custom_theme(theme)
    set_custom_themes(await runtime.devices.custom_themes())
    broadcast_view_change(runtime, "theme")
    return theme


@router.post("/api/themes/custom", status_code=201)
async def create_custom_theme(body: CustomColours, runtime: RuntimeDep) -> Theme:
    """Save a new custom theme."""
    name = f"custom-{secrets.token_hex(4)}"
    return await _store_custom(runtime, custom_theme(name, body))


@router.put("/api/themes/custom/{name}")
async def update_custom_theme(name: str, body: CustomColours, runtime: RuntimeDep) -> Theme:
    """Change a custom theme."""
    found = find_theme(name)
    if found is None or not found.custom:
        raise HTTPException(status_code=404, detail="no such theme")
    return await _store_custom(runtime, custom_theme(name, body))


@router.delete("/api/themes/custom/{name}", status_code=204)
async def delete_custom_theme(name: str, runtime: RuntimeDep) -> None:
    """Delete a custom theme."""
    found = find_theme(name)
    if found is None or not found.custom:
        raise HTTPException(status_code=404, detail="no such theme")
    display = await runtime.devices.display()
    if name in (display.theme, runtime.settings.theme):
        raise HTTPException(status_code=409, detail="theme is in use")
    await runtime.devices.delete_custom_theme(name)
    set_custom_themes(await runtime.devices.custom_themes())

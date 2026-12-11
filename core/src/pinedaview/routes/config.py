# SPDX-License-Identifier: Apache-2.0
"""Household and display settings, backup and restore, and first-run setup."""

from __future__ import annotations

import logging
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any, Literal

from fastapi import (
    APIRouter,
)
from pydantic import BaseModel, Field

from pinedaview import __version__
from pinedaview.config import Units
from pinedaview.household import (
    DateStyle,
    GuestUploads,
    HouseholdPrefs,
    TimeFormat,
)
from pinedaview.registry import (
    Display,
    legacy_display,
)
from pinedaview.routes.deps import HHMM, DisplayUpdate, RuntimeDep, broadcast_view_change
from pinedaview.setup import detect_location, write_config
from pinedaview.themes import (
    Theme,
    set_custom_themes,
)

if TYPE_CHECKING:
    from pinedaview.runtime import Runtime

logger = logging.getLogger(__name__)

router = APIRouter()


class ConfigView(BaseModel):
    """The household settings the menu shows."""

    units: Units
    theme: str
    location_query: str
    location_label: str | None
    countdown_enabled: bool
    countdown_start: str
    countdown_end: str
    setup_complete: bool
    time_format: TimeFormat = "12h"
    date_style: DateStyle = "long"
    guest_uploads: GuestUploads = "open"


class DetectedLocationView(BaseModel):
    """Where the network seems to be, for first-run setup."""

    label: str
    query: str
    latitude: float | None
    longitude: float | None


class ConfigUpdate(BaseModel):
    """Household settings to change; omitted fields stay as they are."""

    units: Units | None = None
    theme: str | None = None
    location_query: str | None = None
    location_label: str | None = None
    countdown_enabled: bool | None = None
    countdown_start: HHMM | None = None
    countdown_end: HHMM | None = None
    time_format: TimeFormat | None = None
    date_style: DateStyle | None = None
    guest_uploads: GuestUploads | None = None


class ResetRequest(BaseModel):
    """A settings section to put back to its defaults."""

    section: ResetSection


class Backup(BaseModel):
    """Everything Settings can change, as one file.

    Photos, keys and the server's own config.toml are left out.
    """

    format: Literal["pineda-settings"] = "pineda-settings"
    version: Literal[1, 2] = 2
    exported_at: datetime
    app_version: str
    config: ConfigUpdate
    display: Display | None = None
    profiles: list[dict[str, Any]] = Field(default_factory=list)
    """Version 1 files (from before DECISIONS 0047): the look, one per profile."""
    devices: list[dict[str, Any]] = Field(default_factory=list)
    """Version 1 files: each screen's own settings."""
    card_settings: dict[str, dict[str, Any]]
    custom_themes: list[Theme]


class RestoreSummary(BaseModel):
    """What a restore changed."""

    restored: bool
    """Whether the file held display settings."""


# What "Reset to defaults" puts back, per Settings section. Location, the
# theme, names and layouts are never touched — only the preferences.
_RESET_DISPLAY: dict[str, tuple[str, ...]] = {
    "appearance": (
        "font",
        "animated_background",
        "accent",
        "night_theme",
        "wallpaper_everywhere",
        "clock_face",
    ),
    "cards": (
        "pace",
        "hero_card",
        "hide_words",
        "cards_off",
        "dynamic_shuffle",
        "shuffle_hold_s",
        "ambient_cycle_m",
    ),
    "photos": ("photo_hold_s", "photo_order", "photo_fit"),
    "night": (
        "night_clock",
        "night_clock_hold",
        "alternate",
        "night_clock_font",
        "night_clock_color",
        "night_clock_photo",
        "night_clock_tint",
        "photo_clock",
        "night_weeknight_start",
        "night_weekend_start",
        "night_end",
        "night_weekend_end",
        "peek_s",
        "dim_start",
        "dim_end",
        "dim_level",
        "blackout_start",
        "blackout_end",
    ),
}


_RESET_HOUSEHOLD: dict[str, tuple[str, ...]] = {
    "time": ("time_format", "date_style"),
    "photos": ("guest_uploads",),
}


ResetSection = Literal["appearance", "time", "cards", "photos", "night"]


def _defaults(model: type[BaseModel], fields: tuple[str, ...]) -> dict[str, Any]:
    """Each field's default, with None spelled "" (the registry's "clear")."""
    out: dict[str, Any] = {}
    for name in fields:
        value = model.model_fields[name].get_default(call_default_factory=True)
        out[name] = "" if value is None else value
    return out


# What a restore puts back: every setting but the id, the layout (set_grid),
# and what the display reports about itself (size, motion tier, last seen).
_RESTORED = set(DisplayUpdate.model_fields) - {"tier"}


def _legacy_backup(body: Backup) -> Display | None:
    """The display in a version 1 settings file, from when there were several screens.

    Its default profile (or its first) is the look, its
    first screen the display's own.
    """
    look = next((p for p in body.profiles if p.get("id") == "default"), None)
    look = look or next(iter(body.profiles), None)
    screen = next(iter(body.devices), None)
    if look is None and screen is None:
        return None
    return legacy_display(screen, look)


def _config_view(runtime: Runtime) -> ConfigView:
    s = runtime.settings
    return ConfigView(
        units=s.units,
        theme=s.theme,
        location_query=s.location.query,
        location_label=s.location.label,
        countdown_enabled=s.countdown.enabled,
        countdown_start=s.countdown.start,
        countdown_end=s.countdown.end,
        setup_complete=s.setup_complete,
        time_format=runtime.household.time_format,
        date_style=runtime.household.date_style,
        guest_uploads=runtime.household.guest_uploads,
    )


def _apply_config(runtime: Runtime, patch: ConfigUpdate) -> None:
    s = runtime.settings
    if patch.units is not None:
        s.units = patch.units
    if patch.theme is not None:
        s.theme = patch.theme
    if patch.location_query is not None:
        if patch.location_query != s.location.query:
            # Coordinates pinned in config.toml belong to the old place.
            s.location.latitude = s.location.longitude = None
        s.location.query = patch.location_query
    if patch.location_label is not None:
        s.location.label = patch.location_label
    if patch.countdown_enabled is not None:
        s.countdown.enabled = patch.countdown_enabled
    if patch.countdown_start is not None:
        s.countdown.start = patch.countdown_start
    if patch.countdown_end is not None:
        s.countdown.end = patch.countdown_end
    household = patch.model_dump(
        include={"time_format", "date_style", "guest_uploads"}, exclude_none=True
    )
    runtime.household = runtime.household.model_copy(update=household)
    runtime.save_household()
    runtime.glance.poke()  # its times follow the 12/24-hour choice
    runtime.resolve_cards()


@router.get("/api/config")
async def get_config(runtime: RuntimeDep) -> ConfigView:
    """The household settings."""
    return _config_view(runtime)


@router.post("/api/config")
async def post_config(patch: ConfigUpdate, runtime: RuntimeDep) -> ConfigView:
    """Change household settings."""
    _apply_config(runtime, patch)
    broadcast_view_change(runtime, "config")
    return _config_view(runtime)


@router.post("/api/config/reset")
async def reset_section(body: ResetRequest, runtime: RuntimeDep) -> ConfigView:
    """Put one Settings section back to its defaults."""
    if body.section in _RESET_DISPLAY:
        fields = _defaults(Display, _RESET_DISPLAY[body.section])
        await runtime.devices.update_display(**fields)
    if body.section in _RESET_HOUSEHOLD:
        fields = _defaults(HouseholdPrefs, _RESET_HOUSEHOLD[body.section])
        runtime.household = runtime.household.model_copy(update=fields)
        if body.section == "time":
            runtime.settings.units = "imperial"
        runtime.save_household()
    broadcast_view_change(runtime, "reset")
    return _config_view(runtime)


@router.get("/api/config/backup")
async def export_settings(runtime: RuntimeDep) -> Backup:
    """Every setting, as a backup file."""
    view = _config_view(runtime)
    return Backup(
        exported_at=datetime.now(UTC),
        app_version=__version__,
        config=ConfigUpdate.model_validate(view.model_dump(exclude={"setup_complete"})),
        display=await runtime.devices.display(),
        card_settings=runtime.card_settings,
        custom_themes=await runtime.devices.custom_themes(),
    )


@router.post("/api/config/restore")
async def import_settings(body: Backup, runtime: RuntimeDep) -> RestoreSummary:
    """Restore settings from a backup file."""
    for theme in body.custom_themes:
        await runtime.devices.save_custom_theme(theme)
    set_custom_themes(await runtime.devices.custom_themes())
    restored = body.display or _legacy_backup(body)
    if restored is not None:
        fields = restored.model_dump(include=_RESTORED)
        await runtime.devices.update_display(
            **{k: "" if v is None else v for k, v in fields.items()}
        )
        await runtime.devices.set_grid(restored.grid)
    for card_id, values in body.card_settings.items():
        if runtime.cards.manifest(card_id) is not None:
            runtime.card_settings.setdefault(card_id, {}).update(values)
    runtime.save_card_settings()
    _apply_config(runtime, body.config)
    broadcast_view_change(runtime, "restore")
    return RestoreSummary(restored=restored is not None)


@router.get("/api/setup/detect-location")
async def setup_detect_location(runtime: RuntimeDep) -> DetectedLocationView | None:
    """Guess the home's location for first-run setup."""
    found = await detect_location(runtime.http)
    return DetectedLocationView(**found.as_dict()) if found else None


@router.post("/api/setup/complete")
async def setup_complete(runtime: RuntimeDep) -> ConfigView:
    """Mark first-run setup as done."""
    write_config(runtime.settings, runtime.settings.config_file)
    broadcast_view_change(runtime, "setup")
    return _config_view(runtime)

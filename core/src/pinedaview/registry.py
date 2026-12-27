# SPDX-License-Identifier: Apache-2.0
"""The display's settings, backed by SQLite.

There is one display (DECISIONS 0047): one row in the ``display`` table,
its settings a JSON copy of :class:`Display`. Databases from when there could
be many screens keep a **profile** (the look) and a **device** (the screen)
per row; :meth:`Registry.init` folds the display's two into the one row once,
then drops the old tables (and the ``_retired_*`` copies an earlier release
kept for rolling back).
The tables are tiny and writes are rare, so each call hops to a thread rather
than pulling in an async driver.
"""

from __future__ import annotations

import asyncio
import json
import sqlite3
from contextlib import contextmanager
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Annotated, Any, Literal

from pydantic import AfterValidator, BaseModel, Field, ValidationError, model_validator

from pinedaview.themes import Theme

if TYPE_CHECKING:
    from collections.abc import Callable, Iterator, Mapping
    from pathlib import Path

DISPLAY_ID = "display"
"""The display's id on a fresh database. One folded from an older database
keeps its screen's id, so layout history and logs still line up."""

Pace = Literal["relaxed", "normal", "brisk"]
PhotoOrderSetting = Literal["manual", "newest", "shuffle"]
PhotoFit = Literal["fill", "fit"]
_DEFAULT_STACK = [
    "clock",
    "weather",
    "affirmation",
    "radar",
    "calendar",
    "photo",
    "now-playing",
]

_SCHEMA = """
CREATE TABLE IF NOT EXISTS display (
    id       TEXT PRIMARY KEY,
    settings TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS layout_history (
    id        INTEGER PRIMARY KEY AUTOINCREMENT,
    device_id TEXT NOT NULL,
    saved_at  TEXT NOT NULL,
    grid      TEXT
);
CREATE TABLE IF NOT EXISTS custom_themes (
    name  TEXT PRIMARY KEY,
    theme TEXT NOT NULL
);
"""

# Earlier layouts kept for "restore an earlier layout".
_HISTORY_KEEP = 10
_GRID_MAX_COLS = 12
_GRID_MAX_ROWS = 40


class GridItem(BaseModel):
    """One card's cell rectangle on the layout builder's grid."""

    card: str
    x: int = Field(ge=0)
    y: int = Field(ge=0)
    w: int = Field(ge=1)
    h: int = Field(ge=1)


class PhotoClock(BaseModel):
    """How the Photo Clock draws the time over the photos.

    Drawn by web cards/PhotoClock.svelte; mirrors PhotoClockSettings in
    web/src/lib/clockface.svelte.ts.
    """

    font: Literal["roboto", "aileron", "fraunces", "bricolage", "anton", "cormorant"] = "roboto"
    size: Literal["s", "m", "l", "xl"] = "l"
    glass: Literal[
        "liquid",
        "frosted",
        "crystal",
        "holly",
        "cane",
        "ice",
        "flat",
        "mesh",
        "match",
        "opposite",
        "chrome",
        "print",
        "neon",
    ] = "liquid"
    """Glass (liquid/frosted/crystal; for Christmas holly, red and green
    figures; cane, a candy cane; ice, with snow on it), or a look drawn in the photo's own
    colours: a colour blend, its main colour, the colour opposite it, chrome,
    a two-ink print or neon."""
    opacity: float = Field(default=0.45, ge=0.0, le=1.0)
    """How milky the glass is: 0 is clear, 1 is close to opaque."""
    depth: bool = True
    """Tuck the time behind people in photos with a cutout."""
    date: bool = True
    face: Literal["digits", "hands"] = "digits"
    """Glass figures over full-screen photos, or a round clock: the photos in
    a disc with glass hour and minute hands (web RoundPhotoClock)."""
    seconds: bool = False
    """The round clock's second hand."""
    sweep: bool = False
    """The round clock's hands glide at 60 frames a second instead of ticking."""
    layout: Literal["row", "stack"] = "row"
    """Row keeps digits side-by-side; stack places hours over minutes."""
    drift: bool = False
    """Gentle 3D parallax zoom while each photo is on screen."""
    transition: Literal["swipe", "fade"] = "swipe"
    """Swipe slides the next photo from the side; fade dissolves softly between photos."""
    whisper: bool = False
    """Briefly reveals the memory date/year of the photo, then softly dissolves away."""
    weather: bool = False
    """Subtly shows current temperature and condition glyph in the date pill."""
    grain: float = Field(default=0.0, ge=0.0, le=0.25)
    """Subtle analog photographic film grain to soften screen glare (0 to 0.25)."""
    lights: Literal["off", "c9", "fairy", "garland"] = "off"
    """String lights round the edge: big coloured bulbs, warm fairy lights, or
    a fir garland."""


class Grid(BaseModel):
    """A hand-placed layout from the layout builder.

    Each card is snapped to a cell rectangle on a ``cols``-wide grid. Rows
    are however many the cards reach. A screen without one keeps the
    automatic card_stack flow.
    """

    cols: int = Field(ge=1, le=_GRID_MAX_COLS)
    items: list[GridItem]

    @model_validator(mode="after")
    def _fits(self) -> Grid:
        seen: set[str] = set()
        for i, a in enumerate(self.items):
            if a.card in seen:
                msg = f"{a.card} is placed twice"
                raise ValueError(msg)
            seen.add(a.card)
            if a.x + a.w > self.cols or a.y + a.h > _GRID_MAX_ROWS:
                msg = f"{a.card} runs off the grid"
                raise ValueError(msg)
            for b in self.items[:i]:
                if a.x < b.x + b.w and b.x < a.x + a.w and a.y < b.y + b.h and b.y < a.y + a.h:
                    msg = f"{a.card} overlaps {b.card}"
                    raise ValueError(msg)
        return self

    @property
    def rows(self) -> int:
        """How many rows the cards reach."""
        return max((i.y + i.h for i in self.items), default=0)

    def hero_item(self) -> GridItem | None:
        """The biggest box, first in reading order on a tie.

        It is where a countdown or alert takes over, and the card that gets
        the hero treatment.
        """
        ordered = sorted(self.items, key=lambda i: (i.y, i.x))
        return max(ordered, key=lambda i: i.w * i.h, default=None)


CIRCLE_MAX = 4
"""Circle mode's card limit: the centre, the top, and two along the bottom."""


def _circle_cards(cards: list[str]) -> list[str]:
    if len(cards) > CIRCLE_MAX:
        msg = f"a round screen holds at most {CIRCLE_MAX} cards"
        raise ValueError(msg)
    if len(set(cards)) != len(cards):
        msg = "a card can only be on a round screen once"
        raise ValueError(msg)
    if "clock" in cards:
        msg = "a round screen's hands are its clock; leave the clock card out"
        raise ValueError(msg)
    return cards


CircleStack = Annotated[list[str], AfterValidator(_circle_cards)]
"""Circle mode's cards in slot order: the centre, then the top, then the
bottom from left to right (see web lib/round.ts)."""


class LayoutSnapshot(BaseModel):
    """An earlier layout, kept for "restore an earlier layout"."""

    id: int
    saved_at: datetime
    grid: Grid | None
    """None = the automatic layout was in use."""


class Display(BaseModel):
    """Everything about the one display.

    The look (theme, font, cards, photos) and the screen (night clock,
    dimming, layout, size).
    """

    id: str = DISPLAY_ID
    name: str = "Display"
    last_seen: datetime | None = None
    """When the display itself last asked for its view (a mirror doesn't count)."""
    viewport_w: int | None = None
    viewport_h: int | None = None
    tier: str | None = None
    """The motion tier the setup wizard measured."""
    # ── the look ──
    theme: str = "blush"
    layout: str = "wide_grid"
    card_stack: list[str] = Field(default_factory=lambda: list(_DEFAULT_STACK))
    cards_off: list[str] = Field(default_factory=list)
    """Cards switched off. They keep their place in card_stack, so switching
    one back on returns it to the same spot."""
    hero_card: str | None = None
    """Pin a specific card to the hero slot, overriding the automatic pick."""
    grid: Grid | None = None
    """Hand-placed layout; overrides card_stack, cards_off and hero_card."""
    locked: bool = False
    clock_face: str | None = None
    """A clock face pushed from the phone menu; None leaves the screen's own
    local choice alone."""
    animated_background: bool = False
    """A slow diagonal drift of the theme's own colours behind the cards."""
    font: str | None = None
    """A typeface for everything but the clock, whatever the theme; None
    keeps the theme's own."""
    accent: str | None = None
    """A ``#rrggbb`` accent colour over the theme's own; None keeps it."""
    night_theme: str | None = None
    """After sunset: None follows the theme's own night colours, ``"off"``
    keeps the day theme, any other value is the theme to switch to."""
    wallpaper_everywhere: bool = False
    """Show the background image behind every theme, not just Liquid Glass."""
    pace: Pace = "normal"
    """How long the rotating cards (quotes, news, cameras) hold each item."""
    hide_words: list[str] = Field(default_factory=list)
    """News stories and quotes mentioning any of these are skipped."""
    dynamic_shuffle: bool = False
    """Take turns expanding each card into the large hero spotlight."""
    shuffle_hold_s: int = 15
    """How long each card stays in the hero slot before returning home."""
    ambient_cycle_m: int = 5
    """How often the full-screen photo clock peeks into the card dashboard."""
    # ── photos ──
    photo_hold_s: int = 20
    """Seconds the photo card holds each photo before cross-fading."""
    photo_order: PhotoOrderSetting = "manual"
    photo_fit: PhotoFit = "fill"
    """``fill`` crops to the card; ``fit`` shows the whole photo, letterboxed."""
    # ── the screen ──
    brightness: float = 1.0
    blackout_start: str | None = None
    blackout_end: str | None = None
    night_clock: bool = True
    """Overnight the dashboard gives way to a lone clock (web lib/nightClock)."""
    night_clock_hold: bool = False
    """Keep the night clock up day and night, until switched off."""
    alternate: bool = False
    """Take turns: the Photo Clock for a minute, then the cards for 30 s, with
    a 2 s handoff between them (web Alternate)."""
    night_clock_font: str | None = None
    """The night clock's typeface (a FONTS id); None = its own thin serif."""
    night_clock_color: str | None = None
    """The night clock's colour (#rrggbb); None = its own soft pink."""
    night_clock_photo: bool = False
    """Clock only (held) shows the Photo Clock — the photos full screen with
    the time over them — instead of the lone clock on black."""
    night_clock_tint: str | None = None
    """The Photo Clock's glass tint: #rrggbb, "auto" (each photo's own
    colour), or None for clear icy glass."""
    photo_clock: PhotoClock | None = None
    """The Photo Clock's font, size and glass; None = its defaults."""
    shape: Literal["rect", "circle"] = "rect"
    """The rectangle of cards, or a round watch face: up to four cards in rows
    that follow the rim, under clock hands (web RoundStage)."""
    circle_stack: CircleStack | None = None
    """The round face's cards; None = the screen's first four, clock left out."""
    frame_inset: int = 0
    """Percent of the screen's width a picture frame hides on each side. The
    content moves in by that much; photos and backgrounds still fill."""
    night_weeknight_start: str = "00:00"
    """When the night clock starts before a weekday morning (Monday to Friday)."""
    night_weekend_start: str = "02:00"
    """When it starts before a Saturday or Sunday morning."""
    night_end: str = "05:00"
    """When the dashboard comes back on a weekday morning (and at the weekend,
    unless night_weekend_end says otherwise)."""
    night_weekend_end: str | None = None
    """When it comes back on a Saturday or Sunday morning; None = night_end."""
    peek_s: int = 60
    """How long a tap on the night clock shows the dashboard."""
    dim_start: str | None = None
    dim_end: str | None = None
    """A daily window when the screen dims to ``dim_level``; None = never."""
    dim_level: float = 0.5


_FIXED = frozenset({"id", "grid"})
"""Not set through :meth:`Registry.update_display`: the id never changes and
the layout goes through :meth:`Registry.set_grid`, which keeps its history."""


def _default(field: str) -> object:
    return Display.model_fields[field].get_default(call_default_factory=True)


def _validated(data: dict[str, Any]) -> Display:
    """``data`` as a Display, any field it can't read back at its default.

    Such a field is a value an older build wrote that this one no longer
    accepts.
    """
    for _ in range(len(Display.model_fields) + 1):
        try:
            return Display.model_validate(data)
        except ValidationError as err:
            bad = {str(e["loc"][0]) for e in err.errors() if e["loc"]}
            if not bad & data.keys():  # pragma: no cover - nothing left to drop
                raise
            data = {k: v for k, v in data.items() if k not in bad}
    msg = "unreachable"  # pragma: no cover
    raise AssertionError(msg)  # pragma: no cover


# The old tables' columns that held JSON text.
_LEGACY_JSON = frozenset(
    {"card_stack", "hide_words", "cards_off", "grid", "photo_clock", "circle_stack"}
)


def _legacy_values(row: Mapping[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for key, raw in row.items():
        if raw is None or raw == "":
            continue  # unset: the profile's value, or the default
        value = raw
        if key in _LEGACY_JSON and isinstance(raw, str):
            try:
                value = json.loads(raw)
            except ValueError:
                continue
            if value is None:
                continue
        out[key] = value
    return out


def legacy_display(device: Mapping[str, Any] | None, profile: Mapping[str, Any] | None) -> Display:
    """The display a screen's row and its profile's row add up to.

    Both come from a database or a settings file from before DECISIONS
    0047. The screen's value wins where both have one, as the view model
    always did.
    """
    data = {k: v for k, v in _legacy_values(profile or {}).items() if k not in {"id", "name"}}
    data.update(_legacy_values(device or {}))
    return _validated(data)


def _now() -> str:
    return datetime.now(UTC).isoformat()


class Registry:
    """The display's settings, layout history and custom themes in SQLite."""

    def __init__(self, db_path: Path) -> None:
        """Open nothing yet: :meth:`init` creates the tables."""
        self._path = db_path
        self.display_id = DISPLAY_ID
        """The display's id (set by :meth:`init`)."""

    async def init(self, screen: str | None = None) -> None:
        """Create the tables and the display.

        ``screen`` is ``[control] screen``: on a database from before
        DECISIONS 0047, the screen whose settings become the display's (else
        the most recently seen one).
        """
        self.display_id = await asyncio.to_thread(self._init_sync, screen)

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        """Open one short-lived connection.

        It commits on success, rolls back on error and is always closed: a
        bare ``with sqlite3.connect()`` commits but never closes.
        """
        self._path.parent.mkdir(parents=True, exist_ok=True)
        # timeout: retry internally instead of raising "database is locked"
        # immediately — every request opens its own short-lived connection,
        # and the display's stream and a phone's writes can meet.
        conn = sqlite3.connect(self._path, timeout=10)
        try:
            conn.row_factory = sqlite3.Row
            # WAL: readers don't block behind a writer (or each other).
            conn.execute("PRAGMA journal_mode = WAL")
            conn.execute("PRAGMA busy_timeout = 10000")
            with conn:
                yield conn
        finally:
            conn.close()

    def _init_sync(self, screen: str | None) -> str:
        with self._connect() as conn:
            conn.executescript(_SCHEMA)
            row = conn.execute("SELECT id FROM display LIMIT 1").fetchone()
            if row is not None:
                _drop_legacy(conn)
                return str(row["id"])
            display = _fold_legacy(conn, screen) or Display()
            conn.execute(
                "INSERT INTO display (id, settings) VALUES (?, ?)",
                (display.id, display.model_dump_json(exclude={"id"})),
            )
            _drop_legacy(conn)
            return display.id

    # ── the display ───────────────────────────────────────────────────────────

    async def display(self) -> Display:
        """The display's settings."""
        return await asyncio.to_thread(self._display_sync)

    def _display_sync(self) -> Display:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT settings FROM display WHERE id = ?", (self.display_id,)
            ).fetchone()
        if row is None:  # pragma: no cover - init made it
            msg = "the display's row is missing; was init run?"
            raise LookupError(msg)
        return self._load(row["settings"])

    def _load(self, settings: str) -> Display:
        return _validated({**json.loads(settings), "id": self.display_id})

    def _change(self, edit: Callable[[sqlite3.Connection, Display], dict[str, Any]]) -> Display:
        """Read, change and write the display in one transaction.

        So a phone's save and the display's own reports can't undo each
        other.
        """
        with self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            row = conn.execute(
                "SELECT settings FROM display WHERE id = ?", (self.display_id,)
            ).fetchone()
            current = self._load(row["settings"])
            changes = edit(conn, current)
            if not changes:
                return current
            updated = _validated({**current.model_dump(), **changes})
            conn.execute(
                "UPDATE display SET settings = ? WHERE id = ?",
                (updated.model_dump_json(exclude={"id"}), self.display_id),
            )
        return updated

    async def update_display(self, **fields: object) -> Display:
        """Set any of the display's settings.

        None leaves a field alone; an empty string puts it back to its
        default.
        """
        return await asyncio.to_thread(self._update_sync, fields)

    def _update_sync(self, fields: Mapping[str, object]) -> Display:
        changes: dict[str, Any] = {}
        for key, value in fields.items():
            if key in _FIXED or key not in Display.model_fields or value is None:
                continue
            reset = value == "" or (key == "circle_stack" and value == [])
            changes[key] = _default(key) if reset else value
        return self._change(lambda _conn, _current: changes)

    async def touch(self) -> None:
        """The display asked for its view just now."""
        await self.update_display(last_seen=_now())

    async def set_grid(self, grid: Grid | None) -> Display:
        """Replace the layout (None = back to automatic).

        The layout it replaces goes into the history.
        """
        return await asyncio.to_thread(self._set_grid_sync, grid)

    def _set_grid_sync(self, grid: Grid | None) -> Display:
        def edit(conn: sqlite3.Connection, current: Display) -> dict[str, Any]:
            if current.grid == grid:
                return {}
            old = current.grid.model_dump_json() if current.grid else None
            conn.execute(
                "INSERT INTO layout_history (device_id, saved_at, grid) VALUES (?, ?, ?)",
                (self.display_id, _now(), old),
            )
            conn.execute(
                "DELETE FROM layout_history WHERE device_id = ? AND id NOT IN"
                " (SELECT id FROM layout_history WHERE device_id = ?"
                "  ORDER BY id DESC LIMIT ?)",
                (self.display_id, self.display_id, _HISTORY_KEEP),
            )
            return {"grid": grid}

        return self._change(edit)

    async def layout_history(self) -> list[LayoutSnapshot]:
        """The earlier layouts, newest first."""
        return await asyncio.to_thread(self._layout_history_sync)

    def _layout_history_sync(self) -> list[LayoutSnapshot]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT id, saved_at, grid FROM layout_history WHERE device_id = ?"
                " ORDER BY id DESC",
                (self.display_id,),
            ).fetchall()
        return [
            LayoutSnapshot(
                id=r["id"],
                saved_at=datetime.fromisoformat(r["saved_at"]),
                grid=Grid.model_validate_json(r["grid"]) if r["grid"] else None,
            )
            for r in rows
        ]

    async def retire_card(self, card_id: str, successor: str, refill: str) -> int:
        """Put ``successor`` in ``card_id``'s slot on the display's stack.

        Where the successor was already elsewhere it moves, and ``refill``
        takes the slot it left.

        Returns:
            1 when the stack changed, else 0.
        """
        return await asyncio.to_thread(self._retire_sync, card_id, successor, refill)

    def _retire_sync(self, card_id: str, successor: str, refill: str) -> int:
        moved = False

        def edit(_conn: sqlite3.Connection, current: Display) -> dict[str, Any]:
            nonlocal moved
            stack = current.card_stack
            if card_id not in stack:
                return {}
            if successor in stack:  # it moves: refill its old slot, or drop it
                stack = (
                    [c for c in stack if c != successor]
                    if refill in stack
                    else [refill if c == successor else c for c in stack]
                )
            moved = True
            return {"card_stack": [successor if c == card_id else c for c in stack]}

        self._change(edit)
        return int(moved)

    # ── custom themes ─────────────────────────────────────────────────────────

    async def custom_themes(self) -> list[Theme]:
        """The household's own themes, oldest first."""
        return await asyncio.to_thread(self._custom_themes_sync)

    def _custom_themes_sync(self) -> list[Theme]:
        with self._connect() as conn:
            rows = conn.execute("SELECT theme FROM custom_themes ORDER BY rowid").fetchall()
        return [Theme.model_validate_json(r["theme"]) for r in rows]

    async def save_custom_theme(self, theme: Theme) -> None:
        """Add a theme, or replace the one with its name."""
        await asyncio.to_thread(self._save_custom_theme_sync, theme)

    def _save_custom_theme_sync(self, theme: Theme) -> None:
        with self._connect() as conn:
            conn.execute(
                "INSERT INTO custom_themes (name, theme) VALUES (?, ?)"
                " ON CONFLICT(name) DO UPDATE SET theme = excluded.theme",
                (theme.name, theme.model_dump_json()),
            )

    async def delete_custom_theme(self, name: str) -> bool:
        """Delete a theme by name; False if there was none."""
        return await asyncio.to_thread(self._delete_custom_theme_sync, name)

    def _delete_custom_theme_sync(self, name: str) -> bool:
        with self._connect() as conn:
            return conn.execute("DELETE FROM custom_themes WHERE name = ?", (name,)).rowcount > 0


# ── databases from before DECISIONS 0047 ─────────────────────────────────────


def _tables(conn: sqlite3.Connection) -> set[str]:
    return {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}


# The most recently seen screen (of those kept, where the table says).
_LATEST_SCREEN = (
    "SELECT * FROM devices ORDER BY last_seen IS NULL, last_seen DESC, paired_at LIMIT 1"
)
_LATEST_KEPT_SCREEN = (
    "SELECT * FROM devices WHERE COALESCE(kept, 1) = 1"
    " ORDER BY last_seen IS NULL, last_seen DESC, paired_at LIMIT 1"
)


def _fold_legacy(conn: sqlite3.Connection, screen: str | None) -> Display | None:
    """The display from the old ``devices`` and ``profiles`` tables.

    None on a database that never had them.
    """
    tables = _tables(conn)
    if "devices" not in tables and "profiles" not in tables:
        return None
    device = None
    if "devices" in tables:
        if screen is not None:
            device = conn.execute("SELECT * FROM devices WHERE id = ?", (screen,)).fetchone()
        if device is None:
            kept = "kept" in {r[1] for r in conn.execute("PRAGMA table_info(devices)")}
            device = conn.execute(_LATEST_KEPT_SCREEN if kept else _LATEST_SCREEN).fetchone()
    profile = None
    if "profiles" in tables:
        wanted = device["profile_id"] if device is not None else None
        for pid in (wanted, "default"):
            if pid is not None and profile is None:
                profile = conn.execute("SELECT * FROM profiles WHERE id = ?", (pid,)).fetchone()
    display = legacy_display(
        dict(device) if device is not None else None,
        dict(profile) if profile is not None else None,
    )
    return display if device is not None else display.model_copy(update={"id": DISPLAY_ID})


def _drop_legacy(conn: sqlite3.Connection) -> None:
    """Drop the tables from before the one display, folded or retired."""
    for old in ("devices", "profiles", "_retired_devices", "_retired_profiles"):
        conn.execute(f"DROP TABLE IF EXISTS {old}")

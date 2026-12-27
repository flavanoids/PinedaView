# SPDX-License-Identifier: Apache-2.0
"""One display (DECISIONS 0047).

Its settings, folding an older database into it, and who may report for it.
"""

from __future__ import annotations

import sqlite3
from contextlib import closing
from datetime import UTC, datetime
from typing import TYPE_CHECKING

import httpx
import pytest
import pytest_asyncio
from asgi_lifespan import LifespanManager

from pinedaview.api import create_app
from pinedaview.config import Settings
from pinedaview.registry import DISPLAY_ID, Display, Registry, legacy_display
from pinedaview.state import DisplayState
from pinedaview.stores import StoreRegistry
from pinedaview.view import ViewModel, _in_blackout, build_view_model

if TYPE_CHECKING:
    from collections.abc import AsyncIterator
    from pathlib import Path

    from fastapi import FastAPI

    from pinedaview.runtime import Runtime

KIOSK_IP = "192.168.1.161"
KIOSK_ID = "3f862842aee4086a"

# The two tables from before DECISIONS 0047, cut down to what these tests use.
_LEGACY = """
CREATE TABLE profiles (
    id TEXT PRIMARY KEY, name TEXT NOT NULL, layout TEXT NOT NULL DEFAULT 'wide_grid',
    card_stack TEXT NOT NULL DEFAULT '[]', theme TEXT NOT NULL DEFAULT 'blush',
    tier_default TEXT NOT NULL DEFAULT 'auto', hero_card TEXT,
    dynamic_shuffle INTEGER NOT NULL DEFAULT 0, hide_words TEXT
);
CREATE TABLE devices (
    id TEXT PRIMARY KEY, name TEXT NOT NULL, profile_id TEXT NOT NULL REFERENCES profiles(id),
    paired_at TEXT NOT NULL, last_seen TEXT, viewport_w INTEGER, viewport_h INTEGER,
    tier TEXT, card_stack TEXT, hero_card TEXT, kept INTEGER, dynamic_shuffle INTEGER,
    night_clock_hold INTEGER NOT NULL DEFAULT 0, grid TEXT, photo_clock TEXT
);
INSERT INTO profiles (id, name, card_stack, theme, hide_words)
    VALUES ('default', 'Default', '["clock", "weather"]', 'warm', '["war"]');
"""


@pytest_asyncio.fixture
async def registry(tmp_path: Path) -> Registry:
    reg = Registry(tmp_path / "reg.db")
    await reg.init()
    return reg


@pytest_asyncio.fixture
async def app(runtime: Runtime) -> AsyncIterator[FastAPI]:
    runtime.settings.control.host = KIOSK_IP
    made = create_app(runtime)
    async with LifespanManager(made):
        yield made


def _from(app: FastAPI, ip: str) -> httpx.AsyncClient:
    transport = httpx.ASGITransport(app=app, client=(ip, 5000))
    return httpx.AsyncClient(transport=transport, base_url="http://test")


def _legacy(path: Path, *rows: tuple[str, tuple[object, ...]]) -> None:
    """An old database at ``path``: the two tables, then each (SQL, values)."""
    with closing(sqlite3.connect(path)) as conn, conn:
        conn.executescript(_LEGACY)
        for sql, values in rows:
            conn.execute(sql, values)


def _tables(path: Path) -> set[str]:
    with closing(sqlite3.connect(path)) as conn, conn:
        return {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}


# ── a new database ──────────────────────────────────────────────────────────


async def test_a_new_database_gets_one_display(registry: Registry) -> None:
    display = await registry.display()
    assert display.id == DISPLAY_ID
    assert display.card_stack[0] == "clock"
    assert "devices" not in _tables(registry._path)


async def test_init_is_idempotent(tmp_path: Path) -> None:
    reg = Registry(tmp_path / "reg.db")
    await reg.init()
    await reg.update_display(theme="ocean")
    await reg.init()
    assert (await reg.display()).theme == "ocean"


# ── folding a database from before 0047 ─────────────────────────────────────


async def test_folds_control_screen_over_its_profile(tmp_path: Path) -> None:
    db = tmp_path / "old.db"
    _legacy(
        db,
        (
            (
                "INSERT INTO devices (id, name, profile_id, paired_at, last_seen, card_stack,"
                " night_clock_hold, photo_clock, grid)"
                " VALUES (?, 'Kitchen', 'default', '2026-01-01T00:00:00+00:00', NULL,"
                """ '["photo"]', 1, '{"size": "xl"}', 'not json')"""
            ),
            (KIOSK_ID,),
        ),
        (
            (
                "INSERT INTO devices (id, name, profile_id, paired_at, last_seen)"
                " VALUES ('newer', 'Tablet', 'default', '2026-01-01T00:00:00+00:00',"
                " '2026-11-01T00:00:00+00:00')"
            ),
            (),
        ),
    )
    reg = Registry(db)
    await reg.init(KIOSK_ID)
    shown = await reg.display()
    assert shown.id == KIOSK_ID
    assert shown.name == "Kitchen"
    assert shown.card_stack == ["photo"]  # the screen's own stack won
    assert shown.theme == "warm"
    assert shown.hide_words == ["war"]
    assert shown.night_clock_hold is True
    assert shown.photo_clock is not None
    assert shown.photo_clock.size == "xl"
    assert shown.grid is None  # unreadable: back to the automatic layout
    assert not {"devices", "profiles", "_retired_devices", "_retired_profiles"} & _tables(db)


async def test_an_earlier_release_s_retired_tables_are_dropped(tmp_path: Path) -> None:
    db = tmp_path / "old.db"
    reg = Registry(db)
    await reg.init(KIOSK_ID)
    first = (await reg.display()).id
    with closing(sqlite3.connect(db)) as conn, conn:
        conn.execute("CREATE TABLE _retired_devices (id TEXT)")
        conn.execute("CREATE TABLE _retired_profiles (id TEXT)")
    await reg.init(KIOSK_ID)
    assert (await reg.display()).id == first
    assert not {"_retired_devices", "_retired_profiles"} & _tables(db)


async def test_without_control_screen_the_latest_kept_screen_is_folded(tmp_path: Path) -> None:
    db = tmp_path / "old.db"
    _legacy(
        db,
        *(
            (
                (
                    "INSERT INTO devices (id, name, profile_id, paired_at, last_seen, kept)"
                    " VALUES (?, 'S', 'default', '2026-01-01T00:00:00+00:00', ?, ?)"
                ),
                (id_, seen, kept),
            )
            for id_, seen, kept in (
                ("aaaa", "2026-10-01T00:00:00+00:00", 1),
                ("bbbb", "2026-11-01T00:00:00+00:00", 1),
                ("cccc", "2026-11-20T00:00:00+00:00", 0),
            )
        ),
    )
    reg = Registry(db)
    await reg.init()
    assert reg.display_id == "bbbb"


async def test_a_screen_on_its_own_profile_brings_its_look(tmp_path: Path) -> None:
    db = tmp_path / "old.db"
    _legacy(
        db,
        ("INSERT INTO profiles (id, name, theme) VALUES ('p2', 'Mine', 'ocean')", ()),
        (
            (
                "INSERT INTO devices (id, name, profile_id, paired_at)"
                " VALUES (?, 'K', 'p2', '2026-01-01T00:00:00+00:00')"
            ),
            (KIOSK_ID,),
        ),
    )
    reg = Registry(db)
    await reg.init(KIOSK_ID)
    assert (await reg.display()).theme == "ocean"


async def test_profiles_alone_fold_into_a_new_display(tmp_path: Path) -> None:
    db = tmp_path / "old.db"
    _legacy(db)
    reg = Registry(db)
    await reg.init()
    shown = await reg.display()
    assert shown.id == DISPLAY_ID
    assert shown.theme == "warm"
    assert shown.card_stack == ["clock", "weather"]


async def test_folding_happens_once(tmp_path: Path) -> None:
    # An older build rolled back to makes fresh, empty tables; going forward
    # again keeps the display as it was.
    db = tmp_path / "old.db"
    _legacy(db)
    reg = Registry(db)
    await reg.init()
    await reg.update_display(theme="ocean")
    with closing(sqlite3.connect(db)) as conn, conn:
        conn.executescript(_LEGACY.replace("'warm'", "'blush'"))
    await reg.init()
    assert (await reg.display()).theme == "ocean"


def test_legacy_display_prefers_the_screens_value_when_set() -> None:
    profile = {"id": "p", "name": "Look", "card_stack": ["clock"], "theme": "ocean"}
    assert legacy_display({"id": "d", "card_stack": None}, profile).card_stack == ["clock"]
    shown = legacy_display({"id": "d", "name": "K", "card_stack": ["photo"]}, profile)
    assert shown.card_stack == ["photo"]
    assert shown.name == "K"
    assert shown.theme == "ocean"


# ── settings ────────────────────────────────────────────────────────────────


async def test_update_display_sets_resets_and_skips(registry: Registry) -> None:
    shown = await registry.update_display(theme="ocean", night_clock_hold=True, bogus="x")
    assert shown.theme == "ocean"
    assert shown.night_clock_hold
    shown = await registry.update_display(theme="", night_clock_hold=None, id="other")
    assert shown.theme == "blush"  # "" = the default
    assert shown.night_clock_hold  # None leaves it alone
    assert shown.id == DISPLAY_ID  # the id never changes
    assert (await registry.update_display(card_stack="")).card_stack[0] == "clock"


# ── the view model ──────────────────────────────────────────────────────────


def _vm(display: Display, now: datetime | None = None) -> ViewModel:
    return build_view_model(
        display=display,
        settings=Settings(),
        stores=StoreRegistry(),
        state=DisplayState.IDLE,
        now=now,
    )


def test_view_model_projects_the_look() -> None:
    vm = _vm(Display(name="Kitchen", card_stack=["clock", "moon"], theme="ocean"))
    assert vm.screen_name == "Kitchen"
    assert vm.theme == "ocean"
    assert {vm.hero.card, *[c.id for c in vm.cards]} == {"clock", "moon"}


def test_view_model_carries_brightness() -> None:
    vm = _vm(Display(brightness=0.4, card_stack=["clock"]))
    assert vm.brightness == pytest.approx(0.4)
    assert vm.blackout is False


@pytest.mark.parametrize(
    ("now", "expected"),
    [
        (datetime(2026, 1, 1, 23, 30, tzinfo=UTC), True),
        (datetime(2026, 1, 1, 3, 0, tzinfo=UTC), True),
        (datetime(2026, 1, 1, 12, 0, tzinfo=UTC), False),
    ],
)
def test_blackout_window_wraps_past_midnight(now: datetime, *, expected: bool) -> None:
    assert _in_blackout(now, "23:00", "06:00") is expected


def test_no_blackout_without_a_window() -> None:
    assert _in_blackout(datetime(2026, 1, 1, 3, 0, tzinfo=UTC), None, None) is False


# ── the API ─────────────────────────────────────────────────────────────────


async def test_display_patch_and_view(app: FastAPI) -> None:
    async with _from(app, "192.168.1.27") as phone:
        r = await phone.patch("/api/display", json={"theme": "ocean", "night_clock": False})
        assert r.status_code == 200
        assert r.json()["id"] == DISPLAY_ID
        view = (await phone.get("/api/view")).json()
        assert view["device_id"] == DISPLAY_ID
        assert view["theme"] == "ocean"
        assert view["night_clock"] is False
        assert (await phone.patch("/api/display", json={"night_theme": "nope"})).status_code == 400


async def test_shows_switches_between_photo_clock_and_cards(app: FastAPI) -> None:
    async with _from(app, KIOSK_IP) as kiosk:
        await kiosk.put("/api/display/viewport", json={"w": 600, "h": 960})
        r = await kiosk.put("/api/display/shows", json={"shows": "mix"})
        assert r.json()["grid"]["items"][0]["w"] == 6  # tall: cams on top
        r = await kiosk.put("/api/display/shows", json={"shows": "photo"})
        assert r.json()["night_clock_hold"]
        assert r.json()["night_clock_photo"]
        r = await kiosk.put("/api/display/shows", json={"shows": "cards"})
        assert not r.json()["night_clock_hold"]
        assert r.json()["grid"] is None


async def test_turning_on_mix_turns_the_layout(app: FastAPI) -> None:
    async with _from(app, KIOSK_IP) as kiosk:
        await kiosk.put("/api/display/viewport", json={"w": 600, "h": 960})
        await kiosk.put("/api/display/shows", json={"shows": "mix"})
        assert (
            await kiosk.put("/api/display/viewport", json={"w": 960, "h": 600})
        ).status_code == 204
        turned = (await kiosk.get("/api/display")).json()
        assert (turned["viewport_w"], turned["viewport_h"]) == (960, 600)
        assert turned["grid"]["items"][0]["h"] == 6  # wide: the cameras down the left


async def test_a_mirror_never_reports_for_the_display(app: FastAPI) -> None:
    async with _from(app, "192.168.1.27") as tablet:
        await tablet.put("/api/display/viewport", json={"w": 600, "h": 960})
        await tablet.post(
            "/api/now-showing", json={"device_id": "x", "card": "photo", "item": "a.jpg"}
        )
        await tablet.get("/api/view")
        shown = (await tablet.get("/api/display")).json()
        assert shown["viewport_w"] is None
        assert shown["last_seen"] is None
        assert (await tablet.get("/api/now-showing")).json()["photo"] is None
    async with _from(app, KIOSK_IP) as kiosk:
        await kiosk.put("/api/display/viewport", json={"w": 2048, "h": 1280})
        await kiosk.get("/api/view")
        shown = (await kiosk.get("/api/display")).json()
        assert shown["viewport_w"] == 2048
        assert shown["last_seen"] is not None


async def test_screen_addresses_name_the_kiosk(app: FastAPI, runtime: Runtime) -> None:
    # The kiosk's requests come from its LAN address, not the VPN one in host.
    runtime.settings.control.screen_addresses = ["192.168.1.200"]
    async with _from(app, KIOSK_IP) as by_host:
        await by_host.put("/api/display/viewport", json={"w": 640, "h": 480})
    async with _from(app, "192.168.1.200") as kiosk:
        await kiosk.put("/api/display/viewport", json={"w": 2048, "h": 1280})
        assert (await kiosk.get("/api/display")).json()["viewport_w"] == 2048


async def test_the_old_multi_screen_routes_are_gone(app: FastAPI) -> None:
    async with _from(app, KIOSK_IP) as http:
        assert (await http.get("/api/devices")).status_code in (404, 405)
        assert (await http.get("/api/profiles")).status_code in (404, 405)
        assert (await http.post(f"/api/devices/{KIOSK_ID}/identify")).status_code in (404, 405)
        # The routes an older kiosk build called, kept until Phase 4.
        assert (await http.post("/api/devices/pair", json={})).status_code in (404, 405)
        assert (await http.get(f"/api/view/{KIOSK_ID}")).status_code == 404
        assert (await http.get(f"/api/stream/{KIOSK_ID}")).status_code == 404
        r = await http.put(f"/api/devices/{KIOSK_ID}/viewport", json={"w": 800, "h": 600})
        assert r.status_code in (404, 405)


# ── cards off screen under the held clock (DECISIONS 0054) ────────────────


@pytest.mark.usefixtures("app")  # its lifespan opens the display table
async def test_cards_idle_only_while_the_clock_is_held(runtime: Runtime) -> None:
    await runtime.devices.update_display(night_clock=True, night_clock_hold=False)
    assert await runtime.cards_idle() is False
    await runtime.devices.update_display(night_clock_hold=True)
    assert await runtime.cards_idle() is True


async def test_a_dashboard_awake_report_ends_the_idle(
    app: FastAPI, runtime: Runtime, monkeypatch: pytest.MonkeyPatch
) -> None:
    await runtime.devices.update_display(night_clock=True, night_clock_hold=True)
    woken: list[bool] = []
    monkeypatch.setattr(runtime.scheduler, "wake", lambda: woken.append(True))
    # From any screen, with no token: it only paces the feeds.
    async with _from(app, "192.168.1.99") as client:
        assert (await client.post("/api/display/awake")).status_code == 204
        assert (await client.post("/api/display/awake")).status_code == 204
    assert await runtime.cards_idle() is False
    assert woken == [True]  # only on the way out of idle, not every report

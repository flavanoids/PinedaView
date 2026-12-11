# SPDX-License-Identifier: Apache-2.0
"""The glance line's rules (pinedaview.glance.compose) and its API."""

from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import pytest

from pinedaview.glance import (
    STUCK_AFTER,
    DoorState,
    GlanceService,
    Inputs,
    compose,
    days_until,
    fmt_time,
    rain_start,
)
from pinedaview.household import Countdown, GlancePrefs, HouseholdPrefs

TZ = ZoneInfo("America/Chicago")
NOW = datetime(2026, 11, 14, 15, 0, tzinfo=TZ)
ALL_OFF = GlancePrefs(
    doors=False,
    leave_by=False,
    rain=False,
    countdowns=False,
    nice_out=False,
    bedtime=False,
)


def _only(**on: bool) -> GlancePrefs:
    return ALL_OFF.model_copy(update=on)


def _compose(prefs: GlancePrefs, now: datetime = NOW, **kw: Any) -> list[Any]:
    args: dict[str, Any] = {
        "countdowns": [],
        "weather": None,
        "calendar": None,
        "indoor": None,
        "inputs": Inputs(),
    }
    args.update(kw)
    return compose(now, prefs=prefs, **args)


def _slots(start: datetime, mm: list[float]) -> list[dict[str, Any]]:
    return [
        {"iso": (start + timedelta(minutes=15 * i)).strftime("%Y-%m-%dT%H:%M"), "mm": v}
        for i, v in enumerate(mm)
    ]


# ── doors ────────────────────────────────────────────────────────────────────


def test_door_shows_after_threshold_and_not_when_stuck() -> None:
    prefs = _only(doors=True)
    fresh = DoorState("Garage door", True, NOW - timedelta(minutes=5))
    due = DoorState("Garage door", True, NOW - timedelta(minutes=25))
    stuck = DoorState("Back door", True, NOW - STUCK_AFTER - timedelta(minutes=1))
    shut = DoorState("Back door", False, NOW - timedelta(hours=1))
    items = _compose(prefs, inputs=Inputs(doors=[fresh, stuck, shut]))
    assert items == []
    items = _compose(prefs, inputs=Inputs(doors=[due]))
    assert [i.text for i in items] == ["Garage door open {since}"]
    assert items[0].since == due.since


def test_door_threshold_is_a_setting() -> None:
    door = DoorState("Garage door", True, NOW - timedelta(minutes=8))
    prefs = _only(doors=True).model_copy(update={"door_after_m": 5})
    assert len(_compose(prefs, inputs=Inputs(doors=[door]))) == 1


# ── rain ─────────────────────────────────────────────────────────────────────


def test_rain_nowcast_start() -> None:
    weather = {"minutely": _slots(NOW, [0, 0, 0.05, 0.6, 1.2])}
    found = rain_start(NOW, weather)
    assert found == (NOW + timedelta(minutes=45), True)
    items = _compose(_only(rain=True), weather=weather)
    assert [i.text for i in items] == ["Rain around 3:45"]
    assert items[0].at == NOW + timedelta(minutes=45)


def test_no_rain_line_while_already_raining() -> None:
    weather = {"minutely": _slots(NOW, [0.5, 0.6, 1.2])}
    assert rain_start(NOW, weather) is None


def test_rain_beyond_two_hours_is_not_mentioned() -> None:
    weather = {"minutely": _slots(NOW, [0] * 9 + [2.0])}
    assert rain_start(NOW, weather) is None


def test_rain_hourly_fallback() -> None:
    weather = {"hourly": [{"precip": 10}, {"precip": 20}, {"precip": 70}]}
    items = _compose(_only(rain=True), weather=weather)
    assert [i.text for i in items] == ["Rain likely by 5:00"]


# ── countdowns ───────────────────────────────────────────────────────────────


def test_countdown_words_and_lead() -> None:
    cds = [
        Countdown(id="a", name="Anniversary", date="2019-11-17", yearly=True),
        Countdown(id="b", name="Trip", date="2026-11-14"),
        Countdown(id="c", name="Birthday", date="2020-12-25", yearly=True),
        Countdown(id="d", name="Party", date="2026-11-15", lead_days=0),
    ]
    items = _compose(_only(countdowns=True), countdowns=cds)
    assert [i.text for i in items] == ["Trip today", "Anniversary in 3 days"]


def test_countdown_yearly_rollover_and_past_one_off() -> None:
    today = date(2026, 11, 14)
    assert days_until(Countdown(id="x", name="N", date="2020-11-13", yearly=True), today) == 364
    assert days_until(Countdown(id="x", name="N", date="2026-11-13"), today) is None
    leap = Countdown(id="x", name="Leap", date="2024-02-29", yearly=True)
    assert days_until(leap, date(2027, 2, 27)) == 1  # Feb 28 in a common year
    assert days_until(leap, date(2028, 2, 27)) == 2  # Feb 29 in a leap year


# ── nice out ─────────────────────────────────────────────────────────────────


def _nice_weather(out_c: float = 20.0, dew_c: float = 10.0) -> dict[str, Any]:
    return {"current": {"tempC": out_c, "dewPointC": dew_c}, "minutely": _slots(NOW, [0] * 8)}


def test_nice_out() -> None:
    items = _compose(_only(nice_out=True), weather=_nice_weather(), indoor={"tempC": 23.5})
    assert [i.text for i in items] == ["Nice out · 68° outside, 74° in"]


@pytest.mark.parametrize(
    ("weather", "indoor", "now"),
    [
        (_nice_weather(dew_c=18), {"tempC": 23.5}, NOW),  # muggy
        (_nice_weather(out_c=28), {"tempC": 30}, NOW),  # hot
        (_nice_weather(), {"tempC": 20.5}, NOW),  # no cooler than inside
        (_nice_weather(), {"tempC": 23.5}, NOW.replace(hour=22)),  # late
    ],
)
def test_not_nice_out(weather: Any, indoor: Any, now: datetime) -> None:
    assert _compose(_only(nice_out=True), now=now, weather=weather, indoor=indoor) == []


def test_nice_out_rests_after_showing() -> None:
    kw: dict[str, Any] = {"weather": _nice_weather(), "indoor": {"tempC": 23.5}}
    shown = Inputs(nice_shown_at=NOW - timedelta(minutes=10))
    assert len(_compose(_only(nice_out=True), inputs=shown, **kw)) == 1
    rested = Inputs(nice_shown_at=NOW - timedelta(hours=1))
    assert _compose(_only(nice_out=True), inputs=rested, **kw) == []


# ── leave by ─────────────────────────────────────────────────────────────────


def _event(start: datetime, **kw: Any) -> dict[str, Any]:
    return {
        "id": "e1",
        "title": "Dentist",
        "start": start.isoformat(),
        "allDay": False,
        "location": "123 Main St",
        **kw,
    }


def test_leave_by() -> None:
    cal = {"week": [_event(NOW + timedelta(hours=1))]}
    drive = Inputs(drive_minutes={"123 Main St": 20})
    # leave at 15:30 (60 - 20 - 10 pad): shown from 14:45
    items = _compose(_only(leave_by=True), calendar=cal, inputs=drive)
    assert [i.text for i in items] == ["Leave by 3:30 for Dentist"]
    late = _compose(
        _only(leave_by=True), now=NOW + timedelta(minutes=40), calendar=cal, inputs=drive
    )
    assert [i.text for i in late] == ["Leave now for Dentist"]
    early = _compose(_only(leave_by=True), now=NOW - timedelta(hours=1), calendar=cal, inputs=drive)
    assert early == []


def test_leave_by_needs_a_drive_time_and_a_place() -> None:
    cal = {"week": [_event(NOW + timedelta(hours=1), location=None)]}
    assert _compose(_only(leave_by=True), calendar=cal) == []
    cal = {"week": [_event(NOW + timedelta(hours=1))]}
    assert _compose(_only(leave_by=True), calendar=cal) == []


# ── bedtime ──────────────────────────────────────────────────────────────────


def test_bedtime_line() -> None:
    night = NOW.replace(hour=21, minute=30)
    weather = {"forecast": [{}, {"highC": 22.2, "desc": "Partly Cloudy"}]}
    alarm = Inputs(next_alarm=(night + timedelta(hours=9)))
    items = _compose(_only(bedtime=True), now=night, weather=weather, inputs=alarm)
    assert [i.text for i in items] == ["Alarm 6:30 · Tomorrow 72°, partly cloudy"]


def test_bedtime_skips_when_only_weather_or_too_early() -> None:
    night = NOW.replace(hour=21, minute=30)
    weather = {"forecast": [{}, {"highC": 22.2, "desc": "Clear"}]}
    assert _compose(_only(bedtime=True), now=night, weather=weather) == []
    alarm = Inputs(next_alarm=NOW + timedelta(hours=9))
    assert _compose(_only(bedtime=True), weather=weather, inputs=alarm) == []


def test_bedtime_first_event() -> None:
    night = NOW.replace(hour=22)
    tomorrow9 = (night + timedelta(days=1)).replace(hour=9)
    cal = {"week": [_event(tomorrow9, title="Standup"), _event(tomorrow9.replace(hour=11))]}
    items = _compose(_only(bedtime=True), now=night, calendar=cal)
    assert [i.text for i in items] == ["First up 9:00 Standup"]


# ── ordering, switches, formatting ───────────────────────────────────────────


def test_priority_order_and_master_switch() -> None:
    door = DoorState("Garage door", True, NOW - timedelta(minutes=30))
    weather = {"minutely": _slots(NOW, [0, 1.0])}
    cds = [Countdown(id="a", name="Trip", date="2026-11-15")]
    prefs = GlancePrefs()
    items = _compose(prefs, weather=weather, countdowns=cds, inputs=Inputs(doors=[door]))
    assert [i.kind for i in items] == ["door", "rain", "countdown"]
    off = prefs.model_copy(update={"enabled": False})
    assert _compose(off, weather=weather, countdowns=cds, inputs=Inputs(doors=[door])) == []


def test_fmt_time() -> None:
    assert fmt_time(NOW.replace(hour=0, minute=5), "12h") == "12:05"
    assert fmt_time(NOW.replace(hour=16, minute=5), "24h") == "16:05"


# ── service + API ────────────────────────────────────────────────────────────


async def test_service_publishes_only_on_change(tmp_path: Any) -> None:
    import httpx

    from pinedaview.config import Settings
    from pinedaview.stores import StoreRegistry

    stores = StoreRegistry()
    seen: list[str] = []
    stores.on_change(seen.append)
    prefs = HouseholdPrefs(countdowns=[Countdown(id="a", name="Trip", date="2026-11-15")])
    async with httpx.AsyncClient() as http:
        svc = GlanceService(Settings(state_dir=tmp_path), stores, http, lambda: prefs)
        items = await svc.refresh(NOW)
        await svc.refresh(NOW + timedelta(minutes=1))
    assert [i.text for i in items] == ["Trip tomorrow"]
    assert seen == ["glance"]
    snap = stores.get("glance").snapshot()  # type: ignore[union-attr]
    assert snap is not None and snap.value[0]["text"] == "Trip tomorrow"


async def test_countdowns_api_round_trip(client: Any, runtime: Any) -> None:
    r = await client.post(
        "/api/countdowns", json={"name": "Anniversary", "date": "2019-06-01", "yearly": True}
    )
    assert r.status_code == 201
    made = r.json()
    assert made["name"] == "Anniversary" and isinstance(made["days"], int)
    assert (await client.post("/api/countdowns", json={"name": "", "date": "x"})).status_code == 422
    r = await client.patch(f"/api/countdowns/{made['id']}", json={"lead_days": 14})
    assert r.json()["lead_days"] == 14 and r.json()["yearly"] is True
    listed = (await client.get("/api/countdowns")).json()
    assert [c["id"] for c in listed] == [made["id"]]
    # saved with the household, so it survives a restart (and the standby sync)
    from pinedaview.household import load_household

    assert load_household(runtime.settings).countdowns[0].lead_days == 14
    assert (await client.delete(f"/api/countdowns/{made['id']}")).status_code == 204
    assert (await client.delete(f"/api/countdowns/{made['id']}")).status_code == 404
    assert (await client.get("/api/countdowns")).json() == []


async def test_glance_prefs_api(client: Any, runtime: Any) -> None:
    prefs = (await client.get("/api/glance")).json()
    assert prefs["enabled"] is True and prefs["door_after_m"] == 20
    prefs.update(nice_out=False, music_colours=False)
    assert (await client.put("/api/glance", json=prefs)).status_code == 200
    assert runtime.household.glance.nice_out is False
    got = (await client.get("/api/view")).json()
    assert got["prefs"]["music_colours"] is False and got["prefs"]["glance"] is True


async def test_service_reads_doors_alarms_and_drive_times(tmp_path: Any) -> None:
    import httpx

    from pinedaview.config import Settings
    from pinedaview.stores import StoreRegistry

    token = tmp_path / "ha.env"
    token.write_text("HA_TOKEN=abc\n")
    calls: list[str] = []

    def answer(request: httpx.Request) -> httpx.Response:
        calls.append(request.url.host + request.url.path)
        if request.url.path.startswith("/api/states/"):
            assert request.headers["Authorization"] == "Bearer abc"
            since = (NOW - timedelta(minutes=30)).isoformat()
            return httpx.Response(200, json={"state": "on", "last_changed": since})
        if request.url.path == "/alarms":
            fires = (NOW.replace(hour=21) + timedelta(hours=9)).timestamp()
            return httpx.Response(200, json={"alarms": [{"kind": "alarm", "fires_at": fires}]})
        if request.url.path == "/search":
            return httpx.Response(200, json=[{"lat": "29.7", "lon": "-95.4"}])
        if request.url.path.startswith("/route/"):
            return httpx.Response(200, json={"routes": [{"duration": 1200}]})
        return httpx.Response(404)

    settings = Settings(
        state_dir=tmp_path,
        location={"query": "29.81,-95.56"},
        cameras={"ha_url": "http://ha.test", "ha_token_file": str(token)},
        antigua={"url": "http://antigua.test"},
        glance={"doors": {"garage": "binary_sensor.g"}, "door_titles": {"garage": "Garage door"}},
    )
    stores = StoreRegistry()
    night = NOW.replace(hour=21)
    event = _event(night + timedelta(hours=1))
    stores.get_or_create("calendar", stale_after_s=60).publish({"week": [event]})
    async with httpx.AsyncClient(transport=httpx.MockTransport(answer)) as http:
        svc = GlanceService(settings, stores, http, HouseholdPrefs)
        svc._locate_pause = 0
        items = await svc.refresh(night)
        again = await svc.refresh(night)
    texts = [i.text for i in items]
    assert texts[0] == "Garage door open {since}"
    assert "Leave by 9:30 for Dentist" in texts
    assert any(t.startswith("Alarm 6:00") for t in texts)
    assert [i.text for i in again] == texts
    # cached: one geocode and one route, however often it refreshes
    assert sum(c.endswith("/search") for c in calls) == 1
    assert sum("/route/" in c for c in calls) == 1
    assert (tmp_path / "geocode_cache.json").exists()


def test_album_art_gives_a_glass_tint() -> None:
    import io

    from PIL import Image

    from pinedaview.photos import image_tint

    buf = io.BytesIO()
    Image.new("RGB", (64, 64), (200, 40, 40)).save(buf, "JPEG")
    tint = image_tint(buf.getvalue())
    assert tint is not None and tint.startswith("#")
    assert image_tint(b"not an image") is None

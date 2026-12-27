# SPDX-License-Identifier: Apache-2.0
"""The glance line: one quiet line under the Photo Clock that's there only
while something is worth a look — a door left open, when to leave, rain on
its way, a date coming up, a nice evening, tomorrow at bedtime.

``compose`` is pure (everything it needs is handed in) so each rule is easy
to test. ``GlanceService`` gathers what isn't in a store — door sensors from
Home Assistant, the next alarm from Antigua, drive times from OpenStreetMap —
once a minute and publishes the ``glance`` store, which every screen gets
(view.py). The client shows one item at a time, highest priority first, and
fills ``{since}`` with how long ago ``since`` was ("25 min"), so the text
itself only changes when something does.
"""

from __future__ import annotations

import asyncio
import calendar as _calendar
import contextlib
import json
import logging
import time
import urllib.parse
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from typing import Any, Literal

import httpx
from pydantic import BaseModel

from pinedaview.alarms import AntiguaError, call_any
from pinedaview.cameras import read_ha_token
from pinedaview.config import Settings
from pinedaview.household import Countdown, GlancePrefs, HouseholdPrefs
from pinedaview.stores import StoreRegistry
from pinedaview.sun import resolve_coords

logger = logging.getLogger(__name__)

STORE = "glance"

Kind = Literal["door", "leave", "rain", "countdown", "nice", "bedtime"]
_PRIORITY: dict[str, int] = {
    "door": 1,
    "leave": 2,
    "rain": 3,
    "countdown": 4,
    "nice": 5,
    "bedtime": 6,
}

# A door open longer than this was left open on purpose (or its sensor is
# stuck): saying so all day would be the nagging this line must never do.
STUCK_AFTER = timedelta(hours=12)
LEAVE_LOOKAHEAD = timedelta(hours=3)
LEAVE_SHOW_BEFORE = timedelta(minutes=45)
RAIN_LOOKAHEAD = timedelta(minutes=120)
RAIN_WET_MM = 0.2
"""15-minute rain amount that counts as rain starting."""
RAIN_DRY_MM = 0.1
NICE_SHOW = timedelta(minutes=30)
NICE_REST = timedelta(hours=3)
ALARM_LOOKAHEAD = timedelta(hours=14)


class GlanceItem(BaseModel):
    kind: Kind
    key: str
    """Stable while it's the same thing (the client keys its fade on it)."""
    text: str
    """What to show. ``{since}`` is filled in by the client from ``since``."""
    priority: int
    since: datetime | None = None
    at: datetime | None = None
    """When it happens: rain starting (the radar flash reads it), leave time."""


@dataclass
class DoorState:
    title: str
    open: bool
    since: datetime | None


@dataclass
class Inputs:
    """What ``compose`` reads that isn't a store."""

    doors: list[DoorState] = field(default_factory=list)
    next_alarm: datetime | None = None
    drive_minutes: dict[str, int] = field(default_factory=dict)
    """Event location → minutes of driving from home."""
    nice_shown_at: datetime | None = None


# ── formatting ───────────────────────────────────────────────────────────────


def fmt_time(moment: datetime, time_format: str) -> str:
    if time_format == "24h":
        return moment.strftime("%H:%M")
    hour = moment.hour % 12 or 12
    return f"{hour}:{moment.minute:02d}"


def _temp(c: float | None, units: str) -> str:
    if c is None:
        return ""
    return f"{round(c * 9 / 5 + 32) if units == 'imperial' else round(c)}°"


def _c_to_f(c: float) -> float:
    return c * 9 / 5 + 32


# ── rules ────────────────────────────────────────────────────────────────────


def _door_items(now: datetime, doors: list[DoorState], after_m: int) -> list[GlanceItem]:
    out = []
    for door in doors:
        if not door.open or door.since is None:
            continue
        open_for = now - door.since
        if open_for < timedelta(minutes=after_m) or open_for > STUCK_AFTER:
            continue
        out.append(
            GlanceItem(
                kind="door",
                key=f"door:{door.title}",
                text=f"{door.title} open {{since}}",
                priority=_PRIORITY["door"],
                since=door.since,
            )
        )
    return out


def _parse_local(value: Any, tz: Any) -> datetime | None:
    if not isinstance(value, str):
        return None
    try:
        moment = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    return moment.replace(tzinfo=tz) if moment.tzinfo is None else moment.astimezone(tz)


def calendar_events(calendar: Any) -> list[dict[str, Any]]:
    """Every distinct event in the calendar store (its views overlap)."""
    if not isinstance(calendar, dict):
        return []
    seen: dict[str, dict[str, Any]] = {}
    for view in ("next12h", "today", "week"):
        for event in calendar.get(view) or []:
            if isinstance(event, dict):
                seen.setdefault(f"{event.get('id')}|{event.get('start')}", event)
    return list(seen.values())


def upcoming_with_place(now: datetime, calendar: Any) -> list[dict[str, Any]]:
    """Timed events with a location starting within the look-ahead."""
    out = []
    for event in calendar_events(calendar):
        if event.get("allDay") or event.get("declined") or not event.get("location"):
            continue
        start = _parse_local(event.get("start"), now.tzinfo)
        if start is not None and now < start <= now + LEAVE_LOOKAHEAD:
            out.append(event)
    return out


def _leave_items(
    now: datetime, calendar: Any, drive: dict[str, int], pad_m: int, tf: str
) -> list[GlanceItem]:
    out = []
    for event in upcoming_with_place(now, calendar):
        minutes = drive.get(str(event["location"]))
        start = _parse_local(event.get("start"), now.tzinfo)
        if minutes is None or start is None:
            continue
        leave = start - timedelta(minutes=minutes + pad_m)
        if not (leave - LEAVE_SHOW_BEFORE <= now < start):
            continue
        title = str(event.get("title") or "").strip()
        words = "Leave now" if now >= leave else f"Leave by {fmt_time(leave, tf)}"
        out.append(
            GlanceItem(
                kind="leave",
                key=f"leave:{event.get('id')}:{event.get('start')}",
                text=f"{words} for {title}" if title else words,
                priority=_PRIORITY["leave"],
                at=leave,
            )
        )
    return out[:1]


def _slots(now: datetime, weather: dict[str, Any]) -> list[tuple[datetime, float]]:
    out = []
    for slot in weather.get("minutely") or []:
        if isinstance(slot, dict):
            t = _parse_local(slot.get("iso"), now.tzinfo)
            if t is not None:
                out.append((t, float(slot.get("mm") or 0)))
    return out


def raining(now: datetime, weather: Any) -> bool:
    if not isinstance(weather, dict):
        return False
    slots = _slots(now, weather)
    if slots:
        return any(t <= now < t + timedelta(minutes=15) and mm >= RAIN_DRY_MM for t, mm in slots)
    hourly = weather.get("hourly") or []
    return bool(hourly) and isinstance(hourly[0], dict) and int(hourly[0].get("precip") or 0) >= 60


def rain_start(now: datetime, weather: Any) -> tuple[datetime, bool] | None:
    """When rain starts within the look-ahead while it's dry now, and whether
    that's the 15-minute nowcast (True) or only the hourly chance (False)."""
    if not isinstance(weather, dict):
        return None
    timed = _slots(now, weather)
    if timed:
        if raining(now, weather):
            return None
        for t, mm in timed:
            if t > now and t <= now + RAIN_LOOKAHEAD and mm >= RAIN_WET_MM:
                return t, True
        return None
    hourly = [h for h in weather.get("hourly") or [] if isinstance(h, dict)]
    if len(hourly) < 2 or int(hourly[0].get("precip") or 0) >= 30:
        return None
    for ahead, slot in enumerate(hourly[1:3], start=1):
        if int(slot.get("precip") or 0) >= 60:
            return now.replace(minute=0, second=0, microsecond=0) + timedelta(hours=ahead), False
    return None


def _rain_items(now: datetime, weather: Any, tf: str) -> list[GlanceItem]:
    found = rain_start(now, weather)
    if found is None:
        return []
    at, nowcast = found
    text = f"{'Rain around' if nowcast else 'Rain likely by'} {fmt_time(at, tf)}"
    return [
        GlanceItem(
            kind="rain",
            key=f"rain:{at.isoformat()}",
            text=text,
            priority=_PRIORITY["rain"],
            at=at,
        )
    ]


def next_occurrence(countdown: Countdown, today: date) -> date | None:
    try:
        y, m, d = (int(p) for p in countdown.date.split("-"))
        base = date(y, m, d)
    except ValueError:
        return None
    if not countdown.yearly:
        return base if base >= today else None
    for year in (today.year, today.year + 1):
        day = d if (m, d) != (2, 29) or _calendar.isleap(year) else 28
        when = date(year, m, day)
        if when >= today:
            return when
    return None


def days_until(countdown: Countdown, today: date) -> int | None:
    when = next_occurrence(countdown, today)
    return (when - today).days if when is not None else None


def countdown_words(name: str, days: int) -> str:
    if days == 0:
        return f"{name} today"
    if days == 1:
        return f"{name} tomorrow"
    return f"{name} in {days} days"


def _countdown_items(now: datetime, countdowns: list[Countdown]) -> list[GlanceItem]:
    out = []
    today = now.date()
    for cd in countdowns:
        days = days_until(cd, today)
        if days is None or days > cd.lead_days:
            continue
        out.append(
            GlanceItem(
                kind="countdown",
                key=f"countdown:{cd.id}:{days}",
                text=countdown_words(cd.name, days),
                priority=_PRIORITY["countdown"],
            )
        )
    out.sort(key=lambda item: item.key.rsplit(":", 1)[1].zfill(3))
    return out


def nice_out(now: datetime, weather: Any, indoor: Any) -> tuple[float, float] | None:
    """(outdoor °C, indoor °C) when opening the windows would be nice."""
    if not (9 <= now.hour < 20) or not isinstance(weather, dict) or not isinstance(indoor, dict):
        return None
    cur = weather.get("current") or {}
    out_c, dew_c, in_c = cur.get("tempC"), cur.get("dewPointC"), indoor.get("tempC")
    if out_c is None or dew_c is None or in_c is None:
        return None
    out_f, in_f = _c_to_f(float(out_c)), _c_to_f(float(in_c))
    if not (60 <= out_f <= 76) or _c_to_f(float(dew_c)) >= 60 or in_f - out_f < 3:
        return None
    if raining(now, weather) or rain_start(now, weather) is not None:
        return None
    return float(out_c), float(in_c)


def _nice_items(
    now: datetime, weather: Any, indoor: Any, units: str, shown_at: datetime | None
) -> list[GlanceItem]:
    if shown_at is not None and NICE_SHOW <= now - shown_at < NICE_SHOW + NICE_REST:
        return []
    temps = nice_out(now, weather, indoor)
    if temps is None:
        return []
    out_c, in_c = temps
    return [
        GlanceItem(
            kind="nice",
            key="nice",
            text=f"Nice out · {_temp(out_c, units)} outside, {_temp(in_c, units)} in",
            priority=_PRIORITY["nice"],
        )
    ]


def in_bedtime(now: datetime, start: str) -> bool:
    try:
        hh, mm = (int(p) for p in start.split(":"))
    except ValueError:
        return False
    return now.hour * 60 + now.minute >= hh * 60 + mm


def _first_event_tomorrow(now: datetime, calendar: Any) -> tuple[datetime, str] | None:
    tomorrow = now.date() + timedelta(days=1)
    best: tuple[datetime, str] | None = None
    for event in calendar_events(calendar):
        if event.get("allDay") or event.get("declined"):
            continue
        start = _parse_local(event.get("start"), now.tzinfo)
        if start is None or start.date() != tomorrow:
            continue
        if best is None or start < best[0]:
            best = (start, str(event.get("title") or "").strip())
    return best


def _bedtime_items(
    now: datetime,
    prefs: GlancePrefs,
    weather: Any,
    calendar: Any,
    next_alarm: datetime | None,
    units: str,
    tf: str,
) -> list[GlanceItem]:
    if not in_bedtime(now, prefs.bedtime_start):
        return []
    parts: list[str] = []
    if next_alarm is not None and now < next_alarm <= now + ALARM_LOOKAHEAD:
        parts.append(f"Alarm {fmt_time(next_alarm.astimezone(now.tzinfo), tf)}")
    days = weather.get("forecast") if isinstance(weather, dict) else None
    if isinstance(days, list) and len(days) > 1 and isinstance(days[1], dict):
        high = _temp(days[1].get("highC"), units)
        desc = str(days[1].get("desc") or "").lower()
        if high:
            parts.append(f"Tomorrow {high}{', ' + desc if desc else ''}")
    first = _first_event_tomorrow(now, calendar)
    if first is not None:
        start, title = first
        parts.append(f"First up {fmt_time(start, tf)}{' ' + title if title else ''}")
    if next_alarm is None and first is None:
        return []  # the weather alone isn't worth a line at bedtime
    return [
        GlanceItem(
            kind="bedtime",
            key="bedtime:" + now.date().isoformat(),
            text=" · ".join(parts),
            priority=_PRIORITY["bedtime"],
        )
    ]


def compose(
    now: datetime,
    *,
    prefs: GlancePrefs,
    countdowns: list[Countdown],
    weather: Any,
    calendar: Any,
    indoor: Any,
    inputs: Inputs,
    units: str = "imperial",
    time_format: str = "12h",
    leave_pad_m: int = 10,
) -> list[GlanceItem]:
    """Everything worth a glance right now, most important first."""
    if not prefs.enabled:
        return []
    items: list[GlanceItem] = []
    if prefs.doors:
        items += _door_items(now, inputs.doors, prefs.door_after_m)
    if prefs.leave_by:
        items += _leave_items(now, calendar, inputs.drive_minutes, leave_pad_m, time_format)
    if prefs.rain:
        items += _rain_items(now, weather, time_format)
    if prefs.countdowns:
        items += _countdown_items(now, countdowns)
    if prefs.nice_out:
        items += _nice_items(now, weather, indoor, units, inputs.nice_shown_at)
    if prefs.bedtime:
        items += _bedtime_items(
            now, prefs, weather, calendar, inputs.next_alarm, units, time_format
        )
    items.sort(key=lambda item: item.priority)
    return items


# ── the service ──────────────────────────────────────────────────────────────

_ALARM_TTL_S = 300
_DRIVE_TTL_S = 1800
_GEOCODE_FILE = "geocode_cache.json"


class GlanceService:
    """Recomputes the glance line once a minute (and right after a setting
    changes) and publishes it as the ``glance`` store."""

    def __init__(
        self,
        settings: Settings,
        stores: StoreRegistry,
        http: httpx.AsyncClient,
        household: Callable[[], HouseholdPrefs],
        interval_s: float = 60.0,
    ) -> None:
        self._settings = settings
        self._stores = stores
        self._http = http
        self._household = household
        self._interval_s = interval_s
        self._token = read_ha_token(settings.cameras) if settings.cameras.ha_url else None
        self._alarm: tuple[float, datetime | None] | None = None
        self._drive: dict[str, tuple[float, int | None]] = {}
        self._geocode: dict[str, list[float] | None] | None = None
        self._nice_shown_at: datetime | None = None
        self._last: Any = None
        self._wake = asyncio.Event()
        self._lock = asyncio.Lock()
        self._locate_pause = 1.0
        """Nominatim's one-request-a-second rule (0 in tests)."""

    def poke(self) -> None:
        """Recompute now (a countdown or setting just changed)."""
        self._wake.set()

    async def run(self) -> None:
        while True:
            try:
                await self.refresh()
            except Exception:  # never let one bad minute stop the line
                logger.exception("glance refresh failed")
            self._wake.clear()
            with contextlib.suppress(TimeoutError):
                await asyncio.wait_for(self._wake.wait(), timeout=self._interval_s)

    def _value(self, key: str) -> Any:
        store = self._stores.get(key)
        snap = store.snapshot() if store is not None else None
        return snap.value if snap is not None else None

    async def refresh(self, now: datetime | None = None) -> list[GlanceItem]:
        async with self._lock:
            moment = now or datetime.now().astimezone()
            household = self._household()
            prefs = household.glance
            calendar = self._value("calendar")
            inputs = Inputs(nice_shown_at=self._nice_shown_at)
            if prefs.enabled and prefs.doors:
                inputs.doors = await self._doors()
            if prefs.enabled and prefs.bedtime and in_bedtime(moment, prefs.bedtime_start):
                inputs.next_alarm = await self._next_alarm()
            if prefs.enabled and prefs.leave_by and self._settings.glance.routing:
                inputs.drive_minutes = await self._drives(upcoming_with_place(moment, calendar))
            items = compose(
                moment,
                prefs=prefs,
                countdowns=household.countdowns,
                weather=self._value("weather"),
                calendar=calendar,
                indoor=self._value("indoorClimate"),
                inputs=inputs,
                units=self._settings.units,
                time_format=household.time_format,
                leave_pad_m=self._settings.glance.leave_pad_m,
            )
            rested = (
                self._nice_shown_at is None or moment - self._nice_shown_at >= NICE_SHOW + NICE_REST
            )
            if rested and any(i.kind == "nice" for i in items):
                self._nice_shown_at = moment
            value = [i.model_dump(mode="json") for i in items]
            if value != self._last:
                self._last = value
                self._stores.get_or_create(STORE, stale_after_s=600).publish(value)
                self._stores.notify(STORE)
            return items

    # Home Assistant door sensors

    async def _doors(self) -> list[DoorState]:
        cfg = self._settings.glance
        ha = self._settings.cameras.ha_url
        if not cfg.doors or not ha or not self._token:
            return []
        out = []
        for name, entity in cfg.doors.items():
            title = cfg.door_titles.get(name) or name.replace("_", " ").capitalize()
            try:
                resp = await self._http.get(
                    f"{ha}/api/states/{entity}",
                    headers={"Authorization": f"Bearer {self._token}"},
                    timeout=8,
                )
                resp.raise_for_status()
                row = resp.json()
            except (httpx.HTTPError, ValueError) as exc:
                logger.debug("glance: door %s unreadable: %s", name, exc)
                continue
            since = None
            if isinstance(row.get("last_changed"), str):
                try:
                    since = datetime.fromisoformat(row["last_changed"])
                except ValueError:
                    since = None
            out.append(DoorState(title=title, open=row.get("state") == "on", since=since))
        return out

    # Antigua's next alarm

    async def _next_alarm(self) -> datetime | None:
        if self._alarm is not None and time.monotonic() - self._alarm[0] < _ALARM_TTL_S:
            return self._alarm[1]
        antigua = self._settings.antigua
        found: datetime | None = None
        try:
            rows = (
                await call_any(self._http, [antigua.url, antigua.fallback_url], "GET", "/alarms")
            )["alarms"]
            times = [
                float(r["fires_at"])
                for r in rows
                if r.get("kind") == "alarm" and r.get("enabled", True) and r.get("fires_at")
            ]
            if times:
                found = datetime.fromtimestamp(min(times)).astimezone()
        except (AntiguaError, KeyError, TypeError, ValueError) as exc:
            logger.debug("glance: no alarms from Antigua: %s", exc)
        self._alarm = (time.monotonic(), found)
        return found

    # Drive times (OpenStreetMap)

    def _geocodes(self) -> dict[str, list[float] | None]:
        if self._geocode is None:
            try:
                raw = json.loads((self._settings.state_dir / _GEOCODE_FILE).read_text())
                self._geocode = raw if isinstance(raw, dict) else {}
            except (OSError, json.JSONDecodeError):
                self._geocode = {}
        return self._geocode

    async def _locate(self, address: str) -> list[float] | None:
        cache = self._geocodes()
        if address in cache:
            return cache[address]
        url = f"{self._settings.glance.nominatim_url}/search?" + urllib.parse.urlencode(
            {"q": address, "format": "json", "limit": 1}
        )
        point: list[float] | None = None
        try:
            resp = await self._http.get(
                url, headers={"User-Agent": "PinedaView/glance"}, timeout=10
            )
            resp.raise_for_status()
            rows = resp.json()
            if rows:
                point = [float(rows[0]["lat"]), float(rows[0]["lon"])]
        except (httpx.HTTPError, ValueError, KeyError, TypeError) as exc:
            logger.debug("glance: can't place %r: %s", address, exc)
            return None  # not cached: try again next time
        cache[address] = point
        try:
            path = self._settings.state_dir / _GEOCODE_FILE
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(cache))
        except OSError:
            pass
        await asyncio.sleep(self._locate_pause)
        return point

    async def _drives(self, events: list[dict[str, Any]]) -> dict[str, int]:
        home = resolve_coords(self._settings, self._stores)
        out: dict[str, int] = {}
        if home is None:
            return out
        for event in events:
            address = str(event["location"])
            cached = self._drive.get(address)
            if cached is not None and time.monotonic() - cached[0] < _DRIVE_TTL_S:
                if cached[1] is not None:
                    out[address] = cached[1]
                continue
            point = await self._locate(address)
            minutes: int | None = None
            if point is not None:
                coords = f"{home[1]},{home[0]};{point[1]},{point[0]}"
                try:
                    resp = await self._http.get(
                        f"{self._settings.glance.osrm_url}/route/v1/driving/{coords}",
                        params={"overview": "false"},
                        headers={"User-Agent": "PinedaView/glance"},
                        timeout=10,
                    )
                    resp.raise_for_status()
                    minutes = round(float(resp.json()["routes"][0]["duration"]) / 60)
                except (httpx.HTTPError, ValueError, KeyError, IndexError, TypeError) as exc:
                    logger.debug("glance: no route to %r: %s", address, exc)
            self._drive[address] = (time.monotonic(), minutes)
            if minutes is not None:
                out[address] = minutes

        return out

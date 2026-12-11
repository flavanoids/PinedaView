# SPDX-License-Identifier: Apache-2.0
"""Logging setup — plain text for a terminal, JSON for a service log."""

from __future__ import annotations

import contextvars
import json
import logging
import re
import sys
from typing import Any

_RESERVED = frozenset(logging.makeLogRecord({}).__dict__)

request_id: contextvars.ContextVar[str] = contextvars.ContextVar("request_id", default="")


class RequestIdFilter(logging.Filter):
    """Stamp every record with the current request's correlation id (if any)."""

    def filter(self, record: logging.LogRecord) -> bool:
        rid = request_id.get()
        if rid:
            record.req_id = rid
        return True


_ACCESS = re.compile(r'"([A-Z]+) (\S+) HTTP/[\d.]+" (\d{3})')

# Requests a healthy house makes all day, every few seconds, that say
# nothing when they succeed. Each is a regular expression on the path (the
# query string dropped), with the methods it covers.
_ROUTINE: tuple[tuple[frozenset[str], re.Pattern[str]], ...] = tuple(
    (frozenset(methods), re.compile(path))
    for methods, path in (
        # Health probes (kiosks, the standby's witness, Gatus).
        ({"GET", "HEAD"}, r"/api/health"),
        # The app shell and its files, fetched on every screen load.
        ({"GET", "HEAD"}, r"/(|index\.html|sw\.js|registerSW\.js|manifest\.webmanifest)"),
        # (Not the entry bundle, index-*.js: fetched once per screen load,
        # it's how to tell a screen loaded a new build; docs/DEBUGGING.md.)
        (
            {"GET", "HEAD"},
            r"/(assets/(?!index-[^/]*\.js$).+|workbox-.+\.js|pwa-.+\.png|favicon\..+)",
        ),
        # Pictures and clips the screens show: a photo every swipe, a
        # clip every few seconds, the album cover, camera stills.
        ({"GET", "HEAD"}, r"/api/photos/[^/]+(/(mask|subject|display|thumb|motion))?"),
        ({"GET", "HEAD"}, r"/api/music-videos(/[^/]+/[^/]+)?"),
        ({"GET", "HEAD"}, r"/api/nowplaying/cover"),
        ({"GET", "HEAD"}, r"/api/(home-cams|cams)/.+"),
        ({"GET", "HEAD"}, r"/api/takeover/images/.+"),
        # Polls: the update status, what's showing (a voice assistant asks).
        ({"GET"}, r"/api/system/update"),
        ({"GET"}, r"/api/now-showing(/motion)?"),
        # The Pi's pad-sleep watching for a game to end (every 2 s: at 5 s its
        # idle connection races uvicorn's 5 s keep-alive and the kiosk's nginx
        # fails over to the standby).
        ({"GET"}, r"/api/takeover"),
        # Screens reporting what they show and how they're sized.
        ({"POST"}, r"/api/now-showing(/look|/motion)?"),
        ({"PUT"}, r"/api/display/viewport"),
        # A screen saying its dashboard is up (a peek past the held clock).
        ({"POST"}, r"/api/display/awake"),
    )
)


class AccessLogFilter(logging.Filter):
    """Leave routine successful requests out of uvicorn's access log at INFO,
    so the journal holds what's worth reading: every other request, and any
    request at all that fails (4xx, 5xx). A kiosk alone makes several such
    requests a second at times (photos, clips, polls); see _ROUTINE. At
    DEBUG the filter isn't installed and everything is logged
    (docs/DEBUGGING.md)."""

    def filter(self, record: logging.LogRecord) -> bool:
        m = _ACCESS.search(record.getMessage())
        if not m:
            return True
        method, target, status = m.group(1), m.group(2), int(m.group(3))
        if not (200 <= status < 300 or status == 304):
            return True
        path = target.split("?", 1)[0]
        return not any(
            method in methods and pattern.fullmatch(path) for methods, pattern in _ROUTINE
        )


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "ts": self.formatTime(record, "%Y-%m-%dT%H:%M:%S%z"),
            "level": record.levelname,
            "logger": record.name,
            "msg": record.getMessage(),
        }
        if record.exc_info:
            payload["exc"] = self.formatException(record.exc_info)
        rid = request_id.get()
        if rid:
            payload["req_id"] = rid
        for key, value in record.__dict__.items():
            if key not in _RESERVED and not key.startswith("_"):
                payload[key] = value
        return json.dumps(payload, default=str)


def configure_logging(*, level: str = "INFO", json_output: bool = False) -> None:
    handler = logging.StreamHandler(sys.stderr)
    if json_output:
        handler.setFormatter(JsonFormatter())
    else:
        handler.setFormatter(
            logging.Formatter("%(asctime)s  %(levelname)-7s %(name)s  %(message)s", "%H:%M:%S")
        )
    handler.addFilter(RequestIdFilter())
    root = logging.getLogger()
    root.handlers.clear()
    root.addHandler(handler)
    root.setLevel(level.upper())
    if level.upper() != "DEBUG":
        logging.getLogger("httpx").setLevel(logging.WARNING)
        logging.getLogger("uvicorn.access").addFilter(AccessLogFilter())

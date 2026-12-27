# SPDX-License-Identifier: Apache-2.0
from __future__ import annotations

import json
import logging
import sys

import pytest

from pinedaview.logging_config import JsonFormatter, configure_logging


def test_json_formatter_emits_parseable_lines() -> None:
    record = logging.makeLogRecord(
        {"name": "x", "levelname": "INFO", "msg": "hello %s", "args": ("world",)}
    )
    record.provider = "weather"
    payload = json.loads(JsonFormatter().format(record))
    assert payload["msg"] == "hello world"
    assert payload["level"] == "INFO"
    assert payload["provider"] == "weather"


def test_json_formatter_includes_exception() -> None:
    try:
        raise ValueError("boom")
    except ValueError:
        record = logging.LogRecord("x", logging.ERROR, __file__, 1, "failed", None, sys.exc_info())
    assert "ValueError: boom" in json.loads(JsonFormatter().format(record))["exc"]


@pytest.mark.parametrize("as_json", [True, False])
def test_configure_logging_installs_one_handler(as_json: bool) -> None:
    configure_logging(level="DEBUG", json_output=as_json)
    root = logging.getLogger()
    assert len(root.handlers) == 1
    assert root.level == logging.DEBUG


def test_configure_logging_quiets_httpx_when_not_debug() -> None:
    configure_logging(level="INFO")
    assert logging.getLogger("httpx").level == logging.WARNING


def test_access_log_filter_drops_health_200() -> None:
    from pinedaview.logging_config import AccessLogFilter

    filt = AccessLogFilter()
    rec_suppress = logging.LogRecord(
        "uvicorn.access",
        logging.INFO,
        "",
        0,
        '192.168.1.161:1234 - "GET /api/health HTTP/1.1" 200',
        (),
        None,
    )
    rec_keep_500 = logging.LogRecord(
        "uvicorn.access",
        logging.WARNING,
        "",
        0,
        '192.168.1.161:1234 - "GET /api/health HTTP/1.1" 500',
        (),
        None,
    )
    rec_keep_other = logging.LogRecord(
        "uvicorn.access",
        logging.INFO,
        "",
        0,
        '192.168.1.161:1234 - "GET /api/status HTTP/1.1" 200',
        (),
        None,
    )
    assert not filt.filter(rec_suppress)
    assert filt.filter(rec_keep_500)
    assert filt.filter(rec_keep_other)


def test_access_log_filter_drops_routine_successes_only() -> None:
    from pinedaview.logging_config import AccessLogFilter

    filt = AccessLogFilter()

    def line(method: str, path: str, status: int) -> logging.LogRecord:
        return logging.LogRecord(
            "uvicorn.access",
            logging.INFO,
            "",
            0,
            '%s - "%s %s HTTP/%s" %d',
            ("192.168.1.161:1234", method, path, "1.1", status),
            None,
        )

    quiet = [
        ("GET", "/api/photos/beach.jpg?w=1280", 200),
        ("GET", "/api/photos/beach.jpg/mask", 200),
        ("GET", "/api/photos/beach.jpg/subject", 200),
        ("GET", "/api/photos/beach.jpg/display", 200),
        ("GET", "/api/music-videos", 200),
        ("GET", "/api/music-videos/sza/clip-3.mp4?v=2.17", 206),
        ("GET", "/assets/index-abc.css", 304),
        ("GET", "/assets/PhotoClock-abc.js", 200),
        ("GET", "/sw.js", 200),
        ("POST", "/api/now-showing/motion", 204),
        ("PUT", "/api/display/viewport", 204),
        ("GET", "/api/takeover", 200),
        ("POST", "/api/display/awake", 204),
    ]
    kept = [
        ("GET", "/api/photos", 200),  # the library list: a reload, not a poll
        ("GET", "/api/photos/beach.jpg", 404),
        ("POST", "/api/photos", 201),
        ("DELETE", "/api/music-videos/sza", 204),
        ("POST", "/api/music-videos/prefetch", 202),
        ("GET", "/api/music-videos", 500),
        ("PATCH", "/api/display", 200),
        ("GET", "/api/view", 200),
        ("PUT", "/api/takeover", 200),  # a game starting
        ("GET", "/assets/index-CBWbLIAA.js", 200),  # a screen loading a build
    ]
    for m, p, st in quiet:
        assert not filt.filter(line(m, p, st)), (m, p, st)
    for m, p, st in kept:
        assert filt.filter(line(m, p, st)), (m, p, st)

# SPDX-License-Identifier: Apache-2.0
"""Update status: a screen that read "checking" mid-run must hear when it ends."""

from __future__ import annotations

import asyncio
import json
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest

from pinedaview import updates
from pinedaview.config import Settings


def _write(settings: Settings, state: str, at: datetime) -> None:
    stamp = at.strftime("%Y-%m-%dT%H:%M:%SZ")  # the shell runner's format
    (settings.state_dir / updates.STATUS_FILENAME).write_text(
        json.dumps({"state": state, "last_checked_at": stamp, "updated_at": stamp})
    )


def test_fresh_checking_is_reported(settings: Settings) -> None:
    _write(settings, "checking", datetime.now(UTC))
    assert updates.get_update_status(settings).state == "checking"


@pytest.mark.parametrize("state,age", [("checking", 3), ("updating", 25)])
def test_stale_busy_state_reads_idle(settings: Settings, state: str, age: int) -> None:
    _write(settings, state, datetime.now(UTC) - timedelta(minutes=age))
    assert updates.get_update_status(settings).state == "idle"


async def test_watch_publishes_runner_writes(
    settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(updates, "_WATCH_SECONDS", 0.01)
    _write(settings, "checking", datetime.now(UTC))
    seen: list[dict[str, Any]] = []
    task = asyncio.create_task(updates.watch_update_status(settings, seen.append))
    try:
        await asyncio.sleep(0.05)
        assert seen == []  # nothing changed yet
        _write(settings, "idle", datetime.now(UTC))
        for _ in range(100):
            if seen:
                break
            await asyncio.sleep(0.01)
    finally:
        task.cancel()
    assert seen[-1]["type"] == "update_status"
    assert seen[-1]["status"]["state"] == "idle"

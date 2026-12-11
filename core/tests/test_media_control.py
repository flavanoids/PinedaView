# SPDX-License-Identifier: Apache-2.0
"""The kiosk speaker's transport controls (pinedaview.media_control) and
``POST /api/media/{action}``."""

from __future__ import annotations

import json
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

import httpx
import pytest
import pytest_asyncio
from asgi_lifespan import LifespanManager

from pinedaview.api import create_app
from pinedaview.config import load_settings
from pinedaview.media_control import MediaControl, MediaError
from pinedaview.runtime import Runtime, build_runtime

PID = "player-1"


class FakeMA:
    """Music Assistant's JSON API, as far as MediaControl uses it."""

    def __init__(self, state: str = "playing", item: bool = True) -> None:
        self.state, self.item, self.volume = state, item, 65
        self.sent: list[str] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        assert request.headers["Authorization"] == "Bearer tok"
        body = json.loads(request.content)
        cmd, args = body["command"], body["args"]
        self.sent.append(cmd)
        out: Any = None
        if cmd == "players/all":
            out = [
                {"player_id": "x", "display_name": "Den"},
                {"player_id": PID, "display_name": "Kitchen"},
            ]
        elif cmd == "player_queues/get":
            assert args["queue_id"] == PID
            out = {"state": self.state, "current_item": {"name": "song"} if self.item else None}
        elif cmd == "players/get":
            out = {"player_id": PID, "volume_level": self.volume}
        elif cmd == "players/cmd/volume_up":
            self.volume += 5
        elif cmd == "player_queues/pause":
            self.state = "paused"
        elif cmd == "player_queues/resume":
            self.state = "playing"
        return httpx.Response(200, json=out)


def control(ma: FakeMA) -> MediaControl:
    http = httpx.AsyncClient(transport=httpx.MockTransport(ma))
    return MediaControl("http://ma:8095", "Kitchen", "tok", http)


async def test_play_pause_toggles_ma_playback() -> None:
    ma = FakeMA("playing")
    mc = control(ma)
    assert (await mc.act("play_pause", speaker_playing=True))["state"] == "paused"
    assert "player_queues/pause" in ma.sent
    out = await mc.act("play_pause", speaker_playing=False)
    assert out == {"action": "play_pause", "state": "playing", "volume": 65}
    assert ma.sent.count("players/all") == 1  # the player id is kept


async def test_pause_only_pauses() -> None:
    ma = FakeMA("paused")
    assert (await control(ma).act("pause", speaker_playing=False))["state"] == "paused"
    assert "player_queues/resume" not in ma.sent
    ma = FakeMA("playing")
    assert (await control(ma).act("pause", speaker_playing=True))["state"] == "paused"


async def test_skip_and_volume() -> None:
    ma = FakeMA("playing")
    mc = control(ma)
    await mc.act("next", speaker_playing=True)
    assert "player_queues/next" in ma.sent
    assert (await mc.act("volume_up", speaker_playing=True))["volume"] == 70


async def test_a_phone_playing_is_left_alone() -> None:
    ma = FakeMA("idle")
    with pytest.raises(MediaError) as e:
        await control(ma).act("play_pause", speaker_playing=True)
    assert e.value.code == "elsewhere"
    assert not any(c.startswith("player_queues/") and c != "player_queues/get" for c in ma.sent)


async def test_nothing_queued() -> None:
    with pytest.raises(MediaError) as e:
        await control(FakeMA("idle", item=False)).act("next", speaker_playing=False)
    assert e.value.code == "nothing"


async def test_ma_away() -> None:
    def down(_r: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused")

    mc = MediaControl(
        "http://ma:8095", "Kitchen", "tok", httpx.AsyncClient(transport=httpx.MockTransport(down))
    )
    with pytest.raises(MediaError) as e:
        await mc.act("volume_up", speaker_playing=False)
    assert e.value.code == "away"


@pytest_asyncio.fixture
async def client(tmp_path: Path) -> AsyncIterator[tuple[httpx.AsyncClient, Runtime]]:
    settings = load_settings(
        overrides={
            "state_dir": tmp_path,
            "photos_dir": str(tmp_path / "photos"),
            "location": {"query": "Houston"},
            "api": {"db_path": str(tmp_path / "pineda.db")},
            "config_file": str(tmp_path / "config.toml"),
        }
    )
    runtime = build_runtime(settings, providers=[])
    app = create_app(runtime)
    async with LifespanManager(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as c:
            yield c, runtime


async def test_route(client: tuple[httpx.AsyncClient, Runtime]) -> None:
    c, runtime = client
    assert runtime.media is None
    r = await c.post("/api/media/play_pause")
    assert r.status_code == 404
    assert r.json()["detail"] == "media_off"
    assert (await c.post("/api/media/eject")).status_code == 422

    ma = FakeMA("idle")
    runtime.media = control(ma)
    runtime.stores.get_or_create("nowPlaying", stale_after_s=60).publish({"playing": True})
    r = await c.post("/api/media/play_pause")
    assert (r.status_code, r.json()["detail"]) == (409, "elsewhere")
    runtime.stores.get_or_create("nowPlaying", stale_after_s=60).publish({"playing": False})
    r = await c.post("/api/media/play_pause")
    assert r.status_code == 200
    assert r.json() == {"action": "play_pause", "state": "playing", "volume": 65}

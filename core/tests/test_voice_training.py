# SPDX-License-Identifier: Apache-2.0
"""Antigua's guided voice training card: the step changes in place, and the
kitchen mic's level reaches the screen."""

from __future__ import annotations

import asyncio
import json
from typing import Any

import httpx

from pinedaview.config import MqttConfig
from pinedaview.mqtt import VOICE_LEVEL_TOPIC, MqttBridge
from pinedaview.stores import StoreRegistry

_SPOTS = [
    {"label": "Arm's length", "total": 4, "wakes": 3, "done": 1, "state": "now"},
    {"label": "10 feet away", "total": 4, "wakes": 3, "done": 0, "state": "next"},
    {"label": "Across the room", "total": 4, "wakes": 3, "done": 0, "state": "next"},
]


def _card(stage: str = "wake", step_id: str = "a1", name: str = "Alex") -> dict[str, Any]:
    return {
        "kind": "voice_training",
        "name": name,
        "step": {"id": step_id, "stage": stage, "spot": 0, "spots": _SPOTS, "prompt": "Alexa"},
    }


async def test_steps_change_in_place(client: httpx.AsyncClient) -> None:
    shown = await client.put("/api/takeover", json={"card": _card(), "seconds": 600})
    assert shown.status_code == 200
    at = shown.json()["shown_at"]
    nxt = _card("sentence", "b2")
    nxt["step"]["prompt"] = "Set a timer for ten minutes."
    up = await client.patch("/api/takeover", json={"voice": nxt})
    assert up.status_code == 200
    got = (await client.get("/api/takeover")).json()
    assert got["shown_at"] == at  # same card: the screen doesn't replay its opening
    assert got["card"]["step"]["stage"] == "sentence"
    assert got["card"]["step"]["id"] == "b2"
    assert got["card"]["lang"] == "en"
    # A Spanish session: the language rides along with the step.
    es = _card("move", "")
    es["lang"] = "es"
    assert (await client.patch("/api/takeover", json={"voice": es})).status_code == 200
    assert (await client.get("/api/takeover")).json()["card"]["lang"] == "es"


async def test_train_my_voice_qr_then_take(client: httpx.AsyncClient) -> None:
    scan: dict[str, Any] = {
        "kind": "voice_training",
        "lang": "es",
        "step": {
            "stage": "scan",
            "prompt": "Entrena mi voz",
            "qr": "http://192.168.1.10:9395/rec/abcDEF123456",
        },
    }
    assert (
        await client.put("/api/takeover", json={"card": scan, "seconds": 3600})
    ).status_code == 200
    take = {
        "kind": "voice_training",
        "name": "Rosa",
        "lang": "es",
        "step": {"stage": "take", "prompt": "Grabando la voz de Rosa", "recording": True},
    }
    assert (await client.patch("/api/takeover", json={"voice": take})).status_code == 200
    got = (await client.get("/api/takeover")).json()["card"]["step"]
    assert got["stage"] == "take" and got["recording"] is True
    bad = {**scan, "step": {**scan["step"], "qr": "javascript:alert(1)"}}
    assert (await client.put("/api/takeover", json={"card": bad})).status_code == 422


async def test_a_voice_step_leaves_other_cards_alone(client: httpx.AsyncClient) -> None:
    alarm = {"kind": "alarm", "label": "Pasta", "fires_at": "2026-12-04T18:00:00Z"}
    await client.put("/api/takeover", json={"card": alarm, "seconds": 60})
    await client.patch("/api/takeover", json={"voice": _card()})
    assert (await client.get("/api/takeover")).json()["card"]["kind"] == "alarm"


class _Msg:
    def __init__(self, topic: str, payload: bytes, retain: bool = False) -> None:
        self.topic, self.payload, self.retain = topic, payload, retain


class _Client:
    def __init__(self) -> None:
        self.subscribed: list[str] = []

    def subscribe(self, topic: str) -> None:
        self.subscribed.append(topic)


class _Ok:
    is_failure = False


async def test_mic_level_is_relayed() -> None:
    got: list[dict[str, Any]] = []
    bridge = MqttBridge(MqttConfig(enabled=True), StoreRegistry(), on_voice_level=got.append)
    bridge._loop = asyncio.get_running_loop()
    client = _Client()
    bridge._on_connect(client, None, None, _Ok())
    assert VOICE_LEVEL_TOPIC in client.subscribed
    level = {"step": "a1", "level": 0.4, "voiced_s": 0.3}
    bridge._on_message(None, None, _Msg(VOICE_LEVEL_TOPIC, json.dumps(level).encode()))
    bridge._on_message(None, None, _Msg(VOICE_LEVEL_TOPIC, b"not json"))
    bridge._on_message(None, None, _Msg(VOICE_LEVEL_TOPIC, json.dumps(level).encode(), retain=True))
    await asyncio.sleep(0)
    assert got == [level]


def test_no_listener_no_subscription() -> None:
    bridge = MqttBridge(MqttConfig(enabled=True), StoreRegistry())
    client = _Client()
    bridge._on_connect(client, None, None, _Ok())
    assert client.subscribed == ["shairport/#"]

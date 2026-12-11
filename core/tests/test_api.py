# SPDX-License-Identifier: Apache-2.0
from __future__ import annotations

import asyncio
import json

import httpx

from pinedaview.runtime import Runtime


async def _pair(client: httpx.AsyncClient) -> str:
    resp = await client.get("/api/display")
    assert resp.status_code == 200
    device_id: str = resp.json()["id"]
    return device_id


async def test_health(client: httpx.AsyncClient) -> None:
    body = (await client.get("/api/health")).json()
    assert body["status"] == "ok"
    assert body["version"] == "v0"
    assert "weather" not in body["providers"]  # test runtime has no providers


async def test_view_model_shape(client: httpx.AsyncClient, runtime: Runtime) -> None:
    runtime.stores.get_or_create("moon", stale_after_s=100).publish({"phase": 0.5})
    device_id = await _pair(client)

    vm = (await client.get("/api/view")).json()
    assert vm["version"] == "v0"
    assert vm["device_id"] == device_id
    assert vm["state"] == "idle"
    assert vm["hero"]["kind"] == "card"
    # The runtime resolves each card's needs at startup, so the default stack
    # comes back minus the cards this test gives nothing to show: no photos
    # (photo) and no MQTT feed (now-playing).
    assert {c["id"] for c in vm["cards"]} | {vm["hero"]["card"]} == {
        "clock",
        "weather",
        "radar",
        "affirmation",
        "calendar",
    }


async def test_config_round_trip(client: httpx.AsyncClient) -> None:
    before = (await client.get("/api/config")).json()
    assert before["units"] == "imperial"

    after = (await client.post("/api/config", json={"units": "metric", "theme": "ocean"})).json()
    assert after["units"] == "metric"
    assert after["theme"] == "ocean"
    assert (await client.get("/api/config")).json()["theme"] == "ocean"


async def test_theme_apply_rejects_unknown(client: httpx.AsyncClient) -> None:
    assert (await client.post("/api/themes/apply", json={"name": "warm"})).status_code == 200
    assert (await client.post("/api/themes/apply", json={"name": "nope"})).status_code == 400


async def test_control_state_and_view_reflects_it(client: httpx.AsyncClient) -> None:
    assert (await client.post("/api/control/state", json={"playing": True})).status_code == 204
    assert (await client.get("/api/view")).json()["state"] == "playing"


async def test_device_patch(client: httpx.AsyncClient) -> None:
    resp = await client.patch("/api/display", json={"name": "Bedside"})
    assert resp.status_code == 200
    assert resp.json()["name"] == "Bedside"


async def test_timers(client: httpx.AsyncClient) -> None:
    created = (await client.post("/api/timers", json={"seconds": 60, "label": "Tea"})).json()
    assert created["label"] == "Tea"
    assert len((await client.get("/api/timers")).json()) == 1
    assert (await client.delete(f"/api/timers/{created['id']}")).status_code == 204
    assert (await client.delete("/api/timers/gone")).status_code == 404


def _parse_event(raw: str) -> dict[str, str]:
    fields: dict[str, str] = {}
    for line in raw.splitlines():
        if line.startswith(":") or not line:
            continue
        key, _, value = line.partition(": ")
        fields[key] = value
    return fields


async def test_stream_generator_emits_snapshot_then_delta(runtime: Runtime) -> None:
    from pinedaview.routes.display import _stream

    await runtime.devices.init()

    gen = _stream(runtime, touch=True)
    try:
        snapshot = _parse_event(await anext(gen))
        assert snapshot["event"] == "view"
        assert snapshot["id"] == "0"

        runtime.broadcaster.publish({"type": "config", "reason": "test"})
        await runtime.devices.update_display(brightness=0.5)
        runtime.broadcaster.publish({"type": "config", "reason": "test"})
        # The first push changed nothing, so the next event is the second one.
        delta = _parse_event(await asyncio.wait_for(anext(gen), timeout=1.0))
        assert delta["event"] == "view"
        assert delta["id"] == "1"
        assert json.loads(delta["data"])["brightness"] == 0.5
    finally:
        await gen.aclose()

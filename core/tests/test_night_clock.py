# SPDX-License-Identifier: Apache-2.0
from __future__ import annotations

import httpx
import pytest


async def test_night_clock_switches(client: httpx.AsyncClient) -> None:
    view = (await client.get("/api/view")).json()
    assert view["night_clock"] is True and view["night_clock_hold"] is False

    r = await client.patch("/api/display", json={"night_clock_hold": True})
    assert r.json()["night_clock_hold"] is True
    assert (await client.get("/api/view")).json()["night_clock_hold"] is True

    # Off wins: a held clock with the night clock switched off isn't shown.
    await client.patch("/api/display", json={"night_clock": False})
    view = (await client.get("/api/view")).json()
    assert view["night_clock"] is False and view["night_clock_hold"] is False


async def test_night_clock_font_and_colour(client: httpx.AsyncClient) -> None:
    view = (await client.get("/api/view")).json()
    assert view["night_clock_font"] is None and view["night_clock_color"] is None

    patch = {"night_clock_font": "geist", "night_clock_color": "#7FD1FF"}
    assert (await client.patch("/api/display", json=patch)).status_code == 200
    view = (await client.get("/api/view")).json()
    assert view["night_clock_font"] == "geist" and view["night_clock_color"] == "#7FD1FF"

    # "" goes back to the clock's own; junk is refused.
    for bad in ({"night_clock_font": "comic_sans"}, {"night_clock_color": "pink"}):
        assert (await client.patch("/api/display", json=bad)).status_code == 422
    await client.patch("/api/display", json={"night_clock_font": "", "night_clock_color": ""})
    view = (await client.get("/api/view")).json()
    assert view["night_clock_font"] is None and view["night_clock_color"] is None


async def test_clock_only_can_show_photos(client: httpx.AsyncClient) -> None:
    assert (await client.get("/api/view")).json()["night_clock_photo"] is False

    r = await client.patch("/api/display", json={"night_clock_photo": True})
    assert r.json()["night_clock_photo"] is True
    assert (await client.get("/api/view")).json()["night_clock_photo"] is True

    # It's part of the Night section's reset.
    await client.post("/api/config/reset", json={"section": "night"})
    view = (await client.get("/api/view")).json()
    assert view["night_clock_photo"] is False


async def test_photo_clock_settings_live_on_the_screen(client: httpx.AsyncClient) -> None:
    (await client.get("/api/display")).json()["id"]
    assert (await client.get("/api/view")).json()["photo_clock"] is None

    # Missing fields take their defaults.
    r = await client.patch(
        "/api/display", json={"photo_clock": {"glass": "frosted", "opacity": 0.2}}
    )
    assert r.status_code == 200
    pc = (await client.get("/api/view")).json()["photo_clock"]
    assert pc["glass"] == "frosted" and pc["opacity"] == 0.2 and pc["size"] == "l"

    for bad in ({"opacity": 1.5}, {"glass": "stained"}, {"font": "comic_sans"}):
        r = await client.patch("/api/display", json={"photo_clock": bad})
        assert r.status_code == 422

    # Cleared by the Night section's reset.
    await client.post("/api/config/reset", json={"section": "night"})
    assert (await client.get("/api/view")).json()["photo_clock"] is None


@pytest.mark.parametrize(
    "look", [{"glass": "holly"}, {"glass": "cane"}, {"glass": "ice"}, {"lights": "garland"}]
)
async def test_photo_clock_takes_the_christmas_looks(
    client: httpx.AsyncClient, look: dict[str, str]
) -> None:
    assert (await client.patch("/api/display", json={"photo_clock": look})).status_code == 200
    pc = (await client.get("/api/view")).json()["photo_clock"]
    assert look.items() <= pc.items()

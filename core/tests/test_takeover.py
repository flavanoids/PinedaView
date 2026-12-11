# SPDX-License-Identifier: Apache-2.0
from __future__ import annotations

from datetime import UTC, datetime, timedelta

import httpx
import pytest

from pinedaview.broadcast import Broadcaster
from pinedaview.runtime import Runtime
from pinedaview.takeover import IngredientGroup, RecipeTakeover, TakeoverService

_CARD = {
    "title": "Piña Coladas",
    "source": "Food Network",
    "servings": "makes 2 drinks",
    "ingredients": [{"items": ["1 1/2 cups ice", "2 ounces pineapple juice"]}],
    "steps": ["Blend until smooth.", "Pour into 2 glasses."],
}


async def _pair(client: httpx.AsyncClient) -> str:
    device_id: str = (await client.get("/api/display")).json()["id"]
    return device_id


async def test_show_lands_in_the_view_and_clears(client: httpx.AsyncClient) -> None:
    assert (await client.get("/api/view")).json()["takeover"] is None

    shown = await client.put("/api/takeover", json={"card": _CARD, "seconds": 120})
    assert shown.status_code == 200
    view = (await client.get("/api/view")).json()
    assert view["takeover"]["card"]["title"] == "Piña Coladas"
    assert view["takeover"]["card"]["kind"] == "recipe"
    assert (await client.get("/api/takeover")).json()["card"]["steps"][1] == "Pour into 2 glasses."

    assert (await client.delete("/api/takeover")).status_code == 204
    assert (await client.get("/api/view")).json()["takeover"] is None
    assert (await client.delete("/api/takeover")).status_code == 204  # idempotent


async def test_update_moves_the_highlight_but_never_reshows(client: httpx.AsyncClient) -> None:
    assert (await client.patch("/api/takeover", json={"current_step": 1})).json() is None
    shown = (await client.put("/api/takeover", json={"card": _CARD, "seconds": 120})).json()
    assert shown["card"]["current_step"] is None
    moved = (await client.patch("/api/takeover", json={"current_step": 1})).json()
    assert moved["card"]["current_step"] == 1
    assert moved["expires_at"] == shown["expires_at"]  # no extra time
    assert (await client.patch("/api/takeover", json={"current_step": -1})).status_code == 422
    await client.delete("/api/takeover")
    assert (await client.patch("/api/takeover", json={"current_step": 0})).json() is None
    assert (await client.get("/api/takeover")).json() is None


async def test_update_changes_only_what_it_sends(client: httpx.AsyncClient) -> None:
    card = {**_CARD, "current_step": 0, "skipped": [1]}
    await client.put("/api/takeover", json={"card": card, "seconds": 120})
    moved = (
        await client.patch(
            "/api/takeover",
            json={
                "stage": "steps",
                "current_ingredients": [0, 1],
                "swaps": [{"index": 0, "use": "crushed ice"}],
            },
        )
    ).json()["card"]
    assert moved["current_step"] == 0  # not sent, kept
    assert moved["skipped"] == [1]
    assert moved["stage"] == "steps"
    assert moved["current_ingredients"] == [0, 1]
    assert moved["swaps"] == [{"index": 0, "use": "crushed ice"}]
    stepped = (await client.patch("/api/takeover", json={"current_step": 1})).json()["card"]
    assert stepped["current_ingredients"] == [0, 1]  # a step alone leaves the highlight
    cleared = (
        await client.patch(
            "/api/takeover",
            json={
                "current_step": None,
                "current_ingredients": None,
            },
        )
    ).json()["card"]
    assert cleared["current_step"] is None
    assert cleared["current_ingredients"] == []
    assert (await client.patch("/api/takeover", json={"checked": [-1]})).status_code == 422
    assert (await client.patch("/api/takeover", json={"stage": "dessert"})).status_code == 422
    await client.delete("/api/takeover")


async def test_a_howto_card_carries_its_caution(client: httpx.AsyncClient) -> None:
    card = {**_CARD, "kind": "howto", "caution": "Heads up: this involves a ladder."}
    shown = (await client.put("/api/takeover", json={"card": card, "seconds": 60})).json()
    assert shown["card"]["kind"] == "howto"
    assert shown["card"]["caution"] == "Heads up: this involves a ladder."
    assert (
        await client.put("/api/takeover", json={"card": {**_CARD, "kind": "poem"}})
    ).status_code == 422
    await client.delete("/api/takeover")


async def test_bad_durations_are_refused(client: httpx.AsyncClient) -> None:
    for seconds in (0, -5, 99999):
        resp = await client.put("/api/takeover", json={"card": _CARD, "seconds": seconds})
        assert resp.status_code == 422


def _card() -> RecipeTakeover:
    return RecipeTakeover(
        title="Tea", ingredients=[IngredientGroup(items=["tea"])], steps=["Steep."]
    )


def test_expires_and_broadcasts() -> None:
    bus = Broadcaster()
    svc = TakeoverService(bus)
    with bus.subscription() as queue:
        shown = svc.show(_card(), 120)
        assert svc.current() is shown
        assert queue.get_nowait() == {"type": "takeover", "action": "show"}
        # Past its time it's gone at once, even before the tick clears it.
        later = shown.expires_at + timedelta(seconds=1)
        assert svc.current(later) is None
        svc._expire(later)
        assert queue.get_nowait() == {"type": "takeover", "action": "clear"}
        assert svc.current() is None


def test_a_new_one_replaces_the_old() -> None:
    svc = TakeoverService(Broadcaster())
    svc.show(_card(), 120)
    newer = svc.show(_card().model_copy(update={"title": "Coffee"}), 30)
    assert svc.current() is newer
    assert newer.expires_at - datetime.now(UTC) <= timedelta(seconds=30)


_CAMERA = {
    "kind": "camera",
    "camera": "front_door",
    "title": "Front door",
    "caption": "Identifying…",
}


async def test_a_camera_card_names_who_it_is(client: httpx.AsyncClient, runtime: Runtime) -> None:
    assert (await client.put("/api/takeover", json={"card": _CAMERA})).status_code == 422
    runtime.settings.cameras.streams["front_door"] = "T8210P00000000XX"
    shown = (await client.put("/api/takeover", json={"card": _CAMERA, "seconds": 45})).json()
    assert shown["card"]["kind"] == "camera"
    named = (await client.patch("/api/takeover", json={"caption": "Maria Pineda"})).json()
    assert named["card"]["caption"] == "Maria Pineda"
    assert named["card"]["title"] == "Front door"  # not sent, kept
    stepped = (await client.patch("/api/takeover", json={"current_step": 2})).json()
    assert "current_step" not in stepped["card"]  # a recipe's field, ignored
    assert stepped["card"]["caption"] == "Maria Pineda"
    await client.delete("/api/takeover")


async def test_camera_video_plays_only_while_its_card_is_up(
    client: httpx.AsyncClient, runtime: Runtime, monkeypatch: pytest.MonkeyPatch
) -> None:
    runtime.settings.cameras.streams["front_door"] = "T8210P00000000XX"
    asked: list[str] = []

    def go2rtc(request: httpx.Request) -> httpx.Response:
        asked.append(str(request.url))
        return httpx.Response(
            200, content=b"\x00\x00\x00\x18ftypmp42", headers={"content-type": "video/mp4"}
        )

    real = httpx.AsyncClient
    monkeypatch.setattr(
        httpx, "AsyncClient", lambda **kw: real(transport=httpx.MockTransport(go2rtc), **kw)
    )

    url = "/api/cameras/front_door/stream.mp4"
    assert (await client.get(url)).status_code == 404  # nothing up
    await client.put("/api/takeover", json={"card": _CARD})
    assert (await client.get(url)).status_code == 404  # a recipe, not this camera
    await client.put("/api/takeover", json={"card": _CAMERA})
    assert (await client.get("/api/cameras/garage/stream.mp4")).status_code == 404
    video = await client.get(url)
    assert video.status_code == 200
    assert video.headers["content-type"] == "video/mp4"
    assert video.content.endswith(b"ftypmp42")
    assert asked == ["http://127.0.0.1:1984/api/stream.mp4?src=T8210P00000000XX"]
    await client.delete("/api/takeover")
    assert (await client.get(url)).status_code == 404


async def test_image_search_takeover_and_highlight(client: httpx.AsyncClient) -> None:
    card = {
        "kind": "image_search",
        "query": "strawberries",
        "images": [
            {"id": "A", "url": "https://example.com/a.jpg", "title": "Strawberry A"},
            {"id": "B", "url": "https://example.com/b.jpg", "title": "Strawberry B"},
        ],
    }
    shown = await client.put("/api/takeover", json={"card": card, "seconds": 120})
    assert shown.status_code == 200
    data = shown.json()
    assert data["card"]["kind"] == "image_search"
    assert data["card"]["query"] == "strawberries"
    assert len(data["card"]["images"]) == 2
    assert data["card"]["highlight"] is None

    # Highlight "B"
    patched = await client.patch("/api/takeover", json={"highlight": "B"})
    assert patched.status_code == 200
    assert patched.json()["card"]["highlight"] == "B"

    # Recipe fields sent to image search card are ignored
    stepped = await client.patch("/api/takeover", json={"current_step": 3})
    assert stepped.json()["card"]["highlight"] == "B"
    assert "current_step" not in stepped.json()["card"]

    # null: back to the whole collage
    cleared = await client.patch("/api/takeover", json={"highlight": None})
    assert cleared.status_code == 200
    assert cleared.json()["card"]["highlight"] is None

    await client.delete("/api/takeover")


async def test_image_search_comparison_groups(client: httpx.AsyncClient) -> None:
    images = [{"id": x, "url": f"https://example.com/{x}.jpg"} for x in "ABCD"]
    groups = [{"label": "Fuji", "ids": ["A", "B"]}, {"label": "Honeycrisp", "ids": ["C", "D"]}]
    card = {"kind": "image_search", "query": "fuji vs honeycrisp", "images": images}
    shown = await client.put("/api/takeover", json={"card": {**card, "groups": groups}})
    assert shown.status_code == 200
    assert [g["label"] for g in shown.json()["card"]["groups"]] == ["Fuji", "Honeycrisp"]
    plain = await client.put("/api/takeover", json={"card": card})
    assert plain.json()["card"]["groups"] == []
    bad = [{"label": "Gala", "ids": ["Z"]}]
    refused = await client.put("/api/takeover", json={"card": {**card, "groups": bad}})
    assert refused.status_code == 422
    await client.delete("/api/takeover")


async def test_recipe_choices_takeover(client: httpx.AsyncClient) -> None:
    images = [{"id": i, "url": f"https://example.com/{i}.jpg"} for i in ("A1", "A2", "B1")]
    choices = [
        {
            "id": "A",
            "title": "Chia Pudding",
            "source": "Minimalist Baker",
            "rating": 4.9,
            "rating_count": 312,
            "total_min": 10,
            "images": ["A1", "A2"],
        },
        {"id": "B", "title": "Overnight Chia Pudding", "images": ["B1"]},
    ]
    card = {
        "kind": "recipe_choices",
        "dish": "chia seed pudding",
        "images": images,
        "choices": choices,
    }
    shown = await client.put("/api/takeover", json={"card": card, "seconds": 120})
    assert shown.status_code == 200
    got = shown.json()["card"]
    assert got["kind"] == "recipe_choices" and got["dish"] == "chia seed pudding"
    assert [c["id"] for c in got["choices"]] == ["A", "B"]
    assert got["choices"][1]["source"] == "" and got["highlight"] is None
    lit = await client.patch("/api/takeover", json={"highlight": "B", "current_step": 2})
    assert lit.json()["card"]["highlight"] == "B"
    assert "current_step" not in lit.json()["card"]
    bad = [{"id": "A", "title": "Chia Pudding", "images": ["Z9"]}]
    refused = await client.put("/api/takeover", json={"card": {**card, "choices": bad}})
    assert refused.status_code == 422
    none = await client.put("/api/takeover", json={"card": {**card, "choices": []}})
    assert none.status_code == 422
    await client.delete("/api/takeover")


async def test_map_takeover(client: httpx.AsyncClient) -> None:
    pins = [
        {"id": "A", "lat": 39.8, "lon": -105.4, "label": "Lowe's", "detail": "6 min"},
        {"id": "B", "lat": 39.9, "lon": -105.5, "label": "Lowe's"},
    ]
    card = {
        "kind": "map",
        "title": "Lowe's near you",
        "pins": pins,
        "route": [[39.83, -105.47], [39.81, -105.43], [39.8, -105.4]],
        "start": [39.83, -105.47],
    }
    shown = await client.put("/api/takeover", json={"card": card, "seconds": 60})
    assert shown.status_code == 200
    got = shown.json()["card"]
    assert got["kind"] == "map" and [p["id"] for p in got["pins"]] == ["A", "B"]
    assert got["pins"][1]["detail"] == "" and got["highlight"] is None
    assert got["route"][1] == [39.81, -105.43] and got["start"] == [39.83, -105.47]
    lit = await client.patch("/api/takeover", json={"highlight": "B"})
    assert lit.json()["card"]["highlight"] == "B"
    twice = await client.put("/api/takeover", json={"card": {**card, "pins": [pins[0], pins[0]]}})
    assert twice.status_code == 422
    for bad in ({**pins[0], "id": "Z"}, {**pins[0], "lat": 91}):
        refused = await client.put("/api/takeover", json={"card": {**card, "pins": [bad]}})
        assert refused.status_code == 422
    none = await client.put("/api/takeover", json={"card": {**card, "pins": []}})
    assert none.status_code == 422
    await client.delete("/api/takeover")


async def test_chart_takeover(client: httpx.AsyncClient) -> None:
    high = {"name": "High", "values": [70, 74, None]}
    card: dict[str, object] = {
        "kind": "chart",
        "title": "This week",
        "takeaway": "Warmest Thursday at 74",
        "unit": "°",
        "x": ["Wed", "Thu", "Fri"],
        "series": [high, {"name": "Low", "values": [51, 55, 49]}],
    }
    shown = await client.put("/api/takeover", json={"card": card, "seconds": 60})
    assert shown.status_code == 200
    got = shown.json()["card"]
    assert got["kind"] == "chart" and got["style"] == "line"
    assert got["series"][0]["values"] == [70, 74, None]
    short = {**card, "series": [{"name": "High", "values": [70, 74]}]}
    empty = {**card, "series": [{"name": "High", "values": [None, None, None]}]}
    four = {**card, "series": [high] * 4}
    for bad in (short, empty, four, {**card, "x": ["Wed"]}, {**card, "style": "pie"}):
        refused = await client.put("/api/takeover", json={"card": bad})
        assert refused.status_code == 422, bad
    await client.delete("/api/takeover")


async def test_tv_show_takeover(client: httpx.AsyncClient) -> None:
    card: dict[str, object] = {
        "kind": "tv_show",
        "title": "Survivor",
        "subtitle": "CBS · Wednesdays at 7 PM",
        "images": [{"id": "P", "url": "https://example.com/p.jpg"}],
        "following": True,
        "headline": {"label": "Next episode", "big": "Tomorrow, 7 PM", "detail": "Episode 11"},
        "season": "Season 51",
        "episodes": [
            {"number": "10", "name": "Sorting Hogs", "date": "Nov 25", "state": "aired"},
            {"number": "11", "name": "My Fangs", "date": "Dec 2", "state": "next"},
        ],
    }
    shown = await client.put("/api/takeover", json={"card": card, "seconds": 60})
    assert shown.status_code == 200
    got = shown.json()["card"]
    assert got["kind"] == "tv_show" and got["headline"]["big"] == "Tomorrow, 7 PM"
    assert [e["state"] for e in got["episodes"]] == ["aired", "next"]
    # Bare: a title alone is a card.
    bare = await client.put("/api/takeover", json={"card": {"kind": "tv_show", "title": "Lost"}})
    assert bare.status_code == 200 and bare.json()["card"]["episodes"] == []
    two_posters = {**card, "images": card["images"] * 2}  # type: ignore[operator]
    bad_state = {**card, "episodes": [{"number": "1", "state": "maybe"}]}
    for bad in (two_posters, bad_state, {**card, "title": None}):
        refused = await client.put("/api/takeover", json={"card": bad})
        assert refused.status_code == 422, bad
    # Only the poster on the card that's up can be fetched.
    await client.put("/api/takeover", json={"card": {"kind": "tv_show", "title": "Lost"}})
    assert (await client.get("/api/takeover/images/P")).status_code == 404
    await client.delete("/api/takeover")


async def test_movie_cards(client: httpx.AsyncClient) -> None:
    poster = [{"id": "P", "url": "https://example.com/p.jpg"}]
    cards: list[dict[str, object]] = [
        {
            "kind": "movie",
            "title": "Hexed",
            "images": poster,
            "scores": [{"value": "91%", "label": "Rotten Tomatoes"}],
            "facts": [{"label": "Digital", "value": "Not yet", "dim": True}],
            "cast": [{"name": "Hailee Steinfeld", "role": "Lea", "image": None}],
            "times": [{"time": "4:10", "state": "past"}, {"time": "7:00 XD", "state": "next"}],
        },
        {
            "kind": "showtimes",
            "theater": "Example 16",
            "days": [{"label": "Today", "active": True}],
            "movies": [
                {"title": "Hexed", "formats": [{"name": "XD", "times": [{"time": "7:00"}]}]}
            ],
        },
        {"kind": "person", "name": "Ada Moreno", "now": {"title": "The Long Light"}},
        {
            "kind": "coming_soon",
            "title": "This weekend",
            "digital": [{"date": "Dec 8", "title": "X"}],
        },
        {
            "kind": "profile",
            "kicker": "Band",
            "name": "The Example Four",
            "images": [{"id": "P", "url": "https://example.com/band.jpg"}],
            "facts": [{"label": "Formed", "value": "1960"}],
            "row_label": "Members",
            "row_style": "faces",
            "row": [{"title": "Ada Moreno", "meta": "1960-1970", "image": None}],
            "summary": "They played everywhere.",
            "photos": ["P"],
        },
    ]
    for card in cards:
        shown = await client.put("/api/takeover", json={"card": card, "seconds": 30})
        assert shown.status_code == 200, (card["kind"], shown.text)
        assert shown.json()["card"]["kind"] == card["kind"]
    bad: list[dict[str, object]] = [
        {"kind": "coming_soon", "title": "Nothing"},
        {"kind": "showtimes", "theater": "T", "movies": []},
        {**cards[0], "scores": [{"value": "1", "label": "x"}] * 4},
        {**cards[0], "times": [{"time": "1", "state": "soon"}]},
        {"kind": "profile", "name": "X", "row_style": "grid"},
        {"kind": "profile", "name": "X", "row": [{"title": "a"}] * 6},
        {"kind": "profile", "name": "X", "photos": ["P"] * 6},
    ]
    for card in bad:
        refused = await client.put("/api/takeover", json={"card": card})
        assert refused.status_code == 422, card
    await client.delete("/api/takeover")


async def test_better_photos_land_only_on_their_card(client: httpx.AsyncClient) -> None:
    card = {
        "kind": "profile",
        "name": "Ada Moreno",
        "images": [{"id": "P", "url": "https://example.com/p.jpg"}],
        "photos": ["P"],
    }
    shown = (await client.put("/api/takeover", json={"card": card, "seconds": 60})).json()
    better = {
        "name": "Ada Moreno",
        "images": [
            {"id": "P", "url": "https://example.com/p.jpg"},
            {"id": "H1", "url": "https://example.com/h1.jpg"},
        ],
        "photos": ["P", "H1"],
    }
    moved = (await client.patch("/api/takeover", json={"profile": better})).json()
    assert moved["card"]["photos"] == ["P", "H1"]
    assert moved["shown_at"] == shown["shown_at"]  # the same card, no new opening
    # Someone else's card is up by the time they arrive: left alone.
    other = {**card, "name": "Bo Example"}
    await client.put("/api/takeover", json={"card": other, "seconds": 60})
    kept = (await client.patch("/api/takeover", json={"profile": better})).json()
    assert kept["card"]["photos"] == ["P"]
    await client.put("/api/takeover", json={"card": _CARD, "seconds": 60})
    kept = (await client.patch("/api/takeover", json={"profile": better})).json()
    assert kept["card"]["kind"] == "recipe"
    await client.delete("/api/takeover")


async def test_update_can_reset_the_time_left(client: httpx.AsyncClient) -> None:
    images = [{"id": "A", "url": "https://example.com/a.jpg"}]
    card = {"kind": "image_search", "query": "the high line", "images": images}
    shown = (await client.put("/api/takeover", json={"card": card, "seconds": 600})).json()
    opened = (await client.patch("/api/takeover", json={"highlight": "A", "seconds": 30})).json()
    assert opened["shown_at"] == shown["shown_at"]  # the same card, not a new one
    left = datetime.fromisoformat(opened["expires_at"]) - datetime.now(UTC)
    assert timedelta(seconds=25) < left <= timedelta(seconds=30)
    kept = (await client.patch("/api/takeover", json={"highlight": None})).json()
    assert kept["expires_at"] == opened["expires_at"]  # no seconds: time left unchanged
    assert (await client.patch("/api/takeover", json={"seconds": 0})).status_code == 422
    await client.delete("/api/takeover")

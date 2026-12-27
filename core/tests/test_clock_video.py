# SPDX-License-Identifier: Apache-2.0
"""The Photo Clock as video: the routes, and clock-render's own rules."""

from __future__ import annotations

import asyncio
import json
import struct
import sys
from pathlib import Path
from typing import TYPE_CHECKING, Any

import pytest
from pydantic import ValidationError

from pinedaview.clock_video import ClockVideo, ClockVideoSpec

if TYPE_CHECKING:
    import httpx

    from pinedaview.runtime import Runtime

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "clock-render"))

import encoder
import plan
import segment

SPEC: dict[str, Any] = {
    "width": 2048,
    "height": 1280,
    "family": '"Jost", system-ui, sans-serif',
    "weight": 800,
    "size": 409.6,
    "spacing": -12.3,
    "line_height": 348,
    "top": 48,
    "fx": 0,
    "fy": 0,
    "glass": "liquid",
    "opacity": 0.95,
    "tint": None,
    "depth": True,
    "transition": "swipe",
    "hour24": False,
}


def spec(**change: Any) -> ClockVideoSpec:
    return ClockVideoSpec.model_validate(SPEC | change)


def drawn(out: Path, job: str, minutes: dict[int, list[str]]) -> None:
    (out / job).mkdir(parents=True, exist_ok=True)
    for m in minutes:
        (out / job / f"{m}.mp4").write_bytes(b"0123456789")
    listed = [
        {"minute": m, "pieces": [2, 6, 10], "turns": [{"at": m * 60, "name": n} for n in names]}
        for m, names in minutes.items()
    ]
    (out / "index.json").write_text(json.dumps({"job": job, "piece_s": 2, "minutes": listed}))


def test_a_changed_layout_is_another_job(tmp_path: Path) -> None:
    job = ClockVideo.job(spec())
    assert job == ClockVideo.job(spec())
    assert job != ClockVideo.job(spec(glass="holly"))
    drawn(tmp_path, job, {100: ["a.jpg"]})
    cv = ClockVideo(tmp_path)
    assert [m.minute for m in cv.ask(spec(), {"a.jpg"}).minutes] == [100]
    # Another layout's minutes aren't this one's.
    assert cv.ask(spec(opacity=0.5), {"a.jpg"}).minutes == []


def test_a_photo_taken_down_takes_its_minutes_with_it(tmp_path: Path) -> None:
    job = ClockVideo.job(spec())
    drawn(tmp_path, job, {100: ["a.jpg", "b.jpg"], 101: ["b.jpg", "c.jpg"]})
    said = ClockVideo(tmp_path).ask(spec(), {"b.jpg", "c.jpg"})
    assert [m.minute for m in said.minutes] == [101]


def test_off_or_nothing_drawing_or_a_broken_list_is_not_an_error(tmp_path: Path) -> None:
    assert not ClockVideo(None).ask(spec(), set()).enabled
    assert not ClockVideo(tmp_path).ask(spec(), set()).enabled
    (tmp_path / "index.json").write_text('{"job": ')
    assert not ClockVideo(tmp_path).ask(spec(), set()).enabled


def test_only_drawn_minutes_are_served(tmp_path: Path) -> None:
    job = ClockVideo.job(spec())
    drawn(tmp_path, job, {100: ["a.jpg"]})
    cv = ClockVideo(tmp_path)
    assert cv.file(job, 100)
    assert cv.file(job, 101) is None
    assert cv.file("..", 100) is None
    assert cv.file("../../etc", 100) is None
    assert ClockVideo(None).file(job, 100) is None


@pytest.mark.parametrize(
    "change",
    [
        {"family": "x}</style><script>"},
        {"family": "url(http://x)"},
        {"tint": "red"},
        {"glass": "flat"},
        {"size": float("nan")},
        {"width": 1e9},
        {"more": 1},
    ],
)
def test_a_layout_is_checked_before_anything_draws_it(change: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        spec(**change)


async def test_the_routes_ask_list_and_serve(
    client: httpx.AsyncClient, runtime: Runtime, tmp_path: Path
) -> None:
    runtime.clock_video = ClockVideo(tmp_path)
    assert (await client.get("/api/clock-video/screen")).status_code == 404
    said = (await client.post("/api/clock-video/screen", json=SPEC)).json()
    assert said["enabled"] is False
    screen = (await client.get("/api/clock-video/screen")).json()
    assert screen["job"] == said["job"]
    assert screen["seen_s"] < 5
    drawn(tmp_path, said["job"], {100: []})
    said = (await client.post("/api/clock-video/screen", json=SPEC)).json()
    assert said["minutes"][0]["pieces"] == [2, 6, 10]
    url = f"/api/clock-video/{said['job']}/100.mp4"
    piece = await client.get(url, headers={"Range": "bytes=2-5"})
    assert piece.status_code == 206
    assert piece.content == b"2345"
    assert piece.headers["cache-control"] == "no-store"
    assert (await client.get(url.replace("100", "101"))).status_code == 404
    bad = await client.post("/api/clock-video/screen", json=SPEC | {"glass": "x"})
    assert bad.status_code == 422


# ── clock-render: whose turn it is ───────────────────────────────────────────


def test_turns_join_from_one_minute_to_the_next() -> None:
    a, b = plan.turns_in(1000), plan.turns_in(1001)
    assert a[-1] == b[0]
    assert [plan.starts(t) - 60_000 for t in a] == [-6, 6, 18, 30, 42, 54]
    assert {plan.direction(t) for t in a} == {1, -1}


def _fill(p: plan.Plan, minute: int, library: set[str], picks: list[str]) -> list[str]:
    async def pick(_was: str, _recent: list[str], _at: float) -> str:
        return picks.pop(0)

    return [n for _, n in asyncio.run(p.fill(minute, library, pick))]


def test_a_minute_starts_with_the_photo_the_last_one_ended_on(tmp_path: Path) -> None:
    p = plan.Plan(tmp_path / "plan.json")
    lib = set("abcdefghijkl")
    first = _fill(p, 1000, lib, list("abcdef"))
    second = _fill(p, 1001, lib, list("ghijk"))
    assert first == list("abcdef")
    assert second == list("fghijk")
    p.save()
    # A restart draws the same minute the same.
    again = plan.Plan(tmp_path / "plan.json").load()
    assert _fill(again, 1001, lib, []) == second


def test_a_new_photo_is_on_next_and_a_deleted_one_never(tmp_path: Path) -> None:
    p = plan.Plan(tmp_path / "plan.json")
    lib = set("abcdefghijkl")
    _fill(p, 1000, lib, list("abcdef"))
    p.new = ["gone", "new"]
    got = _fill(p, 1001, (lib | {"new"}) - {"f"}, list("ghijk"))
    assert got[0] == "new"
    assert "f" not in got
    assert "gone" not in got


def test_a_broken_plan_starts_afresh(tmp_path: Path) -> None:
    path = tmp_path / "plan.json"
    path.write_text("[]")
    assert plan.Plan(path).load().chosen == {}


# ── clock-render: is this minute fit to show ─────────────────────────────────


def _box(kind: bytes, body: bytes) -> bytes:
    return struct.pack(">I4s", 8 + len(body), kind) + body


def _piece(frames: int) -> bytes:
    trun = _box(b"trun", struct.pack(">II", 0, frames))
    return _box(b"moof", _box(b"traf", trun)) + _box(b"mdat", b"x" * 50)


HEAD = _box(b"ftyp", b"isom") + _box(b"moov", b"\0" * 20)


def test_pieces_cover_the_whole_file(tmp_path: Path) -> None:
    f = tmp_path / "a.mp4"
    f.write_bytes(HEAD + _piece(80) + _piece(80) + _box(b"mfra", b""))
    at = segment.pieces(f, frames=160, per_piece=80)
    assert at[0] == len(HEAD)
    assert at[1] - at[0] == len(_piece(80))
    assert at[2] == len(HEAD) + 2 * len(_piece(80))


@pytest.mark.parametrize(
    "data",
    [
        b"",
        HEAD,
        HEAD + _piece(80),
        HEAD + _piece(80) + _piece(79),
        HEAD + _piece(79) + _piece(81),
        (HEAD + _piece(80) + _piece(80))[:-5],
        _piece(80) + _piece(80),
    ],
)
def test_a_minute_with_anything_missing_is_refused(tmp_path: Path, data: bytes) -> None:
    f = tmp_path / "a.mp4"
    f.write_bytes(data)
    with pytest.raises(segment.BadSegmentError):
        segment.pieces(f, frames=160, per_piece=80)


def test_a_blank_frame_is_noticed() -> None:
    w, h = 1920, 1200
    flat = bytearray(b"\x10" * (w * h * 3 // 2))
    assert segment.blank(memoryview(flat), w, h)
    flat[0 : w * h // 2] = b"\x80" * (w * h // 2)
    assert not segment.blank(memoryview(flat), w, h)


@pytest.mark.parametrize("device", [None, "/dev/dri/renderD128"])
def test_the_video_fits_a_pis_decoder(tmp_path: Path, device: str | None) -> None:
    w, h = encoder.OUT
    assert w * 1200 == h * 1920
    assert w <= 1920
    assert h <= 1088
    args = encoder.command(tmp_path / "a.mp4", device=device, size=(1920, 1200), fps=40, mbps=14)
    assert any("scale" in a and str(w) in a and str(h) in a for a in args)

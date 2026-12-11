# SPDX-License-Identifier: Apache-2.0
from __future__ import annotations

import io
import json
import urllib.error
from pathlib import Path
from typing import Any

import pytest

from pinedaview.video_mirror import STAMP, Mirror, _shairport_playing, plan, wanted_clips


def _artist(slug: str, played: float, size: int = 10, **kw: Any) -> dict[str, Any]:
    return {"slug": slug, "clips": ["clip-1.mp4"], "last_played": played, "bytes": size, **kw}


def test_plan_keeps_newest_played_within_the_cap() -> None:
    rows = [
        _artist("old", 1, 50),
        _artist("new", 3, 60),
        _artist("mid", 2, 50),
        _artist("tiny", 0, 5),
    ]
    assert [a["slug"] for a in plan(rows, 120)] == ["new", "mid", "tiny"]


def test_plan_skips_hidden_empty_and_bad_slugs() -> None:
    rows = [
        _artist("ok", 1),
        _artist("hid", 2, hidden=True),
        {**_artist("none", 3), "clips": []},
        _artist("../etc", 4),
    ]
    assert [a["slug"] for a in plan(rows, 10**9)] == ["ok"]


def test_wanted_clips_drops_hidden_and_adds_poster() -> None:
    a = {"clips": ["clip-1.mp4", "clip-2.mp4", "evil.sh"], "hidden_clips": ["clip-2.mp4"]}
    assert wanted_clips(a) == ["clip-1.mp4", "poster.jpg"]


class FakeMirror(Mirror):
    def __init__(self, root: Path, artists: list[dict[str, Any]] | None, configured: bool = True):
        super().__init__(root, "http://x", 10**9, 0, 10**9)
        self.artists = artists
        self.configured = configured
        self.fetched: list[str] = []
        self.playing = False

    def busy(self) -> bool:
        return self.playing

    def _get(self, path: str, timeout: float = 20) -> Any:
        if path == "/api/music-videos":
            return io.BytesIO(
                json.dumps({"configured": self.configured, "artists": self.artists}).encode()
            )
        if path.endswith("poster.jpg"):
            raise urllib.error.HTTPError(path, 404, "nope", {}, None)  # type: ignore[arg-type]
        self.fetched.append(path)
        return io.BytesIO(b"x" * 100)


def test_sync_copies_then_prunes(tmp_path: Path) -> None:
    m = FakeMirror(tmp_path, [_artist("band", 1, fetched_at=5.0)])
    assert m.sync_once() == 1
    assert (tmp_path / "band" / "clip-1.mp4").read_bytes() == b"x" * 100
    assert not list(tmp_path.glob("*/*.part"))
    assert m.sync_once() == 0 and len(m.fetched) == 1  # nothing new; 404 remembered
    m.artists = [_artist("other", 2)]
    m.sync_once()
    assert not (tmp_path / "band").exists() and (tmp_path / "other" / "clip-1.mp4").exists()


@pytest.mark.parametrize("configured, artists", [(False, [_artist("a", 1)]), (True, [])])
def test_a_server_without_clips_never_prunes(
    tmp_path: Path, configured: bool, artists: list[dict[str, Any]]
) -> None:
    (tmp_path / "keep").mkdir()
    FakeMirror(tmp_path, artists, configured).sync_once()
    assert (tmp_path / "keep").exists()


def test_a_refetch_replaces_the_old_clips(tmp_path: Path) -> None:
    folder = tmp_path / "band"
    folder.mkdir()
    (folder / "clip-1.mp4").write_bytes(b"old")
    (folder / STAMP).write_text(json.dumps({"fetched_at": 5.0}))
    m = FakeMirror(tmp_path, [_artist("band", 1, fetched_at=9.0)])
    m.sync_once()  # a finished top-up: keep what's there
    assert (folder / "clip-1.mp4").read_bytes() == b"old"
    m.artists = [_artist("band", 1, fetched_at=0.0)]  # refetching
    m.sync_once()
    assert (folder / "clip-1.mp4").read_bytes() == b"x" * 100


def test_stale_spots_refetch_and_in_place_reencode() -> None:
    a = {"fetched_at": 5.0, "clips": ["clip-2.mp4", "clip-1.mp4"], "bytes": 100}
    same = {"fetched_at": 5.0, "clips": ["clip-1.mp4", "clip-2.mp4"], "bytes": 100}
    assert not Mirror.stale(same, a)
    assert Mirror.stale({**same, "bytes": 50}, a)  # re-encoded
    assert not Mirror.stale({**same, "clips": ["clip-1.mp4"], "bytes": 50}, a)  # grew
    assert Mirror.stale(same, {**a, "fetched_at": 0})  # refetching
    assert not Mirror.stale({"fetched_at": 5.0}, a)  # an old stamp: keep


def test_an_unchanged_artist_writes_nothing(tmp_path: Path) -> None:
    m = FakeMirror(tmp_path, [_artist("band", 1, fetched_at=5.0)])
    m.sync_once()
    stamp = tmp_path / "band" / STAMP
    before = stamp.stat().st_mtime_ns
    stamp.touch()  # make any rewrite visible
    touched = stamp.stat().st_mtime_ns
    m.sync_once()
    assert stamp.stat().st_mtime_ns == touched and touched >= before


def test_nothing_is_copied_while_music_plays(tmp_path: Path) -> None:
    m = FakeMirror(tmp_path, [_artist("band", 1)])
    m.playing = True
    assert m.sync_once() == 0 and not (tmp_path / "band").exists()
    m.playing = False
    assert m.sync_once() == 1


def test_shairport_playing_reads_the_cork() -> None:
    block = 'Sink Input #3\n\tCorked: {c}\n\t\tapplication.name = "Shairport Sync"\n'
    assert _shairport_playing(block.format(c="no"))
    assert not _shairport_playing(block.format(c="yes"))
    assert not _shairport_playing("")

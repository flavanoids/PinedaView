# SPDX-License-Identifier: Apache-2.0
"""Music videos: picking videos, cutting points, following the music, tiers."""

from __future__ import annotations

import asyncio
import json
import time
from collections import namedtuple
from pathlib import Path
from typing import Any

import pytest

from pinedaview.config import Settings
from pinedaview.household import HouseholdPrefs, MusicVideoPrefs
from pinedaview.music_videos import (
    STORE,
    ArtistIndex,
    FetchError,
    MusicVideoService,
    SongCheck,
    cut_points,
    joint_lead,
    main_artist,
    parse_request,
    pick_videos,
    slugify,
    sounds_spoken,
)
from pinedaview.stores import StoreRegistry

_Usage = namedtuple("_Usage", "total used free")


@pytest.fixture(autouse=True)
def _roomy_disk(monkeypatch: pytest.MonkeyPatch) -> None:
    """Plenty of space, whatever this machine has: low disk moves clips early."""
    free = _Usage(10**12, 10**11, 9 * 10**11)
    monkeypatch.setattr("pinedaview.music_videos.shutil.disk_usage", lambda _: free)


def _r(vid: str, title: str, channel: str = "Band", duration: int = 240, **kw: Any) -> Any:
    return {"id": vid, "title": title, "channel": channel, "duration": duration, **kw}


def test_pick_videos_keeps_official_videos_only() -> None:
    results = [
        _r("a", "Band - Song (Official Music Video)"),
        _r("b", "Band - Song (Lyric Video)"),
        _r("c", "Band - Other (Official Audio)"),
        _r("d", "Band: Tiny Desk Concert", channel="NPR Music", duration=900),
        _r("e", "Band - Song (Official Video)", channel="Some Label"),  # same song again
        _r("f", "Band - Third", channel="Band"),
        _r("g", "Band - Short (Official Video)", duration=60),
        _r("h", "Other Band - Hit (Official Video)", channel="Other Band"),
        _r("i", "Band - Grown Up (Official Video)", age_limit=18),
    ]
    picked = pick_videos(results, "Band", 5)
    assert [p["id"] for p in picked] == ["a", "f"]  # "e" is "a" again, from a label


def test_main_artist_and_slug() -> None:
    assert main_artist("Dua Lipa feat. DaBaby") == "Dua Lipa"
    assert main_artist("Simon & Garfunkel") == "Simon & Garfunkel"
    assert main_artist("A, B") == "A"
    assert slugify("Beyoncé & JAY-Z") == "beyonce-jay-z"
    assert slugify("!!!") == "artist"


def test_cut_points_use_scene_changes_in_the_middle() -> None:
    points = cut_points(200, [5, 40, 75, 120, 150, 190], 3)
    assert len(points) == 3
    assert all(30 <= p <= 160 for p in points)
    assert points[0] == pytest.approx(40.05)
    assert cut_points(8, [], 3) == []
    assert cut_points(200, [], 3) == [30.0, 73.33, 116.67]


# ── the service, with a fake fetcher ─────────────────────────────────────────


class FakeFetcher:
    def __init__(
        self, fail: bool = False, fail_for: tuple[str, ...] = (), passing: bool = False
    ) -> None:
        self.calls: list[str] = []
        self.seen: list[list[str]] = []
        self.fail = fail
        self.fail_for = fail_for
        self.passing = passing
        """Fail like YouTube refusing: after the first clip, nothing more."""
        self.gate: asyncio.Event | None = None
        """Set: fetch waits on it before its first clip."""

    async def fetch(
        self,
        artist: str,
        folder: Path,
        on_clip: Any = None,
        resume: Any = None,
        search: Any = None,
    ) -> ArtistIndex:
        self.calls.append(artist)
        if self.fail or artist in self.fail_for:
            raise FetchError("no official videos found", permanent=True)
        folder.mkdir(parents=True, exist_ok=True)
        idx = resume or ArtistIndex(artist=artist, slug=folder.name)
        idx.complete = False
        if not idx.generation:
            idx.generation = 1234.0
        idx.sources = [
            {"id": "v1", "title": f"{artist} - Song (Official Video)"},
            {"id": "v2", "title": f"{artist} - Other Song (Official Video)"},
        ]
        if self.gate is not None:
            await self.gate.wait()
        for i in (1, 2):
            if self.passing and i == 2:
                raise FetchError("download v2 failed: HTTP 403")
            (folder / f"clip-{i}.mp4").write_bytes(b"x" * 20_000)
            idx.clips.append(f"clip-{i}.mp4")
            idx.clip_sources[f"clip-{i}.mp4"] = f"v{i}"
            idx.bytes += 20_000
            if on_clip is not None:
                await on_clip(idx)
                self.seen.append(list(idx.clips))
        idx.complete = True
        return idx

    async def fetch_song(
        self,
        artist: str,
        title: str,
        folder: Path,
        idx: ArtistIndex,
        on_clip: Any = None,
    ) -> ArtistIndex:
        import re

        self.calls.append(f"{artist}::{title}")
        if self.fail or artist in self.fail_for or title in self.fail_for:
            raise FetchError(f"no official video found for {title}", permanent=True)
        vid = f"v_song_{len(idx.sources) + 1}"
        idx.sources.append({"id": vid, "title": f"{artist} - {title} (Official Video)"})
        number = max(
            (int(m.group(1)) for c in idx.clips if (m := re.fullmatch(r"clip-(\d+)\.mp4", c))),
            default=0,
        )
        for _ in range(3):
            number += 1
            name = f"clip-{number}.mp4"
            (folder / name).write_bytes(b"x" * 20_000)
            idx.clips.append(name)
            idx.clip_sources[name] = vid
            idx.bytes += 20_000
            if on_clip is not None:
                await on_clip(idx)
        return idx


class FakeSongs:
    """Says every track is a song, unless named in ``spoken``."""

    def __init__(self, spoken: tuple[str, ...] = ()) -> None:
        self.spoken = spoken

    async def is_song(self, artist: str, title: str) -> bool:
        return title not in self.spoken


def _service(
    tmp_path: Path,
    fetcher: FakeFetcher,
    prefs: HouseholdPrefs | None = None,
    cold: bool = True,
    songs: FakeSongs | None = None,
) -> tuple[MusicVideoService, StoreRegistry, list[HouseholdPrefs]]:
    (tmp_path / "hot").mkdir()
    if cold:
        (tmp_path / "cold").mkdir()
    settings = Settings(
        state_dir=tmp_path,
        music_videos={
            "hot_dir": str(tmp_path / "hot"),
            "cold_dir": str(tmp_path / "cold") if cold else None,
        },
    )
    stores = StoreRegistry()
    box = [prefs or HouseholdPrefs()]
    svc = MusicVideoService(
        settings,
        stores,
        lambda: box[0],
        fetcher=fetcher,  # type: ignore[arg-type]
        debounce_s=0,
        songs=songs or FakeSongs(),  # type: ignore[arg-type]
    )
    return svc, stores, box


def _play(
    stores: StoreRegistry,
    artist: str | None,
    playing: bool = True,
    title: str = "Song",
    audible: bool = True,
) -> None:
    value = (
        {"artist": artist, "title": title, "playing": playing, "audible": audible}
        if artist
        else {"playing": False}
    )
    stores.get_or_create("nowPlaying", stale_after_s=60).publish(value)


def _shown(stores: StoreRegistry) -> Any:
    store = stores.get(STORE)
    snap = store.snapshot() if store is not None else None
    return snap.value if snap else None


async def _drain(svc: MusicVideoService) -> None:
    while svc._pending:
        artist, search, song = svc._pending.popleft()
        if song is not None:
            await svc.fetch_song_now(artist, song)
        else:
            await svc.fetch_now(artist, search)


async def test_new_artist_fetches_then_shows(tmp_path: Path) -> None:
    fetcher = FakeFetcher()
    svc, stores, _ = _service(tmp_path, fetcher)
    _play(stores, "Band")
    await svc.follow()
    assert _shown(stores)["state"] == "fetching"
    await asyncio.sleep(0.01)  # the debounce (0 here) queues it
    await _drain(svc)
    shown = _shown(stores)
    assert shown["state"] == "ready"
    assert [c.split("?")[0] for c in shown["clips"]] == [
        "/api/music-videos/band/clip-1.mp4",
        "/api/music-videos/band/clip-2.mp4",
    ]
    assert all("?v=" in c for c in shown["clips"])  # cache-busting on re-encode
    # cached: the same artist again doesn't fetch
    _play(stores, None)
    await svc.follow()
    assert _shown(stores) is None
    _play(stores, "Band")
    await svc.follow()
    assert _shown(stores)["state"] == "ready" and fetcher.calls == ["Band"]


async def test_a_silent_speaker_hides_the_clips(tmp_path: Path) -> None:
    import time

    svc, stores, _ = _service(tmp_path, FakeFetcher())
    _play(stores, "Band")
    await svc.follow()
    await asyncio.sleep(0.01)
    await _drain(svc)
    assert _shown(stores)["state"] == "ready"
    store = stores.get_or_create("nowPlaying", stale_after_s=60)
    playing = {"artist": "Band", "title": "Song", "playing": True}
    store.publish({**playing, "audible": False, "audibleAt": time.time()})
    await svc.follow()
    assert _shown(stores) is None
    store.publish({**playing, "audible": True, "audibleAt": time.time()})
    await svc.follow()
    assert _shown(stores)["state"] == "ready"
    # an old "silent" (the bridge went away) no longer counts
    store.publish({**playing, "audible": False, "audibleAt": time.time() - 600})
    await svc.follow()
    assert _shown(stores)["state"] == "ready"


async def test_vinyl_ignores_the_receivers_silence(tmp_path: Path) -> None:
    """A record never goes through the AirPlay receiver, which keeps saying
    it's silent: the clips stay up."""
    import time

    svc, stores, _ = _service(tmp_path, FakeFetcher())
    _play(stores, "Band")
    await svc.follow()
    await asyncio.sleep(0.01)
    await _drain(svc)
    store = stores.get_or_create("nowPlaying", stale_after_s=60)
    vinyl = {"artist": "Band", "title": "Song", "playing": True, "source": "Vinyl"}
    store.publish({**vinyl, "audible": False, "audibleAt": time.time()})
    await svc.follow()
    assert _shown(stores)["state"] == "ready"


async def test_a_quick_skip_never_fetches(tmp_path: Path) -> None:
    fetcher = FakeFetcher()
    svc, stores, _ = _service(tmp_path, fetcher)
    svc._debounce_s = 0.05
    _play(stores, "First")
    await svc.follow()
    _play(stores, "Second")
    await svc.follow()
    await asyncio.sleep(0.1)
    await _drain(svc)
    assert fetcher.calls == ["Second"]


async def test_nothing_found_is_remembered(tmp_path: Path) -> None:
    fetcher = FakeFetcher(fail=True)
    svc, stores, _ = _service(tmp_path, fetcher)
    _play(stores, "Obscure")
    await svc.follow()
    await asyncio.sleep(0.01)
    await _drain(svc)
    assert _shown(stores)["state"] == "none"
    svc._artist = svc._heard = None
    await svc.follow()
    await asyncio.sleep(0.01)
    await _drain(svc)
    assert fetcher.calls == ["Obscure"]


def test_joint_lead() -> None:
    assert joint_lead("Gorillaz & De La Soul") == "Gorillaz"
    assert joint_lead("Florence + the Machine") == "Florence"
    assert joint_lead("Band") is None


async def test_a_joint_credit_falls_back_to_its_lead(tmp_path: Path) -> None:
    fetcher = FakeFetcher(fail_for=("Gorillaz & De La Soul",))
    svc, stores, _ = _service(tmp_path, fetcher)
    _play(stores, "Gorillaz & De La Soul")
    await svc.follow()
    await asyncio.sleep(0.01)
    await _drain(svc)  # the full name: nothing → Gorillaz is queued
    await asyncio.sleep(0.01)
    await _drain(svc)
    assert fetcher.calls == ["Gorillaz & De La Soul", "Gorillaz"]
    shown = _shown(stores)
    assert shown["slug"] == "gorillaz" and shown["state"] == "ready"
    # Next time: no new search, straight to Gorillaz, and a repeat update of
    # the same track doesn't count another play.
    svc._artist = svc._heard = None
    svc._last = None
    await svc.follow()
    await svc.follow()
    assert _shown(stores)["slug"] == "gorillaz" and len(fetcher.calls) == 2
    found = await svc.library.find("gorillaz")
    assert found is not None and found[2].plays == 2


async def test_off_and_hidden(tmp_path: Path) -> None:
    fetcher = FakeFetcher()
    prefs = HouseholdPrefs(music_videos=MusicVideoPrefs(mode="off"))
    svc, stores, box = _service(tmp_path, fetcher, prefs)
    _play(stores, "Band")
    await svc.follow()
    assert _shown(stores) is None
    box[0] = HouseholdPrefs()
    await svc.follow()
    await asyncio.sleep(0.01)
    await _drain(svc)
    view = await svc.edit("band", hidden=None, hidden_clips=["clip-1.mp4"])
    assert view is not None and view.hidden_clips == ["clip-1.mp4"]
    assert [c.split("?")[0] for c in _shown(stores)["clips"]] == [
        "/api/music-videos/band/clip-2.mp4"
    ]
    await svc.edit("band", hidden=True, hidden_clips=None)
    assert _shown(stores)["state"] == "none"


async def test_tiers_archive_the_least_played_and_bring_back(tmp_path: Path) -> None:
    fetcher = FakeFetcher()
    svc, stores, box = _service(tmp_path, fetcher)
    for i, name in enumerate(["Old", "Mid", "New"]):
        idx = await svc.fetch_now(name)
        assert idx is not None
        idx.last_played = time.time() - (10 - i) * 1000
        idx.bytes = 400 * 1024**2
        svc.library.write(tmp_path / "hot" / idx.slug, idx)
    box[0] = HouseholdPrefs(music_videos=MusicVideoPrefs(hot_limit_gb=1))
    result = await svc.keep_in_size()
    # 1.2 GB over a 1 GB limit: the oldest goes until it's under 90%
    assert result == {"moved": 1, "deleted": 0}
    assert sorted(p.name for p in (tmp_path / "cold").iterdir()) == ["old"]
    # an archived artist plays: shown from cold straight away, then copied back
    _play(stores, "Old")
    await svc.follow()
    assert _shown(stores)["state"] == "ready"
    for _ in range(50):
        if (tmp_path / "hot" / "old").exists() and not (tmp_path / "cold" / "old").exists():
            break
        await asyncio.sleep(0.02)
    assert (tmp_path / "hot" / "old" / "clip-1.mp4").exists()
    assert await svc.clip_path("old", "clip-1.mp4") is not None
    assert await svc.clip_path("old", "../etc/passwd") is None


async def test_tiers_keep_the_often_played_hot(tmp_path: Path) -> None:
    from pinedaview.music_videos import HEAT_HALF_LIFE_S, heat_now, record_play

    now = time.time()
    fav = ArtistIndex(artist="Fav", slug="fav")
    for days in (20, 15, 10, 9, 8):  # played often, last a week ago
        record_play(fav, now - days * 86400)
    once = ArtistIndex(artist="Once", slug="once")
    record_play(once, now - 3600)  # played once, an hour ago
    assert heat_now(fav, now) > heat_now(once, now)
    assert abs(heat_now(once, now + HEAT_HALF_LIFE_S) - heat_now(once, now) / 2) < 1e-9
    # folders from before heat: a fetch counted as one play, so plays=1 is cold
    assert heat_now(ArtistIndex(artist="Old", slug="old", plays=1, last_played=now)) == 0

    svc, _, box = _service(tmp_path, FakeFetcher())
    for name in ("Fav", "Once", "Ahead"):  # "Ahead" was fetched ahead, never played
        idx = await svc.fetch_now(name)
        assert idx is not None and idx.plays == 0 and not idx.heat_at
        src = {"Fav": fav, "Once": once}.get(name)
        if src:
            idx.heat, idx.heat_at, idx.plays, idx.last_played = (
                src.heat,
                src.heat_at,
                src.plays,
                src.last_played,
            )
        idx.bytes = 500 * 1024**2
        svc.library.write(tmp_path / "hot" / idx.slug, idx)
    box[0] = HouseholdPrefs(music_videos=MusicVideoPrefs(hot_limit_gb=1))
    # 1.5 GB over 1 GB: the never-played goes first, then the one-off; the favourite stays
    assert (await svc.keep_in_size())["moved"] == 2
    assert sorted(p.name for p in (tmp_path / "cold").iterdir()) == ["ahead", "once"]
    assert (tmp_path / "hot" / "fav").exists()


async def test_clip_numbering_on_resume_and_path_limits(tmp_path: Path) -> None:
    import re

    idx = ArtistIndex(artist="Band", slug="band", clips=["clip-1.mp4", "clip-11.mp4"])
    number = max(
        (int(m.group(1)) for c in idx.clips if (m := re.fullmatch(r"clip-(\d+)\.mp4", c))),
        default=0,
    )
    assert number == 11  # not 114

    svc, _, _ = _service(tmp_path, FakeFetcher())
    (tmp_path / "hot" / "band").mkdir(parents=True)
    (tmp_path / "hot" / "band" / "clip-1000.mp4").write_bytes(b"data")
    assert await svc.clip_path("band", "clip-1000.mp4") is not None
    assert await svc.clip_path("band", "clip-10000.mp4") is None


async def test_without_cold_the_overflow_is_deleted(tmp_path: Path) -> None:
    svc, _, box = _service(tmp_path, FakeFetcher(), cold=False)
    for name in ("One", "Two"):
        idx = await svc.fetch_now(name)
        assert idx is not None
        idx.bytes = 700 * 1024**2
        svc.library.write(tmp_path / "hot" / idx.slug, idx)
    box[0] = HouseholdPrefs(music_videos=MusicVideoPrefs(hot_limit_gb=1))
    assert (await svc.keep_in_size())["deleted"] == 1
    usage = await svc.usage()
    assert usage["hot_artists"] == 1 and usage["cold_available"] is False


async def test_music_video_api(client: Any, runtime: Any) -> None:
    prefs = (await client.get("/api/music-videos/prefs")).json()
    assert prefs["mode"] == "album_art"
    prefs["mode"] = "video"
    assert (await client.put("/api/music-videos/prefs", json=prefs)).status_code == 200
    assert runtime.household.music_videos.mode == "video"
    lib = (await client.get("/api/music-videos")).json()
    assert lib["configured"] is False and lib["artists"] == []
    assert (await client.get("/api/music-videos/x/clip-1.mp4")).status_code == 404
    assert (await client.patch("/api/music-videos/x", json={"hidden": True})).status_code == 404
    view = (await client.get("/api/view")).json()
    assert view["prefs"]["music_display"] == "video"


def test_relaxed_picks_fill_in_for_an_indie_artist() -> None:
    results = [
        _r("a", "Tiny Band - First (Official Video)", channel="Tiny Band"),
        _r("b", "Tiny Band - Second", channel="Tiny Band"),
        _r("c", "Tiny Band - Third (Live at the Barn)", channel="Some Venue"),
        _r("d", "Tiny Band - Fourth (Lyric Video)", channel="Tiny Band"),
        _r("e", "Tiny Band - Cover of Something", channel="Fan"),
    ]
    strict = pick_videos(results, "Tiny Band", 10)
    assert [p["id"] for p in strict] == ["a", "b"]  # own channel counts as official enough
    relaxed = pick_videos(results, "Tiny Band", 10, relaxed=True, skip_ids={"a", "b"})
    assert [p["id"] for p in relaxed] == ["c"]  # live is fine now; lyric and covers never


async def test_clips_show_as_they_arrive(tmp_path: Path) -> None:
    fetcher = FakeFetcher()
    svc, stores, _ = _service(tmp_path, fetcher)
    published: list[Any] = []
    stores.on_change(lambda key: published.append(_shown(stores)) if key == STORE else None)
    _play(stores, "Band")
    await svc.follow()
    await asyncio.sleep(0.01)
    await _drain(svc)
    states = [(p or {}).get("state") for p in published]
    counts = [len((p or {}).get("clips", [])) for p in published]
    assert states[0] == "fetching" and counts[0] == 0
    assert ("fetching", 1) in zip(states, counts, strict=True)  # the first clip, alone
    assert (states[-1], counts[-1]) == ("ready", 2)


async def test_an_unfinished_fetch_carries_on(tmp_path: Path) -> None:
    fetcher = FakeFetcher()
    svc, stores, _ = _service(tmp_path, fetcher)
    folder = tmp_path / "hot" / "band"
    folder.mkdir()
    (folder / "clip-1.mp4").write_bytes(b"x")
    svc.library.write(
        folder, ArtistIndex(artist="Band", slug="band", clips=["clip-1.mp4"], complete=False)
    )
    _play(stores, "Band")
    await svc.follow()
    shown = _shown(stores)
    assert shown["state"] == "fetching" and len(shown["clips"]) == 1  # plays what it has
    await asyncio.sleep(0.01)
    await _drain(svc)
    assert fetcher.calls == ["Band"] and _shown(stores)["state"] == "ready"


def test_names_and_search_hints() -> None:
    assert parse_request("Selena (Selena Quintanilla)") == ("Selena", "Selena Quintanilla", None)
    assert parse_request("  Nelly ") == ("Nelly", None, None)
    assert parse_request("Beyoncé - Formation") == ("Beyoncé", None, "Formation")
    assert slugify("Los Tigres del Norte") == slugify("Tigres del Norte") == "tigres-del-norte"
    assert slugify("The Weeknd") == "weeknd"
    assert slugify("M.I.A.") == "m-i-a"
    picked = pick_videos(
        [_r("x", "M.I.A. - Paper Planes (Official Video)", channel="MIAVEVO")], "M.I.A.", 3
    )
    assert [p["id"] for p in picked] == ["x"]
    hinted = pick_videos(
        [_r("y", "Selena - Como La Flor (Official Video)", channel="Selena Quintanilla")],
        "Selena Quintanilla",
        3,
        also=("Selena",),
    )
    assert [p["id"] for p in hinted] == ["y"]


async def test_prefetch_queues_behind_the_playing_artist(tmp_path: Path) -> None:
    fetcher = FakeFetcher()
    svc, stores, _ = _service(tmp_path, fetcher)
    await svc.fetch_now("Cached")
    result = await svc.prefetch(["Cached", "One", "Two (Two Band)", "One"])
    assert result == {"queued": ["One", "Two"], "cached": ["Cached"], "waiting": ["One"]}
    _play(stores, "Playing")
    await svc.follow()
    await asyncio.sleep(0.01)
    assert [a for a, _, _ in svc._pending] == ["Playing", "One", "Two"]
    assert svc._pending[2] == ("Two", "Two Band", None)
    usage = await svc.usage()
    assert usage["queue"] == ["Playing", "One", "Two"]
    await _drain(svc)
    assert fetcher.calls == ["Cached", "Playing", "One", "Two"]


async def test_prefetch_api(client: Any) -> None:
    r = await client.post("/api/music-videos/prefetch", json={"artists": ["Nelly"]})
    assert r.status_code == 409  # not set up in tests
    assert (
        await client.post("/api/music-videos/prefetch", json={"artists": []})
    ).status_code == 422


# ── passing failures, races, stable URLs, the playing song ───────────────────


def _none_until(tmp_path: Path, slug: str) -> float:
    import json

    return float(json.loads((tmp_path / "music_videos_none.json").read_text())[slug])


async def test_nothing_found_is_a_30_day_rest(tmp_path: Path) -> None:
    svc, stores, _ = _service(tmp_path, FakeFetcher(fail=True))
    _play(stores, "Obscure")
    await svc.follow()
    await asyncio.sleep(0.01)
    await _drain(svc)
    assert _none_until(tmp_path, "obscure") - time.time() > 29 * 86400
    assert svc.last_error is not None and svc.last_error["permanent"] is True
    assert (await svc.usage())["last_error"]["artist"] == "Obscure"


async def test_a_passing_failure_keeps_its_clips_and_retries_soon(tmp_path: Path) -> None:
    svc, stores, _ = _service(tmp_path, FakeFetcher(passing=True))
    _play(stores, "Band")
    await svc.follow()
    await asyncio.sleep(0.01)
    await _drain(svc)
    shown = _shown(stores)
    assert shown["state"] == "fetching" and len(shown["clips"]) == 1  # clip-1 keeps playing
    assert (tmp_path / "hot" / "band" / "clip-1.mp4").exists()
    rest = _none_until(tmp_path, "band") - time.time()
    assert 3000 < rest <= 2 * 3600  # hours, not 30 days
    assert svc.last_error is not None and svc.last_error["permanent"] is False
    # Playing it again inside that window doesn't hammer YouTube.
    svc._artist = svc._heard = None
    svc._last = None
    await svc.follow()
    await asyncio.sleep(0.01)
    assert not svc._pending
    # A fetch that works clears the error.
    svc.fetcher = FakeFetcher()  # type: ignore[assignment]
    await svc.fetch_now("Band")
    assert svc.last_error is None


async def test_a_passing_failure_with_nothing_yet_says_none(tmp_path: Path) -> None:
    class Refused(FakeFetcher):
        async def fetch(self, artist: str, folder: Path, *a: Any, **k: Any) -> ArtistIndex:
            raise FetchError("search failed: HTTP 429")

    svc, stores, _ = _service(tmp_path, Refused())
    _play(stores, "Band")
    await svc.follow()
    await asyncio.sleep(0.01)
    await _drain(svc)
    assert _shown(stores)["state"] == "none"
    assert not (tmp_path / "hot" / "band").exists()
    assert _none_until(tmp_path, "band") - time.time() <= 2 * 3600


async def test_a_slow_lookup_never_covers_the_next_artist(tmp_path: Path) -> None:
    svc, stores, _ = _service(tmp_path, FakeFetcher())
    await svc.fetch_now("Slow")
    await svc.fetch_now("Quick")
    real = svc.library.find

    async def find(slug: str) -> Any:
        if slug == "slow":
            await asyncio.sleep(0.05)  # the archive taking its time
        return await real(slug)

    svc.library.find = find  # type: ignore[method-assign]
    _play(stores, "Slow")
    first = asyncio.create_task(svc.follow())
    await asyncio.sleep(0)
    _play(stores, "Quick")
    await svc.follow()
    await first
    assert _shown(stores)["slug"] == "quick"


async def test_clip_urls_hold_still_while_clips_arrive(tmp_path: Path) -> None:
    svc, stores, _ = _service(tmp_path, FakeFetcher())
    published: list[Any] = []
    stores.on_change(lambda key: published.append(_shown(stores)) if key == STORE else None)
    _play(stores, "Band")
    await svc.follow()
    await asyncio.sleep(0.01)
    await _drain(svc)
    first = next(p for p in published if p and p["clips"])["clips"][0]
    assert first == published[-1]["clips"][0]  # the kiosk's cached copy stays good
    assert first.endswith("?v=3.1234")


async def test_the_playing_songs_own_video_is_marked(tmp_path: Path) -> None:
    fetcher = FakeFetcher()
    svc, stores, _ = _service(tmp_path, fetcher)
    store = stores.get_or_create("nowPlaying", stale_after_s=60)
    store.publish({"artist": "Band", "title": "Other Song", "playing": True})
    await svc.follow()
    await asyncio.sleep(0.01)
    await _drain(svc)
    shown = _shown(stores)
    assert shown["videos"] == ["v1", "v2"]
    assert shown["song"] == [shown["clips"][1]]
    # The next song by the same artist: no lookup, no fetch, a new match.
    store.publish({"artist": "Band", "title": "Song (feat. Someone)", "playing": True})
    await svc.follow()
    assert _shown(stores)["song"] == [shown["clips"][0]] and fetcher.calls == ["Band"]
    store.publish({"artist": "Band", "title": "Not A Video", "playing": True})
    await svc.follow()
    assert _shown(stores)["song"] == []


def test_same_song() -> None:
    from pinedaview.music_videos import same_song

    assert same_song("Band - Song (Official Music Video)", "Song")
    assert same_song("Band - Song [4K]", "Song (feat. X) - 2011 Remaster")
    assert same_song("Bánd - Café Del Mar (Official Video)", "Cafe del Mar")
    assert same_song('Band "Don\'t Stop Me Now" Official Video', "Dont Stop Me Now")
    assert same_song("Band \u2013 Song \u2013 Official HD", "Song")
    assert not same_song("Band - Let It Go (Official Video)", "Go")
    assert not same_song("Band - Song Two (Official Video)", "Song")
    assert not same_song("Band - Song", "")
    # Longer titles may sit inside a busier one.
    assert same_song("Band - Long Song Title ft. X (Official Video) HD", "Long Song Title")


def test_analysis_parsing_and_dark_windows() -> None:
    from pinedaview.music_videos import _fps_filter, dark_window, parse_analysis

    err = (
        "  Duration: 00:03:30.50, start: 0.000000, bitrate: 900 kb/s\n"
        "  Stream #0:0[0x1](und): Video: h264 (High), yuv420p, 1280x720, 800 kb/s,"
        " 23.98 fps, 23.98 tbr, 24k tbn (default)\n"
        "[Parsed_showinfo_3 @ 0x1] n:0 pts:5 pts_time:4.004 duration:1\n"
        "[Parsed_showinfo_3 @ 0x1] n:1 pts:9 pts_time:61.2 duration:1\n"
        "  Stream #0:0: Video: wrapped_avframe, yuv420p, 256x144, 2 fps, 2 tbn\n"
    )
    out = "".join(
        f"frame:{i}    pts:{i}       pts_time:{i / 2:g}\nlavfi.signalstats.YAVG={y}\n"
        for i, y in enumerate([10.0] * 20 + [90.0] * 20)
    )
    seen = parse_analysis(out, err)
    assert seen.duration == pytest.approx(210.5)
    assert seen.scenes == [4.004, 61.2]
    assert seen.fps == pytest.approx(23.98)
    assert len(seen.brightness) == 40
    assert dark_window(seen.brightness, 0) is True  # 0-10 s: black
    assert dark_window(seen.brightness, 10) is False
    assert dark_window([], 0) is False  # no samples: not known to be dark
    assert _fps_filter(23.98) == "fps=23.98"
    assert _fps_filter(59.94) == "fps=30" and _fps_filter(None) == "fps=30"


async def test_the_listing_is_reused_until_something_changes(tmp_path: Path) -> None:
    svc, _, _ = _service(tmp_path, FakeFetcher())
    await svc.fetch_now("Band")
    scans: list[str] = []
    real = svc.library._scan

    def scan(root: Path, tier: str) -> Any:
        scans.append(tier)
        return real(root, tier)

    svc.library._scan = scan  # type: ignore[method-assign]
    await svc.usage()
    await svc.usage()
    assert scans == ["hot", "cold"]  # once, not once per mirror poll
    await svc.edit("band", hidden=True, hidden_clips=None)
    assert (await svc.usage())["artists"][0]["hidden"] is True
    await svc.delete("band")
    assert (await svc.usage())["hot_artists"] == 0


@pytest.mark.skipif(__import__("shutil").which("ffmpeg") is None, reason="needs ffmpeg")
async def test_analyse_and_cut_with_real_ffmpeg(tmp_path: Path) -> None:
    import subprocess

    from pinedaview.music_videos import VideoFetcher

    src = tmp_path / "src.mp4"
    subprocess.run(
        [
            "ffmpeg", "-v", "error", "-y",
            "-f", "lavfi", "-i", "color=black:s=640x360:d=12:r=24",
            "-f", "lavfi", "-i", "testsrc2=s=640x360:d=14:r=24",
            "-filter_complex", "[0][1]concat=n=2:v=1[v]", "-map", "[v]",
            "-c:v", "libx264", "-preset", "ultrafast", str(src),
        ],
        check=True,
    )  # fmt: skip
    fetcher = VideoFetcher()
    seen = await fetcher.analyse(src)
    assert seen.duration == pytest.approx(26, abs=0.2)
    assert seen.fps == pytest.approx(24)
    assert any(11 < s < 13 for s in seen.scenes)  # black → test pattern
    assert dark_window_at(seen, 0) and not dark_window_at(seen, 14)
    clip = tmp_path / "clip.mp4"
    assert await fetcher.cut(src, 14, clip, fps=seen.fps)
    probe = subprocess.run(
        ["ffmpeg", "-hide_banner", "-i", str(clip)], capture_output=True, text=True, check=False
    ).stderr
    assert "24 fps" in probe and "1280x720" in probe and "Audio" not in probe


def dark_window_at(seen: Any, start: float) -> bool:
    from pinedaview.music_videos import dark_window

    return dark_window(seen.brightness, start)


def test_backfill_contiguous_and_gapped(tmp_path: Path) -> None:
    from pinedaview.backfill import process_library_folder, run_backfill

    # 1. Contiguous artist (2 sources, 6 clips)
    good = tmp_path / "good"
    good.mkdir()
    idx_good = ArtistIndex(
        artist="Good Band",
        slug="good",
        sources=[{"id": "v1", "title": "Song 1"}, {"id": "v2", "title": "Song 2"}],
        clips=[f"clip-{i}.mp4" for i in range(1, 7)],
    )
    (good / "index.json").write_text(idx_good.model_dump_json())

    # 2. Gapped artist (2 sources, clips 1, 2, 4, 5, 6, 7)
    bad = tmp_path / "bad"
    bad.mkdir()
    idx_bad = ArtistIndex(
        artist="Bad Band",
        slug="bad",
        sources=[{"id": "v1", "title": "Song 1"}, {"id": "v2", "title": "Song 2"}],
        clips=["clip-1.mp4", "clip-2.mp4", "clip-4.mp4", "clip-5.mp4", "clip-6.mp4", "clip-7.mp4"],
    )
    (bad / "index.json").write_text(idx_bad.model_dump_json())

    # Dry run check
    res_dry = process_library_folder(good, dry_run=True)
    assert res_dry["status"] == "mapped"
    assert not (good / "index.json.bak-20261115").exists()

    # Full run
    results = run_backfill(tmp_path, dry_run=False)
    assert len(results["mapped"]) == 1
    assert "good:" in results["mapped"][0]
    assert len(results["needs_refetch"]) == 1
    assert "bad:" in results["needs_refetch"][0]

    # Check updated index
    updated = ArtistIndex.model_validate_json((good / "index.json").read_text())
    assert updated.clip_sources["clip-1.mp4"] == "v1"
    assert updated.clip_sources["clip-3.mp4"] == "v1"
    assert updated.clip_sources["clip-4.mp4"] == "v2"
    assert updated.clip_sources["clip-6.mp4"] == "v2"

    # Backup file exists
    baks = list(good.glob("index.json.bak-*"))
    assert len(baks) == 1

    # Second run recognizes already mapped
    res_again = process_library_folder(good)
    assert res_again["status"] == "already_mapped"


async def test_on_demand_song_fetch(tmp_path: Path) -> None:
    fetcher = FakeFetcher()
    svc, stores, _ = _service(tmp_path, fetcher)
    svc._song_debounce_s = 0.05

    # 1. First fetch artist
    await svc.fetch_now("Band")
    assert "Band" in fetcher.calls

    # 2. Play a song that IS already matched in idx.sources ("Song")
    _play(stores, "Band", title="Song")
    await svc.follow()
    await asyncio.sleep(0.08)
    assert not any("::" in c for c in fetcher.calls)
    shown = _shown(stores)
    assert shown["focus"] is True
    assert len(shown["song"]) > 0

    # 3. Play a song that is NOT matched ("Brand New Single")
    _play(stores, "Band", title="Brand New Single")
    await svc.follow()
    shown = _shown(stores)
    assert shown["focus"] is False
    assert len(shown["song"]) == 0

    # Wait for song debounce to trigger fetch
    await asyncio.sleep(0.08)
    await _drain(svc)
    assert "Band::Brand New Single" in fetcher.calls

    # Store published new clips and focus=True
    shown_after = _shown(stores)
    assert shown_after["focus"] is True
    assert len(shown_after["song"]) > 0
    assert len(shown_after["clips"]) == 5  # 2 original + 3 from song


async def test_on_demand_song_fetch_cancelled_on_skip(tmp_path: Path) -> None:
    fetcher = FakeFetcher()
    svc, stores, _ = _service(tmp_path, fetcher)
    svc._song_debounce_s = 0.1
    await svc.fetch_now("Band")

    # Start song
    _play(stores, "Band", title="Song To Skip")
    await svc.follow()

    # Skip 20ms later (well before 100ms debounce)
    await asyncio.sleep(0.02)
    _play(stores, "Band", title="Next Song")
    await svc.follow()

    await asyncio.sleep(0.12)
    await _drain(svc)
    assert "Band::Song To Skip" not in fetcher.calls


async def test_on_demand_song_fetch_remember_none(tmp_path: Path) -> None:
    fetcher = FakeFetcher(fail_for=("Impossible Song",))
    svc, stores, _ = _service(tmp_path, fetcher)
    svc._song_debounce_s = 0.05
    await svc.fetch_now("Band")

    _play(stores, "Band", title="Impossible Song")
    await svc.follow()
    await asyncio.sleep(0.08)
    await _drain(svc)

    assert "Band::Impossible Song" in fetcher.calls
    assert svc.library.nothing_for("band::impossible-song") is True

    # Playing it again does not re-fetch
    calls_len = len(fetcher.calls)
    _play(stores, "Band", title="Impossible Song")
    await svc.follow()
    await asyncio.sleep(0.08)
    await _drain(svc)
    assert len(fetcher.calls) == calls_len


async def test_prefetch_with_artist_and_song(tmp_path: Path) -> None:
    fetcher = FakeFetcher()
    svc, _stores, _ = _service(tmp_path, fetcher)
    await svc.fetch_now("Band")

    result = await svc.prefetch(["Band - Song", "Band - Unheard Track"])
    assert result["cached"] == ["Band - Song"]
    assert result["queued"] == ["Band - Unheard Track"]


async def test_pinned_stay_hot_and_archive_on_request(tmp_path: Path) -> None:
    svc, _, box = _service(tmp_path, FakeFetcher())
    for name in ("Pinned", "Other"):
        idx = await svc.fetch_now(name)
        assert idx is not None
        idx.bytes = 700 * 1024**2
        svc.library.write(tmp_path / "hot" / idx.slug, idx)
    assert (await svc.edit("pinned", None, None, pinned=True)) is not None
    box[0] = HouseholdPrefs(music_videos=MusicVideoPrefs(hot_limit_gb=1))
    await svc.keep_in_size()  # over, but the pinned one never goes
    assert (tmp_path / "hot" / "pinned").exists() and (tmp_path / "cold" / "other").exists()
    assert (await svc.usage())["pinned_bytes"] == 700 * 1024**2

    assert await svc.archive("pinned") == "moved"  # by hand: moved and unpinned
    found = await svc.library.find("pinned")
    assert found is not None and found[0] == "cold" and not found[2].pinned
    assert await svc.archive("pinned") == "cold"
    assert await svc.archive("nobody") == "missing"
    assert await svc.restore("pinned")
    await _settle(svc)
    assert (tmp_path / "hot" / "pinned" / "index.json").exists()
    # pinning an archived artist brings it back
    await svc.edit("other", None, None, pinned=True)
    await _settle(svc)
    assert (tmp_path / "hot" / "other").exists()


async def _settle(svc: Any) -> None:
    """Wait out the service's background moves (promote after restore or
    pin) instead of polling the disk for a fixed time, which a busy CI
    runner outlasted."""
    while svc._tasks:
        await asyncio.gather(*list(svc._tasks))


class FakeUpNext:
    def __init__(self, artist: str | None) -> None:
        self.next = artist

    async def artist(self) -> str | None:
        return self.next


async def test_up_next_comes_back_from_the_archive_before_it_plays(tmp_path: Path) -> None:
    svc, stores, box = _service(tmp_path, FakeFetcher())
    for name in ("Now", "Later"):
        assert await svc.fetch_now(name) is not None
    assert await svc.archive("later") == "moved"
    up = FakeUpNext("Later")
    svc.up_next = up  # type: ignore[assignment]
    assert await svc.check_upcoming() is None  # nothing playing: nothing to do
    _play(stores, "Now")
    await svc.follow()
    assert await svc.check_upcoming() == "promote"
    assert (tmp_path / "hot" / "later").exists() and not (tmp_path / "cold" / "later").exists()
    # kept hot while it's next, even with the cache over its limit
    box[0] = HouseholdPrefs(music_videos=MusicVideoPrefs(hot_limit_gb=1))
    for slug in ("now", "later"):
        found = await svc.library.find(slug)
        assert found is not None
        found[2].bytes = 700 * 1024**2
        svc.library.write(found[1], found[2])
    await svc.keep_in_size()
    assert (tmp_path / "hot" / "later").exists() and (tmp_path / "hot" / "now").exists()
    assert await svc.check_upcoming() == "ready"
    # someone new is next: fetched right after the playing artist
    svc._pending.clear()
    svc._pending.append(("Ahead1", None, None))
    up.next = "Brand New"
    assert await svc.check_upcoming() == "fetch"
    assert svc._pending[0][0] == "Brand New"
    assert (await svc.usage())["up_next"] == "brand-new"
    up.next = "Now"  # the same artist again: nothing to get ready
    assert await svc.check_upcoming() is None


async def test_up_next_reads_music_assistant() -> None:
    import httpx

    from pinedaview.music_videos import UpNext

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.headers["authorization"] == "Bearer t"
        body = json.loads(request.content)
        if body["command"] == "player_queues/all":
            return httpx.Response(200, json=[{"queue_id": "q1", "display_name": "Kitchen"}])
        assert body["args"] == {"queue_id": "q1"}
        return httpx.Response(
            200,
            json={"next_item": {"name": "X - Y", "media_item": {"artists": [{"name": "Selena"}]}}},
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
        up = UpNext("http://ma:8095", "Kitchen", "t", http)
        assert await up.artist() == "Selena"

    async with httpx.AsyncClient(
        transport=httpx.MockTransport(lambda _: httpx.Response(500))
    ) as http:
        assert await UpNext("http://ma:8095", "Kitchen", "t", http).artist() is None


async def test_archive_and_restore_api(client: Any) -> None:
    assert (await client.post("/api/music-videos/x/archive")).status_code == 404
    assert (await client.post("/api/music-videos/x/restore")).status_code == 404
    assert (await client.patch("/api/music-videos/x", json={"pinned": True})).status_code == 404


def test_song_video_skips_other_songs_and_takes_duets() -> None:
    from pinedaview.music_videos import pick_song_video

    results = [
        _r("a", "Alejandro Fernández - Duele (Official Video)", channel="Alejandro Fernández"),
        _r("b", "Alejandro Fernández - Me Está Doliendo (Official Video)"),
    ]
    picked = pick_song_video(results, "Alejandro Fernández", "Me Está Doliendo", set())
    assert picked is not None and picked["id"] == "b"  # not the top hit, another song
    duet = [
        _r("c", "Bruno Mars, Anderson .Paak, Silk Sonic - Leave the Door Open [Official Video]")
    ]
    picked = pick_song_video(duet, "Anderson .Paak", "Leave The Door Open", set())
    assert picked is not None and picked["id"] == "c"
    lyric = [_r("d", "Anderson .Paak - Leave The Door Open (Official Lyric Video)")]
    assert pick_song_video(lyric, "Anderson .Paak", "Leave The Door Open", set()) is None
    assert pick_song_video(results, "Alejandro Fernández", "Other Song", set()) is None


def test_sounds_spoken() -> None:
    assert sounds_spoken({"artist": "The Daily", "genre": "Podcast"})
    assert sounds_spoken({"artist": "Stephen King", "genre": "Audiobooks"})
    assert sounds_spoken({"artist": "The Atlantic", "album": "Apple News+"})
    assert sounds_spoken({"artist": "Someone", "duration_s": 3600})
    assert not sounds_spoken({"artist": "*NSYNC", "genre": "Pop", "duration_s": 200})
    assert not sounds_spoken({"artist": "Talking Heads", "genre": "New Wave"})


async def test_spoken_media_shows_no_videos(tmp_path: Path) -> None:
    fetcher = FakeFetcher()
    svc, stores, _ = _service(tmp_path, fetcher, songs=FakeSongs(spoken=("Top Stories",)))
    # a genre that says podcast: nothing at all, even for a known artist
    stores.get_or_create("nowPlaying", stale_after_s=60).publish(
        {"artist": "Band", "title": "Ep. 4", "genre": "Podcast", "playing": True}
    )
    await svc.follow()
    assert _shown(stores) is None
    # no genre, but not a song Deezer knows: no fetch, the cover shows
    _play(stores, "Apple News Today", title="Top Stories")
    await svc.follow()
    await asyncio.sleep(0.01)
    assert _shown(stores) is None and not svc._pending and fetcher.calls == []


async def test_song_check_asks_deezer() -> None:
    import httpx

    acts = {
        "*NSYNC": [{"id": 1, "name": "N Sync", "nb_fan": 300000}],
        "Small Band": [{"id": 2, "name": "Small Band", "nb_fan": 900}],
        "The New York Times": [{"id": 3, "name": "New York Times", "nb_fan": 374}],
    }
    songs = [{"title": "Real Song (Remastered)", "artist": {"name": "Small Band"}}]

    def answer(req: httpx.Request) -> httpx.Response:
        q = req.url.params.get("q", "")
        if req.url.path == "/search/artist":
            if q == "down":
                return httpx.Response(500)
            return httpx.Response(200, json={"data": acts.get(q, [])})
        if req.url.path == "/artist/2/top":
            return httpx.Response(200, json={"data": songs})
        return httpx.Response(200, json={"data": []})

    async with httpx.AsyncClient(transport=httpx.MockTransport(answer)) as http:
        check = SongCheck(http)
        assert await check.is_song("*NSYNC", "Bye Bye Bye")  # a big act: any track
        assert await check.is_song("Small Band", "Real Song - Live")
        assert not await check.is_song("Small Band", "Our tour diary, part 2")
        assert not await check.is_song("The New York Times", "How a town fought back")
        assert not await check.is_song("Apple News Today", "Monday")  # no such act
        assert await check.is_song("down", "anything")  # unreachable: fetch as before


def test_ytdlp_argv_adds_proxy_and_cookies_only_when_set(tmp_path: Path) -> None:
    from pinedaview.music_videos import ytdlp_argv

    plain = ytdlp_argv()
    assert plain[1:3] == ["-m", "yt_dlp"] and "--sleep-requests" in plain
    assert "--proxy" not in plain and "--cookies" not in plain
    full = ytdlp_argv("socks5h://127.0.0.1:1080", tmp_path / "c.txt")
    assert full[full.index("--proxy") + 1] == "socks5h://127.0.0.1:1080"
    assert full[full.index("--cookies") + 1] == str(tmp_path / "c.txt")

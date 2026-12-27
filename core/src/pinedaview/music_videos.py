# SPDX-License-Identifier: Apache-2.0
"""Music videos: while music plays, the kiosk shows silent 10-second clips
from the current artist's music videos, shuffled, full screen.

Everything heavy happens here, never on the kiosk: the first time an artist
plays, ``VideoFetcher`` searches YouTube (yt-dlp, metadata only), downloads
up to three official videos (video stream only, 720p at most), cuts three
clips from each at scene changes away from the intro and credits, and keeps
just the clips (H.264 720p, no audio track). The kiosk only ever plays those.

Clips live in a hot cache (``[music_videos] hot_dir``) and, once nobody has
played an artist much lately (``heat``), move to a cold archive (``cold_dir``, an NFS
share) when the hot cache passes its size limit; an archived artist comes
back to hot the next time it plays. Either tier may be missing (no cold dir,
an unreachable share): the code treats it as empty and carries on.

Private use only: clips are cut from videos for this household's own screen
and never published or shared (docs/DECISIONS.md).
"""

from __future__ import annotations

import asyncio
import collections
import contextlib
import json
import logging
import re
import shutil
import sys
import tempfile
import time
import unicodedata
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import httpx
from pydantic import BaseModel, Field

from pinedaview.config import MusicVideosConfig, Settings
from pinedaview.household import HouseholdPrefs
from pinedaview.stores import StoreRegistry

logger = logging.getLogger(__name__)

STORE = "musicVideos"
INDEX = "index.json"
POSTER = "poster.jpg"
NONE_DAYS = 30
RETRY_AFTER_S = 2 * 3600.0
"""After a fetch that failed for a passing reason (YouTube refusing, yt-dlp
out of date, no network), when to try that artist again."""
FETCH_DEBOUNCE_S = 5.0
SONG_DEBOUNCE_S = 30.0
"""How long a track must play uninterrupted before fetching its video on demand."""
MAX_SONG_VIDEOS = 20
"""Maximum videos cut per artist, including on-demand song fetches."""
TIER_EVERY_S = 900.0
HEAT_HALF_LIFE_S = 14 * 86400.0
UPCOMING_EVERY_S = 20.0
"""How often Music Assistant is asked what plays next, while music plays."""
"""A play's weight halves every two weeks: what's played often and lately stays hot."""
LISTING_TTL_S = 300.0
"""How long a library listing is reused; any change made here clears it."""
FREE_FLOOR_BYTES = 5 * 1024**3
CLIP_SECONDS = 10
CLIP_WIDTH = 1280  # 720p; the Pi decodes H.264 in hardware
MAX_FPS = 30.0
"""Clips keep their video's frame rate up to this: a 24 fps video isn't
padded to 30 with repeated frames the Pi would decode for nothing."""
ANALYSE_WIDTH = 256  # scene changes and brightness read just as well this small
DARK_YAVG = 22.0
"""Average brightness (0-255) under which a clip is mostly black: a fade, a
title card on black. Not worth a slot."""
CLIP_REV = 3  # bump when existing clips are re-encoded in place
# Titles that aren't the music video itself.
_SKIP_WORDS = re.compile(
    r"\b(lyric|lyrics|audio|visuali[sz]er|live|reaction|cover|karaoke|instrumental|"
    r"tiny desk|interview|behind the scenes|making of|teaser|trailer|8d|slowed|sped up|"
    r"full album|playlist)\b",
    re.IGNORECASE,
)
_MIN_S, _MAX_S = 120, 540


class ArtistIndex(BaseModel):
    """One artist's folder (``<tier>/<slug>/index.json``)."""

    artist: str
    slug: str
    clips: list[str] = Field(default_factory=list)
    hidden_clips: list[str] = Field(default_factory=list)
    hidden: bool = False
    sources: list[dict[str, Any]] = Field(default_factory=list)
    fetched_at: float = 0.0
    last_played: float = 0.0
    plays: int = 0
    heat: float = 0.0
    """Plays, each fading by half every ``HEAT_HALF_LIFE_S``, as of ``heat_at``.
    Ranks the tiers: the coldest go to the archive first. Fetching isn't playing."""
    heat_at: float = 0.0
    pinned: bool = False
    """Kept in the hot cache whatever its heat (set in the phone menu)."""
    bytes: int = 0
    complete: bool = True
    """False while its videos are still being fetched (clips arrive one by one)."""
    search: str | None = None
    """What to search for instead of the name, when the name is ambiguous."""
    clip_sources: dict[str, str] = Field(default_factory=dict)
    """Clip name → the id of the video it was cut from (in ``sources``).
    Folders fetched before this existed have none: their clips just shuffle."""
    generation: float = 0.0
    """When this set of clips was started. It versions the clip URLs, so they
    stay the same while clips arrive and the kiosk caches each one once.
    0 on older folders, which version by ``fetched_at`` instead."""


def heat_now(idx: ArtistIndex, now: float | None = None) -> float:
    """How hot it is now. Folders from before heat counted a fetch as a play,
    so their first play is ignored (backfilled artists start cold)."""
    now = time.time() if now is None else now
    heat, at = (idx.heat, idx.heat_at) if idx.heat_at else (max(idx.plays - 1, 0), idx.last_played)
    return float(heat * 0.5 ** (max(now - at, 0.0) / HEAT_HALF_LIFE_S))


def record_play(idx: ArtistIndex, now: float | None = None) -> None:
    now = time.time() if now is None else now
    idx.heat, idx.heat_at = heat_now(idx, now) + 1.0, now
    idx.last_played, idx.plays = now, idx.plays + 1


def tier_rank(idx: ArtistIndex, now: float) -> tuple[float, float]:
    """Coldest first: least heat, then least recently played or fetched."""
    return heat_now(idx, now), idx.last_played or idx.fetched_at


class ArtistView(ArtistIndex):
    tier: str
    """Where its clips are now: "hot" or "cold"."""
    score: float = 0.0
    """Its heat as of the listing (``heat_now``), for the menu's Most played."""


def slugify(artist: str) -> str:
    text = unicodedata.normalize("NFKD", artist).encode("ascii", "ignore").decode()
    slug = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    # "Los Tigres del Norte" and "Tigres del Norte" are one artist's clips.
    slug = re.sub(r"^(the|los|las)-(?=.)", "", slug)
    return slug[:60] or "artist"


def parse_request(line: str) -> tuple[str, str | None, str | None]:
    """ "Selena (Selena Quintanilla)" → ("Selena", "Selena Quintanilla", None)
    "Beyoncé - Formation" → ("Beyoncé", None, "Formation")
    "Name" → ("Name", None, None): the artist as it plays, search override,
    and optional song name."""
    song: str | None = None
    search: str | None = None
    line = line.strip()
    if re.search(r"\s+[-\u2013]\s+", line):
        parts = re.split(r"\s+[-\u2013]\s+", line, maxsplit=1)
        if len(parts) == 2 and parts[0].strip() and parts[1].strip():
            line, song = parts[0].strip(), parts[1].strip()
    m = re.fullmatch(r"\s*(.+?)\s*\(\s*(.+?)\s*\)\s*", line)
    if m:
        artist, search = m.group(1), m.group(2)
    else:
        artist = line
    return artist, search, song


def main_artist(artist: str) -> str:
    """The lead artist of "A feat. B" / "A & B" / "A, B" — whose videos to look for."""
    head = re.split(r"\s+(?:feat\.?|ft\.?|featuring|with|x)\s+|\s*[,;/]\s*", artist, maxsplit=1)
    return head[0].strip() or artist.strip()


def joint_lead(artist: str) -> str | None:
    """ "Gorillaz & De La Soul" → "Gorillaz": the first-named act of a joint
    credit, tried only after the full name finds nothing (so "Simon &
    Garfunkel" keeps its own clips). None when it isn't a joint credit."""
    head = re.split(r"\s+(?:&|and|\+)\s+", artist.strip(), maxsplit=1)
    return head[0].strip() if len(head) == 2 and head[0].strip() else None


def _channel_is(channel: str, name: str) -> bool:
    """ "Band", "BandVEVO", "Band - Topic", "Band Official" all count as Band's own."""
    bare = re.sub(r"vevo$|\s*-\s*topic$|\s+official$", "", channel.lower().strip()).strip()
    return bare.replace(" ", "") == name.replace(" ", "")


# Never these, even when an artist has few videos.
_NEVER_WORDS = re.compile(
    r"\b(lyric|lyrics|audio|visuali[sz]er|reaction|cover|karaoke|instrumental|interview|"
    r"8d|slowed|sped up|full album|playlist|tutorial|lesson)\b",
    re.IGNORECASE,
)


def pick_videos(
    results: list[dict[str, Any]],
    artist: str,
    want: int,
    *,
    relaxed: bool = False,
    skip_ids: set[str] | None = None,
    also: tuple[str, ...] = (),
) -> list[dict[str, Any]]:
    """Music videos for ``artist`` from yt-dlp search results, best first.
    Strict: official videos from their channel or titled "Artist - Song".
    Relaxed (an artist with few official ones): any of their uploads with
    their name on it, live ones included, never lyric/audio/covers."""
    names = [n.lower().strip() for n in (artist, *also) if n.strip()]
    skip_ids = skip_ids or set()
    # The name, then anything but a letter ("M.I.A. - Paper Planes").
    leads = re.compile(
        r"^\W*(?:" + "|".join(re.escape(n) for n in names) + r")(?!\w)", re.IGNORECASE
    )
    picked: list[tuple[int, dict[str, Any]]] = []
    for r in results:
        rank = _video_rank(r, names, leads, relaxed=relaxed, skip_ids=skip_ids)
        if rank is not None:
            picked.append((rank, r))
    picked.sort(key=lambda p: p[0])
    return _one_per_song([r for _, r in picked], want)


def _video_rank(
    r: dict[str, Any],
    names: list[str],
    leads: re.Pattern[str],
    *,
    relaxed: bool,
    skip_ids: set[str],
) -> int | None:
    """How good a pick: 0 for an official video on their own channel, up to 2.

    None when it isn't one of theirs, or is too short, too long, age-limited
    or skipped.
    """
    title = str(r.get("title") or "")
    channel = str(r.get("channel") or r.get("uploader") or "")
    duration = r.get("duration")
    if not r.get("id") or not isinstance(duration, int | float) or r.get("age_limit"):
        return None
    if str(r["id"]) in skip_ids or not (_MIN_S <= duration <= _MAX_S):
        return None
    if (_NEVER_WORDS if relaxed else _SKIP_WORDS).search(title):
        return None
    own = any(_channel_is(channel, n) for n in names)
    official = "official" in title.lower()
    # Their own channel, or a title that starts with their name ("Band - Song").
    if not (own or (leads.search(title) and (official or relaxed))):
        return None
    return (0 if own else 1) + (0 if official else 1)


def _one_per_song(videos: list[dict[str, Any]], want: int) -> list[dict[str, Any]]:
    """The first ``want`` videos, one per song title."""
    seen: set[str] = set()
    out = []
    for r in videos:
        key = re.sub(r"\(.*?\)|\[.*?\]", "", str(r.get("title"))).strip().lower()
        if key in seen:
            continue  # the same song from two channels
        seen.add(key)
        out.append(r)
        if len(out) >= want:
            break
    return out


def pick_song_video(
    results: list[dict[str, Any]], artist: str, song: str, skip_ids: set[str]
) -> dict[str, Any] | None:
    """The best video of this one song: only results titled as the song count
    (the top hit is often another of their songs), strict picks first, then
    relaxed ones, then an official video naming them anywhere in the title (a
    duet or a feature: "Bruno Mars, Anderson .Paak - Leave the Door Open")."""
    matching = [r for r in results if same_song(str(r.get("title") or ""), song)]
    for relaxed in (False, True):
        if picks := pick_videos(matching, artist, 1, relaxed=relaxed, skip_ids=skip_ids):
            return picks[0]
    named = re.compile(r"(?<!\w)" + re.escape(artist.strip()) + r"(?!\w)", re.IGNORECASE)
    for r in matching:
        t = str(r.get("title") or "")
        d = r.get("duration")
        if (
            r.get("id")
            and str(r["id"]) not in skip_ids
            and not r.get("age_limit")
            and isinstance(d, int | float)
            and _MIN_S <= d <= _MAX_S
            and "official" in t.lower()
            and named.search(t)
            and not _SKIP_WORDS.search(t)
        ):
            return r
    return None


_FILLER = frozenset(
    [
        "official",
        "music",
        "video",
        "videoclip",
        "clip",
        "hd",
        "4k",
        "hq",
        "remastered",
        "remaster",
        "version",
        "visualiser",
    ]
)
_TAIL = re.compile(
    r"\s[-\u2013]\s(?:\d{4}\s)?(?:remaster(?:ed)?|live|radio edit|single version|mono|stereo|"
    r"edit|mix)\b.*$",
    re.IGNORECASE,
)


def _words(text: str, drop: frozenset[str] = frozenset()) -> list[str]:
    text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode().lower()
    text = re.sub(r"\(.*?\)|\[.*?\]", " ", text)
    text = re.sub(r"\b(?:feat|ft|featuring)\b.*", " ", text)
    return [w for w in re.findall(r"[a-z0-9]+", text.replace("'", "")) if w not in drop]


def same_song(video_title: str, track_title: str) -> bool:
    """Whether a video ("Band - Song (Official Video)") is of the playing
    track ("Song (feat. X) - 2011 Remaster"). Exact on the song's words, so
    "Go" doesn't match "Let It Go"; containment only for longer titles."""
    track = _words(_TAIL.sub("", track_title))
    if not track:
        return False
    parts = re.split(r"\s+[-\u2013|]\s+|\s*[\"\u201c\u201d]\s*", video_title)
    if any(_words(p, _FILLER) == track for p in parts if p.strip()):
        return True
    if len(track) < 3:
        return False
    return f" {' '.join(track)} " in f" {' '.join(_words(video_title, _FILLER))} "


def dark_window(brightness: list[tuple[float, float]], start: float) -> bool:
    """Whether the clip starting at ``start`` would be mostly black, from the
    (time, average brightness) samples taken while looking for scene changes."""
    inside = [y for t, y in brightness if start <= t < start + CLIP_SECONDS]
    return bool(inside) and sum(inside) / len(inside) < DARK_YAVG


def cut_points(duration: float, scenes: list[float], count: int) -> list[float]:
    """Where to start ``count`` clips: one per even slice of the middle 15-85%
    of the video, at its first scene change (a cut reads as a fresh shot),
    else the slice's start."""
    lo, hi = duration * 0.15, duration * 0.85 - CLIP_SECONDS
    if hi <= lo:
        return [max(0.0, (duration - CLIP_SECONDS) / 2)] if duration > CLIP_SECONDS else []
    span = (hi - lo) / count
    out = []
    for i in range(count):
        a, b = lo + i * span, lo + (i + 1) * span
        inside = [s for s in scenes if a <= s < b]
        out.append(round((inside[0] + 0.05) if inside else a, 2))
    return out


def parse_analysis(out: str, err: str) -> Analysis:
    """``VideoFetcher.analyse``'s ffmpeg output: scene changes from showinfo
    (stderr), brightness from metadata=print (stdout)."""
    dur = re.search(r"Duration: (\d+):(\d+):([\d.]+)", err)
    duration = (
        int(dur.group(1)) * 3600 + int(dur.group(2)) * 60 + float(dur.group(3)) if dur else 0.0
    )
    fps = re.search(r"Stream #0:\d+.*?: Video: .*?, ([\d.]+) fps", err)
    return Analysis(
        duration=duration,
        scenes=[float(m) for m in re.findall(r"pts_time:([0-9.]+)", err)],
        brightness=[
            (float(t), float(y))
            for t, y in re.findall(
                r"pts_time:([0-9.]+)\s*\n\s*lavfi\.signalstats\.YAVG=([0-9.]+)", out
            )
        ],
        fps=float(fps.group(1)) if fps else None,
    )


# ── what plays next (Music Assistant) ────────────────────────────────────────


def read_ma_token(cfg: MusicVideosConfig) -> str | None:
    if cfg.music_assistant_token_file is None:
        return None
    try:
        for line in cfg.music_assistant_token_file.read_text().splitlines():
            if line.startswith("MUSIC_ASSISTANT_TOKEN="):
                return line.split("=", 1)[1].strip().strip('"') or None
    except OSError as exc:
        logger.warning("music videos: can't read the Music Assistant token: %s", exc)
    return None


# Genres that mean speech, not a song: the Podcasts app, Books, Apple News.
SPOKEN_GENRE = re.compile(
    r"podcast|audio\s*book|spoken|news|talk|speech|lecture|education|sermon|"
    r"religion|self.?help|true crime|society|storytelling",
    re.IGNORECASE,
)
SPOKEN_NAME = re.compile(r"\bapple news\b|\bpodcasts?\b|\baudiobooks?\b", re.IGNORECASE)
LONG_TRACK_S = 25 * 60
"""Longer than this is a chapter or an episode, not a song."""


def sounds_spoken(track: dict[str, Any]) -> bool:
    """Whether what's playing is plainly not music (a podcast, an audiobook,
    Apple News), from its genre, names or length alone."""
    if SPOKEN_GENRE.search(str(track.get("genre") or "")):
        return True
    names = f"{track.get('artist') or ''} {track.get('album') or ''}"
    if SPOKEN_NAME.search(names):
        return True
    try:
        return float(track.get("duration_s") or 0) > LONG_TRACK_S
    except (TypeError, ValueError):
        return False


BIG_ARTIST_FANS = 100_000
"""A Deezer artist this followed is a music act: any of their tracks counts."""


def _squash(name: str) -> str:
    return "".join(_words(name))


def _core_title(title: str) -> list[str]:
    """A title's words before any " - Remix"/"(feat. X)" tail."""
    return _words(re.split(r"\s+[-\u2013]\s+", title)[0])


def titles_match(a: str, b: str) -> bool:
    x, y = _core_title(a), _core_title(b)
    if not x or not y:
        return False
    if x == y:
        return True
    short, long = sorted((x, y), key=len)
    return len(short) >= 2 and f" {' '.join(short)} " in f" {' '.join(long)} "


class SongCheck:
    """Asks Deezer's public catalogue whether an artist and title is music
    before an unknown artist's videos are fetched, so a news story, a YouTube
    video or a podcast episode with no genre doesn't fill the library with
    junk. Music is a big Deezer act, or a smaller one with this title among
    their tracks. When Deezer can't be reached it says yes (fetch as before)."""

    API = "https://api.deezer.com"

    def __init__(self, http: httpx.AsyncClient | None = None) -> None:
        self._http = http
        self._seen: dict[str, bool] = {}

    async def is_song(self, artist: str, title: str) -> bool:
        key = f"{slugify(artist)}::{slugify(title)}"
        if key in self._seen:
            return self._seen[key]
        http = self._http or httpx.AsyncClient(timeout=5)
        try:
            found = await self._ask(http, artist, title)
        except (httpx.HTTPError, ValueError, KeyError, TypeError) as exc:
            logger.debug("music videos: Deezer didn't answer: %s", exc)
            return True  # don't remember an outage
        finally:
            if self._http is None:
                await http.aclose()
        if not found:
            logger.info("music videos: %r by %r isn't music we know, no videos", title, artist)
        if len(self._seen) > 1000:
            self._seen.clear()
        self._seen[key] = found
        return found

    async def _get(self, http: httpx.AsyncClient, path: str, **params: Any) -> list[Any]:
        r = await http.get(f"{self.API}{path}", params=params, timeout=5)
        r.raise_for_status()
        body = r.json()
        if not isinstance(body, dict) or "error" in body:
            raise ValueError(f"Deezer said {body!r:.80}")
        return list(body.get("data") or [])

    async def _ask(self, http: httpx.AsyncClient, artist: str, title: str) -> bool:
        lead = joint_lead(artist) or artist
        names = {_squash(artist), _squash(lead)}
        acts = [
            a
            for a in await self._get(http, "/search/artist", q=lead, limit=5)
            if _squash(str(a.get("name") or "")) in names
        ]
        if not acts:
            return False
        act = max(acts, key=lambda a: int(a.get("nb_fan") or 0))
        if int(act.get("nb_fan") or 0) >= BIG_ARTIST_FANS:
            return True
        if not title.strip():
            return False
        tracks = await self._get(http, f"/artist/{int(act['id'])}/top", limit=100)
        tracks += await self._get(http, "/search", q=f"{artist} {title}", limit=25)
        return any(
            titles_match(str(t.get("title") or ""), title)
            and _squash(str((t.get("artist") or {}).get("name") or "")) in names
            for t in tracks
            if isinstance(t, dict)
        )


class UpNext:
    """Asks Music Assistant who plays next on the kiosk's speaker, so an
    archived artist is back in the hot cache (or a new one fetched) before
    their song starts. The kiosk itself only hears what's playing now."""

    def __init__(self, url: str, player: str, token: str, http: httpx.AsyncClient | None = None):
        self._url = url.rstrip("/") + "/api"
        self._player = player
        self._token = token
        self._http = http
        self._queue_id: str | None = None

    async def _cmd(self, command: str, **args: Any) -> Any:
        http = self._http or httpx.AsyncClient(timeout=5)
        try:
            r = await http.post(
                self._url,
                json={"command": command, "args": args},
                headers={"Authorization": f"Bearer {self._token}"},
                timeout=5,
            )
            r.raise_for_status()
            return r.json()
        finally:
            if self._http is None:
                await http.aclose()

    async def artist(self) -> str | None:
        """The next queued track's artist, or None (nothing next, MA away)."""
        try:
            if self._queue_id is None:
                for q in await self._cmd("player_queues/all") or []:
                    if str(q.get("display_name") or "").casefold() == self._player.casefold():
                        self._queue_id = str(q.get("queue_id"))
                if self._queue_id is None:
                    return None
            q = await self._cmd("player_queues/get", queue_id=self._queue_id) or {}
        except (httpx.HTTPError, ValueError) as exc:
            logger.debug("music videos: Music Assistant didn't answer: %s", exc)
            self._queue_id = None
            return None
        item = q.get("next_item") or {}
        media = item.get("media_item") or {}
        if str(media.get("media_type") or "track") != "track":
            return None  # a podcast episode, an audiobook or radio: no videos
        names = [str(a.get("name") or "") for a in media.get("artists") or []]
        if names and names[0].strip():
            return names[0].strip()
        name = str(item.get("name") or "")
        return name.split(" - ", 1)[0].strip() if " - " in name else None


# ── storage ──────────────────────────────────────────────────────────────────


def _dir_bytes(path: Path) -> int:
    return sum(f.stat().st_size for f in path.rglob("*") if f.is_file())


@dataclass
class Library:
    hot: Path | None
    cold: Path | None
    state_dir: Path
    _listing: tuple[float, list[ArtistView]] | None = field(default=None, repr=False)
    """The last full listing and when it was made. The kiosk mirror asks for
    it every 15 s, and making it reads every index on the NFS archive."""

    def changed(self) -> None:
        """Something was written, moved or deleted: list afresh next time."""
        self._listing = None

    # Cold is an NFS share: anything touching it runs in a thread with a timeout.
    async def cold_ok(self) -> bool:
        if self.cold is None:
            return False
        try:
            return await asyncio.wait_for(asyncio.to_thread(self.cold.is_dir), 5)
        except TimeoutError:
            logger.warning("music videos: the cold archive isn't answering")
            return False

    def _read(self, folder: Path) -> ArtistIndex | None:
        try:
            return ArtistIndex.model_validate_json((folder / INDEX).read_text())
        except (OSError, ValueError):
            return None

    def write(self, folder: Path, index: ArtistIndex) -> None:
        tmp = folder / (INDEX + ".tmp")
        tmp.write_text(index.model_dump_json(indent=1))
        tmp.replace(folder / INDEX)
        self.changed()

    async def find(self, slug: str) -> tuple[str, Path, ArtistIndex] | None:
        if self.hot is not None and (idx := self._read(self.hot / slug)) is not None:
            return "hot", self.hot / slug, idx
        if await self.cold_ok():
            assert self.cold is not None
            folder = self.cold / slug
            idx = await asyncio.wait_for(asyncio.to_thread(self._read, folder), 10)
            if idx is not None:
                return "cold", folder, idx
        return None

    def _scan(self, root: Path, tier: str) -> list[ArtistView]:
        out = []
        for folder in sorted(root.iterdir()) if root.is_dir() else []:
            idx = self._read(folder) if folder.is_dir() else None
            if idx is not None:
                out.append(ArtistView(**idx.model_dump(), tier=tier, score=heat_now(idx)))
        return out

    async def all(self) -> list[ArtistView]:
        if self._listing is not None and time.monotonic() - self._listing[0] < LISTING_TTL_S:
            return self._listing[1]
        rows = self._scan(self.hot, "hot") if self.hot is not None else []
        complete = True
        if await self.cold_ok():
            assert self.cold is not None
            try:
                rows += await asyncio.wait_for(asyncio.to_thread(self._scan, self.cold, "cold"), 20)
            except TimeoutError:
                complete = False
        rows.sort(key=lambda r: -r.last_played)
        if complete:  # never keep a listing that's missing the archive
            self._listing = (time.monotonic(), rows)
        return rows

    # The "nothing to show for this artist" memory.

    def _none_path(self) -> Path:
        return self.state_dir / "music_videos_none.json"

    def nothing_for(self, slug: str) -> bool:
        try:
            until = json.loads(self._none_path().read_text()).get(slug, 0)
        except (OSError, ValueError):
            return False
        return bool(until and until > time.time())

    def remember_nothing(
        self, slug: str, forget: bool = False, for_s: float = NONE_DAYS * 86400
    ) -> None:
        """Don't look for this artist again for ``for_s`` (30 days when there
        really is nothing; a couple of hours after a passing failure)."""
        try:
            data = json.loads(self._none_path().read_text())
        except (OSError, ValueError):
            data = {}
        if forget:
            if slug not in data:
                return
            data.pop(slug, None)
        else:
            data[slug] = time.time() + for_s
        with contextlib.suppress(OSError):
            self._none_path().parent.mkdir(parents=True, exist_ok=True)
            self._none_path().write_text(json.dumps(data))


# ── fetching ─────────────────────────────────────────────────────────────────


class FetchError(RuntimeError):
    """``permanent``: this artist really has nothing usable (remembered for
    30 days). Otherwise a passing failure, such as YouTube refusing a
    download or a stale yt-dlp, tried again in a couple of hours."""

    def __init__(self, message: str, *, permanent: bool = False) -> None:
        super().__init__(message)
        self.permanent = permanent


@dataclass
class Analysis:
    duration: float
    scenes: list[float]
    """Where the picture cuts to a new shot, in seconds."""
    brightness: list[tuple[float, float]]
    """(seconds, average brightness 0-255), twice a second."""
    fps: float | None


def _fps_filter(fps: float | None) -> str:
    return f"fps={min(fps, MAX_FPS):g}" if fps and fps > 0 else f"fps={MAX_FPS:g}"


async def _run(cmd: list[str], timeout: float) -> tuple[int, str, str]:
    proc = await asyncio.create_subprocess_exec(
        *cmd, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE
    )
    try:
        out, err = await asyncio.wait_for(proc.communicate(), timeout)
    except TimeoutError:
        proc.kill()
        await proc.wait()
        raise FetchError(f"{cmd[0]} timed out") from None
    return proc.returncode or 0, out.decode(errors="replace"), err.decode(errors="replace")


def ytdlp_argv(proxy: str | None = None, cookies: Path | None = None) -> list[str]:
    """How yt-dlp runs: a request a second (bursts got the home IP flagged),
    node for YouTube's JS challenges when installed, and the configured
    proxy and cookies."""
    argv = [sys.executable, "-m", "yt_dlp", "--sleep-requests", "1"]
    if node := shutil.which("node"):
        argv += ["--js-runtimes", f"node:{node}"]
    if proxy:
        argv += ["--proxy", proxy]
    if cookies:
        argv += ["--cookies", str(cookies)]
    return argv


class VideoFetcher:
    """Turns an artist's name into a folder of clips."""

    def __init__(
        self,
        ytdlp: list[str] | None = None,
        ffmpeg: str = "ffmpeg",
        max_videos: int = 10,
        min_videos: int = 3,
        clips_per_video: int = 3,
        max_song_videos: int = MAX_SONG_VIDEOS,
    ) -> None:
        self.ytdlp = ytdlp or [sys.executable, "-m", "yt_dlp"]
        self.ffmpeg = ffmpeg
        self.max_videos = max_videos
        self.min_videos = min_videos
        self.clips = clips_per_video
        self.max_song_videos = max_song_videos

    async def search(
        self, artist: str, words: str = "official music video"
    ) -> list[dict[str, Any]]:
        query = f"ytsearch20:{main_artist(artist)} {words}"
        code, out, err = await _run(
            [*self.ytdlp, "--flat-playlist", "--dump-json", "--no-warnings", query], 90
        )
        if code != 0:
            raise FetchError(f"search failed: {err.strip()[-200:]}")
        rows = []
        for line in out.splitlines():
            with contextlib.suppress(ValueError):
                rows.append(json.loads(line))
        return rows

    async def download(self, video_id: str, into: Path) -> Path:
        code, _, err = await _run(
            [
                *self.ytdlp,
                "-q",
                "--no-warnings",
                "--no-playlist",
                "-f",
                "bv*[height<=720][vcodec^=avc1]/bv*[height<=720]",
                "-o",
                str(into / f"{video_id}.%(ext)s"),
                f"https://www.youtube.com/watch?v={video_id}",
            ],
            300,
        )
        found = sorted(into.glob(f"{video_id}.*"))
        if code != 0 or not found:
            raise FetchError(f"download {video_id} failed: {err.strip()[-200:]}")
        return found[0]

    async def analyse(self, src: Path) -> Analysis:
        """One decoding pass over the video, shrunk to a thumbnail first (the
        full 720p frame was the slowest step of a fetch): where its scenes
        change, how bright it is twice a second, and its frame rate."""
        graph = (
            f"[0:v]scale={ANALYSE_WIDTH}:-2,split[a][b];"
            "[a]select='gt(scene,0.3)',showinfo,nullsink;"
            "[b]fps=2,signalstats,metadata=print:key=lavfi.signalstats.YAVG:file=-[o]"
        )
        _, out, err = await _run(
            [
                self.ffmpeg,
                "-hide_banner",
                "-i",
                str(src),
                "-filter_complex",
                graph,
                "-map",
                "[o]",
                "-an",
                "-f",
                "null",
                "-",
            ],
            240,
        )
        return parse_analysis(out, err)

    async def bars(self, src: Path, duration: float) -> str | None:
        """A crop (``w:h:x:y``) that trims letterbox bars baked into the
        picture, so the screen's cover-fill doesn't show them; None if none."""
        _, _, err = await _run(
            [
                self.ffmpeg,
                "-hide_banner",
                "-ss",
                f"{max(0.0, duration * 0.4):.1f}",
                "-i",
                str(src),
                "-t",
                "20",
                "-vf",
                "cropdetect=limit=24:round=2:reset=0",
                "-f",
                "null",
                "-",
            ],
            60,
        )
        found = re.findall(r"crop=(\d+):(\d+):(\d+):(\d+)", err)
        size = re.search(r"Stream .*Video: .*?, (\d{3,4})x(\d{3,4})", err)
        if not found or not size:
            return None
        w, h, x, y = (int(v) for v in found[-1])
        full_w, full_h = int(size.group(1)), int(size.group(2))
        # Only real bars: at least 4% gone, and never more than a third.
        if (w * h) > 0.96 * full_w * full_h or w < full_w * 0.66 or h < full_h * 0.66:
            return None
        return f"{w}:{h}:{x}:{y}"

    async def cut(
        self,
        src: Path,
        start: float,
        dest: Path,
        crop: str | None = None,
        fps: float | None = None,
    ) -> bool:
        code, _, _ = await _run(
            [
                self.ffmpeg,
                "-v",
                "error",
                "-y",
                "-ss",
                f"{start:.2f}",
                "-i",
                str(src),
                "-t",
                str(CLIP_SECONDS),
                "-an",
                "-vf",
                (f"crop={crop}," if crop else "") + f"scale={CLIP_WIDTH}:-2," + _fps_filter(fps),
                "-c:v",
                "libx264",
                "-preset",
                "veryfast",
                "-crf",
                "26",
                "-profile:v",
                "high",
                "-pix_fmt",
                "yuv420p",
                "-movflags",
                "+faststart",
                str(dest),
            ],
            120,
        )
        return code == 0 and dest.is_file() and dest.stat().st_size > 10_000

    async def poster(self, clip: Path, dest: Path) -> None:
        await _run(
            [
                self.ffmpeg,
                "-v",
                "error",
                "-y",
                "-ss",
                "1",
                "-i",
                str(clip),
                "-frames:v",
                "1",
                "-vf",
                "scale=320:-2",
                str(dest),
            ],
            30,
        )

    async def choose(
        self, artist: str, skip_ids: set[str], search: str | None = None
    ) -> list[dict[str, Any]]:
        """Up to ``max_videos`` to cut from: official ones first; if that's
        fewer than ``min_videos`` (an indie artist), their other uploads,
        then a broader search. ``search`` stands in for an ambiguous name."""
        lead = search or main_artist(artist)
        also = (main_artist(artist),) if search else ()
        results = await self.search(lead)
        picks = pick_videos(results, lead, self.max_videos, skip_ids=skip_ids, also=also)
        if len(picks) < self.min_videos:
            have = skip_ids | {str(p["id"]) for p in picks}
            picks += pick_videos(
                results,
                lead,
                self.max_videos - len(picks),
                relaxed=True,
                skip_ids=have,
                also=also,
            )
        if len(picks) < self.min_videos:
            have = skip_ids | {str(p["id"]) for p in picks}
            with contextlib.suppress(FetchError):
                more = await self.search(lead, "music video")
                picks += pick_videos(
                    more,
                    lead,
                    self.max_videos - len(picks),
                    relaxed=True,
                    skip_ids=have,
                    also=also,
                )
        return picks

    async def fetch(
        self,
        artist: str,
        folder: Path,
        on_clip: Callable[[ArtistIndex], Awaitable[None]] | None = None,
        resume: ArtistIndex | None = None,
        search: str | None = None,
    ) -> ArtistIndex:
        """Fill ``folder`` with clips, telling ``on_clip`` after each one so the
        screen can start on the first while the rest are still coming.
        ``resume`` carries on an unfinished fetch. Raises FetchError when
        nothing usable came of it."""
        idx = resume or ArtistIndex(artist=artist, slug=folder.name, search=search)
        idx.complete = False
        if not idx.generation:
            idx.generation = idx.fetched_at or time.time()
        done = {str(src.get("id")) for src in idx.sources}
        picks = await self.choose(artist, done, idx.search or search)
        if not picks and not idx.clips:
            raise FetchError("no videos found", permanent=True)
        folder.mkdir(parents=True, exist_ok=True)
        number = max(
            (int(m.group(1)) for c in idx.clips if (m := re.fullmatch(r"clip-(\d+)\.mp4", c))),
            default=0,
        )
        downloaded = False
        with tempfile.TemporaryDirectory(dir=folder.parent, prefix=".fetch-") as tmp:
            for video in picks[: max(0, self.max_videos - len(done))]:
                try:
                    src = await self.download(str(video["id"]), Path(tmp))
                    seen = await self.analyse(src)
                    duration = seen.duration or float(video["duration"])
                    crop = await self.bars(src, duration)
                except FetchError as exc:
                    logger.info("music videos: %s", exc)
                    continue
                downloaded = True
                # Listed first, so a clip that's shown at once can be matched
                # to the playing song by its video's title.
                idx.sources.append({"id": video["id"], "title": video.get("title")})
                starts = [
                    s
                    for s in cut_points(duration, seen.scenes, self.clips)
                    if not dark_window(seen.brightness, s)  # known before encoding a thing
                ]
                for start in starts:
                    number += 1
                    name = f"clip-{number}.mp4"
                    if await self.cut(src, start, folder / name, crop, seen.fps):
                        await self._keep(idx, folder, name, str(video["id"]), on_clip)
                src.unlink(missing_ok=True)
        if not idx.clips:
            # Videos came down but none gave a clip: really nothing. None came
            # down at all: YouTube or yt-dlp, try again later.
            raise FetchError(
                "no usable clips" if downloaded else "every download failed", permanent=downloaded
            )
        idx.complete = True
        idx.fetched_at = time.time()
        idx.bytes = _dir_bytes(folder)
        return idx

    async def _keep(
        self,
        idx: ArtistIndex,
        folder: Path,
        name: str,
        video_id: str,
        on_clip: Callable[[ArtistIndex], Awaitable[None]] | None,
    ) -> None:
        idx.clips.append(name)
        idx.clip_sources[name] = video_id
        if not (folder / POSTER).exists():
            await self.poster(folder / name, folder / POSTER)
        idx.bytes = _dir_bytes(folder)
        if on_clip is not None:
            await on_clip(idx)

    async def fetch_song(
        self,
        artist: str,
        title: str,
        folder: Path,
        idx: ArtistIndex,
        on_clip: Callable[[ArtistIndex], Awaitable[None]] | None = None,
    ) -> ArtistIndex:
        """Fetch clips for a specific song of an artist already in library."""
        if len(idx.sources) >= self.max_song_videos:
            logger.info(
                "music videos: %r reached song video limit (%d)", artist, self.max_song_videos
            )
            return idx
        lead = idx.search or main_artist(artist)
        done = {str(src.get("id")) for src in idx.sources}
        query = f"{lead} {title}"
        results = await self.search(query, words="official video")
        video = pick_song_video(results, lead, title, done)
        if video is None:
            raise FetchError(f"no video found for song {title!r}", permanent=True)
        folder.mkdir(parents=True, exist_ok=True)
        number = max(
            (int(m.group(1)) for c in idx.clips if (m := re.fullmatch(r"clip-(\d+)\.mp4", c))),
            default=0,
        )
        downloaded = False
        with tempfile.TemporaryDirectory(dir=folder.parent, prefix=".fetch-song-") as tmp:
            src = await self.download(str(video["id"]), Path(tmp))
            seen = await self.analyse(src)
            duration = seen.duration or float(video.get("duration") or 0)
            crop = await self.bars(src, duration)
            starts = [
                s
                for s in cut_points(duration, seen.scenes, self.clips)
                if not dark_window(seen.brightness, s)
            ]
            if not starts:
                raise FetchError(f"no usable clips in video for {title!r}", permanent=True)
            downloaded = True
            idx.sources.append({"id": video["id"], "title": video.get("title")})
            for start in starts:
                number += 1
                name = f"clip-{number}.mp4"
                if await self.cut(src, start, folder / name, crop, seen.fps):
                    await self._keep(idx, folder, name, str(video["id"]), on_clip)
            src.unlink(missing_ok=True)
        if not downloaded:
            raise FetchError(f"downloading video for {title!r} failed", permanent=False)
        idx.bytes = _dir_bytes(folder)
        return idx


def silent_stream(track: dict[str, Any]) -> bool:
    """The Pi's AirPlay receiver says it's silent. A record on the turntable
    (``source: "Vinyl"``, from Antigua's kitchen-mic listener) never goes
    through the receiver, which reports silence all the while — ignore it."""
    if str(track.get("source") or "").lower() == "vinyl":
        return False
    return track.get("audible") is False and time.time() - float(track.get("audibleAt") or 0) < 90


# ── the service ──────────────────────────────────────────────────────────────


class MusicVideoService:
    """Follows the nowPlaying store: finds or fetches the playing artist's
    clips, publishes the ``musicVideos`` store, and keeps the tiers in size."""

    def __init__(
        self,
        settings: Settings,
        stores: StoreRegistry,
        household: Callable[[], HouseholdPrefs],
        fetcher: VideoFetcher | None = None,
        debounce_s: float = FETCH_DEBOUNCE_S,
        song_debounce_s: float = SONG_DEBOUNCE_S,
        up_next: UpNext | None = None,
        songs: SongCheck | None = None,
    ) -> None:
        cfg = settings.music_videos
        self._settings = settings
        self._stores = stores
        self._household = household
        self.library = Library(cfg.hot_dir, cfg.cold_dir, settings.state_dir)
        self.fetcher = fetcher or VideoFetcher(
            ytdlp=ytdlp_argv(cfg.proxy, cfg.cookies_file),
            max_videos=cfg.max_videos,
            min_videos=cfg.min_videos,
            clips_per_video=cfg.clips_per_video,
        )
        self._debounce_s = debounce_s
        self._song_debounce_s = song_debounce_s
        token = read_ma_token(cfg)
        self.up_next = (
            up_next
            if up_next is not None
            else UpNext(cfg.music_assistant_url, cfg.music_assistant_player, token)
            if cfg.music_assistant_url and token
            else None
        )
        self.songs = songs or SongCheck()
        self._upcoming: str | None = None
        """The slug Music Assistant says plays next: kept hot, never archived."""
        self._artist: str | None = None
        """Whose clips are showing: the playing artist, or its joint_lead."""
        self._heard: str | None = None
        """The artist as the track names it."""
        self._title = ""
        """The playing track's title: its own video's clips come first."""
        self._shown: tuple[str, ArtistIndex] | None = None
        """The folder behind what's published, to republish on a new track."""
        self.last_error: dict[str, Any] | None = None
        """The latest failed fetch (artist, error, at, permanent), for the
        menu; cleared by the next fetch that works."""
        # Artists waiting to be fetched, (name, search, song); the playing one
        # goes to the front, ones asked for ahead of time to the back.
        self._pending: collections.deque[tuple[str, str | None, str | None]] = collections.deque()
        self._has_work = asyncio.Event()
        self._fetching: tuple[str, str | None, str | None] | None = None
        self._last: Any = None
        self._tasks: set[asyncio.Task[Any]] = set()
        self._tier_lock = asyncio.Lock()
        self._kick = asyncio.Event()

    @property
    def enabled(self) -> bool:
        return self.library.hot is not None and self._household().music_videos.enabled

    def start_listening(self) -> None:
        self._stores.on_change(self._on_store)

    def _spawn(self, coro: Any) -> None:
        task = asyncio.get_running_loop().create_task(coro)
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    def _on_store(self, key: str) -> None:
        if key != "nowPlaying":
            return
        with contextlib.suppress(RuntimeError):  # no running loop (tests, shutdown)
            self._spawn(self.follow())

    def _now_playing(self) -> dict[str, Any]:
        store = self._stores.get("nowPlaying")
        snap = store.snapshot() if store is not None else None
        return snap.value if snap is not None and isinstance(snap.value, dict) else {}

    def _publish(self, value: dict[str, Any] | None) -> None:
        if value == self._last:
            return
        self._last = value
        self._stores.get_or_create(STORE, stale_after_s=86400).publish(value)
        self._stores.notify(STORE)

    def _ready(self, slug: str, idx: ArtistIndex) -> dict[str, Any]:
        self._shown = (slug, idx)
        clips = [c for c in idx.clips if c not in idx.hidden_clips]
        if idx.hidden or not clips:
            return {"artist": idx.artist, "slug": slug, "state": "none", "clips": []}
        # ?v=: a re-encode or refetch reuses the clip names, and the kiosk
        # caches clips for a week (it kept playing 720p after 32c99d1). Set
        # when the fetch starts, so it doesn't change as the last clip lands.
        rev = f"{CLIP_REV}.{int(idx.generation or idx.fetched_at)}"
        urls = [f"/api/music-videos/{slug}/{c}?v={rev}" for c in clips]
        titles = {str(s.get("id")): str(s.get("title") or "") for s in idx.sources}
        videos = [idx.clip_sources.get(c, "") for c in clips]
        song_clips = [
            u
            for u, v in zip(urls, videos, strict=True)
            if v and self._title and same_song(titles.get(v, ""), self._title)
        ]
        return {
            "artist": idx.artist,
            "slug": slug,
            # "fetching" with clips: show these, more are on the way.
            "state": "ready" if idx.complete else "fetching",
            "clips": urls,
            # Which video each clip came from ("" if unknown), so the screen
            # doesn't show two from the same video back to back.
            "videos": videos,
            # Clips from the playing track's own video: shown more often.
            "song": song_clips,
            "focus": bool(song_clips),
        }

    async def follow(self) -> None:
        """React to what's playing now."""
        track = self._now_playing()
        playing = bool(track.get("playing")) and not track.get("loading")
        if silent_stream(track):
            playing = False  # "playing", but the speaker is silent: a stalled stream
        artist = str(track.get("artist") or "").strip()
        if not self.enabled or not playing or not artist or sounds_spoken(track):
            self._artist = self._heard = None
            self._shown = None
            self._publish(None)
            return
        title = str(track.get("title") or "").strip()
        if artist == self._heard and self._last is not None:
            if title != self._title:
                # The same artist, another song: just point at its video.
                self._title = title
                if self._shown is not None and self._shown[0] == self._last.get("slug"):
                    self._publish(self._ready(*self._shown))
                if self.enabled and title:
                    self._spawn(self._check_song_fetch_later(artist, title))
            return
        self._artist = self._heard = artist
        self._title = title
        self._shown = None
        await self._show(artist, count_play=True)
        if self.enabled and title:
            self._spawn(self._check_song_fetch_later(artist, title))

    async def _try_lead(self, artist: str, *, count_play: bool) -> bool:
        """Nothing for this joint credit: show its first-named act instead."""
        lead = joint_lead(artist)
        if lead is None or artist != self._artist:
            return False
        self._artist = lead
        await self._show(lead, count_play=count_play)
        return True

    async def _show(self, artist: str, *, count_play: bool) -> None:
        slug = slugify(artist)
        found = await self.library.find(slug)
        # Looking in the archive can take seconds: a skip to another artist
        # meanwhile has published its own clips, which this mustn't cover.
        if artist != self._artist:
            return
        if found is not None:
            tier, folder, idx = found
            if count_play:
                record_play(idx)
                with contextlib.suppress(OSError, TimeoutError):
                    await asyncio.wait_for(asyncio.to_thread(self.library.write, folder, idx), 10)
                if tier == "cold":
                    self._spawn(self.promote(slug))
                if artist != self._artist:
                    return
            self._publish(self._ready(slug, idx))
            if not idx.complete and tier == "hot" and not self.library.nothing_for(slug):
                self._spawn(self._fetch_later(artist))  # an unfinished fetch: carry on
            return
        await self._show_new(artist, slug, count_play=count_play)

    async def _show_new(self, artist: str, slug: str, *, count_play: bool) -> None:
        """No clips yet: fetch them, unless there's nothing to find or it's
        not a song."""
        if self.library.nothing_for(slug):
            if not await self._try_lead(artist, count_play=count_play):
                self._publish({"artist": artist, "slug": slug, "state": "none", "clips": []})
            return
        if not await self.songs.is_song(self._heard or artist, self._title):
            if artist == self._artist:
                self._publish(None)  # not a song: the screen shows its cover
            return
        if artist != self._artist:
            return
        self._publish({"artist": artist, "slug": slug, "state": "fetching", "clips": []})
        self._spawn(self._fetch_later(artist))

    async def _fetch_later(self, artist: str) -> None:
        await asyncio.sleep(self._debounce_s)
        if artist != self._artist:
            return  # skipped past it
        self.enqueue(artist, front=True)

    async def _check_song_fetch_later(self, artist: str, title: str) -> None:
        await asyncio.sleep(self._song_debounce_s)
        if self._artist != artist or self._title != title:
            return  # Track changed or skipped before debounce elapsed
        track = self._now_playing()
        playing = bool(track.get("playing")) and not track.get("loading")
        if not playing or silent_stream(track):
            return
        slug = slugify(artist)
        song_key = f"{slug}::{slugify(title)}"
        if self.library.nothing_for(song_key):
            return
        found = await self.library.find(slug)
        if found is None:
            return
        tier, _folder, idx = found
        if tier != "hot":
            return
        if any(same_song(str(s.get("title") or ""), title) for s in idx.sources):
            return
        self.enqueue(artist, song=title)

    def enqueue(
        self,
        artist: str,
        search: str | None = None,
        *,
        front: bool = False,
        song: str | None = None,
    ) -> bool:
        """Line an artist or song up for fetching; False if it's already lined up or
        being fetched (a playing artist moves to the front)."""
        slug = slugify(artist)
        if song is None:
            if self._fetching and slugify(self._fetching[0]) == slug and self._fetching[2] is None:
                return False
            waiting = next(
                (p for p in self._pending if slugify(p[0]) == slug and p[2] is None), None
            )
            if waiting is not None:
                if front:
                    self._pending.remove(waiting)
                    self._pending.appendleft(waiting)
                return False
            if front:
                self._pending.appendleft((artist, search, None))
            else:
                self._pending.append((artist, search, None))
            self._has_work.set()
            return True

        song_slug = slugify(song)
        if (
            self._fetching
            and slugify(self._fetching[0]) == slug
            and self._fetching[2]
            and slugify(self._fetching[2]) == song_slug
        ):
            return False
        if any(
            slugify(p[0]) == slug and p[2] and slugify(p[2]) == song_slug for p in self._pending
        ):
            return False
        item = (artist, search, song)
        if self._pending and self._pending[0][2] is None and front:
            self._pending.insert(1, item)
        elif not self._pending:
            self._pending.append(item)
        else:
            self._pending.append(item)
        self._has_work.set()
        return True

    async def prefetch(self, lines: list[str]) -> dict[str, list[str]]:
        """Fetch ahead of time ("Name", "Name (search words)", or "Artist - Song")."""
        out: dict[str, list[str]] = {"queued": [], "cached": [], "waiting": []}
        for line in lines:
            artist, search, song = parse_request(line)
            if not artist:
                continue
            slug = slugify(artist)
            if song:
                song_key = f"{slug}::{slugify(song)}"
                found = await self.library.find(slug)
                if found is not None and any(
                    same_song(str(s.get("title") or ""), song) for s in found[2].sources
                ):
                    out["cached"].append(f"{artist} - {song}")
                    continue
                self.library.remember_nothing(song_key, forget=True)
                if self.enqueue(artist, search, song=song):
                    out["queued"].append(f"{artist} - {song}")
                else:
                    out["waiting"].append(f"{artist} - {song}")
                continue
            found = await self.library.find(slug)
            if found is not None and found[2].complete:
                out["cached"].append(artist)
                continue
            self.library.remember_nothing(slug, forget=True)
            if self.enqueue(artist, search):
                out["queued"].append(artist)
            else:
                out["waiting"].append(artist)
        return out

    async def run(self) -> None:
        """The fetch worker, the tier keeper and the up-next watcher."""
        self._spawn(self._tier_loop())
        if self.up_next is not None:
            self._spawn(self._upcoming_loop())
        while True:
            while not self._pending:
                self._has_work.clear()
                await self._has_work.wait()
            artist, search, song = self._pending.popleft()
            self._fetching = (artist, search, song)
            try:
                if song is not None:
                    await self.fetch_song_now(artist, song)
                else:
                    await self.fetch_now(artist, search)
            except Exception:
                logger.exception("music videos: fetching %r %s failed", artist, song or "")
            finally:
                self._fetching = None

    async def fetch_song_now(self, artist: str, song: str) -> ArtistIndex | None:
        hot = self.library.hot
        if hot is None:
            return None
        slug = slugify(artist)
        folder = hot / slug
        idx = self.library._read(folder)
        if idx is None:
            return None
        if any(same_song(str(s.get("title") or ""), song) for s in idx.sources):
            return idx

        async def on_clip(updated: ArtistIndex) -> None:
            await asyncio.to_thread(self.library.write, folder, updated)
            if artist == self._artist:
                self._publish(self._ready(slug, updated))

        try:
            idx = await self.fetcher.fetch_song(artist, song, folder, idx, on_clip)
        except FetchError as exc:
            song_key = f"{slug}::{slugify(song)}"
            logger.info("music videos: no video for song %r by %r: %s", song, artist, exc)
            self.library.remember_nothing(song_key)
            return None
        self.library.write(folder, idx)
        self.library.remember_nothing(f"{slug}::{slugify(song)}", forget=True)
        if artist == self._artist:
            self._publish(self._ready(slug, idx))
        self._kick.set()
        return idx

    async def fetch_now(self, artist: str, search: str | None = None) -> ArtistIndex | None:
        hot = self.library.hot
        if hot is None:
            return None
        slug = slugify(artist)
        folder = hot / slug
        resume = self.library._read(folder)
        if resume is not None and resume.complete:
            return resume  # done meanwhile

        async def on_clip(idx: ArtistIndex) -> None:
            if not idx.heat_at and artist == self._artist:
                record_play(idx)  # it's playing; a fetch ahead isn't a play
            await asyncio.to_thread(self.library.write, folder, idx)
            if artist == self._artist:
                self._publish(self._ready(slug, idx))

        try:
            idx = await self.fetcher.fetch(artist, folder, on_clip, resume, search)
        except FetchError as exc:
            await self._fetch_failed(artist, folder, exc)
            return None
        if not idx.heat_at and artist == self._artist:
            record_play(idx)
        self.library.write(folder, idx)
        self.library.remember_nothing(slug, forget=True)
        self.last_error = None
        logger.info(
            "music videos: %d clips for %r (%d KB)", len(idx.clips), artist, idx.bytes >> 10
        )
        if artist == self._artist:
            self._publish(self._ready(slug, idx))
            if self._title:
                self._spawn(self._check_song_fetch_later(artist, self._title))
        self._kick.set()
        return idx

    async def _fetch_failed(self, artist: str, folder: Path, exc: FetchError) -> None:
        slug = folder.name
        self.last_error = {
            "artist": artist,
            "error": str(exc),
            "at": time.time(),
            "permanent": exc.permanent,
        }
        if exc.permanent:
            logger.info("music videos: nothing for %r: %s", artist, exc)
            self.library.remember_nothing(slug)
        else:
            # Not this artist's fault: no 30-day ban, and the clips that did
            # arrive stay and keep playing until the next try.
            logger.warning("music videos: fetching %r failed, retrying later: %s", artist, exc)
            self.library.remember_nothing(slug, for_s=RETRY_AFTER_S)
            partial = self.library._read(folder)
            if partial is not None and partial.clips:
                return
        shutil.rmtree(folder, ignore_errors=True)
        self.library.changed()
        if exc.permanent and await self._try_lead(artist, count_play=True):
            return
        if artist == self._artist:
            self._publish({"artist": artist, "slug": slug, "state": "none", "clips": []})

    async def refetch(self, slug: str) -> bool:
        found = await self.library.find(slug)
        artist = found[2].artist if found else None
        if artist is None:
            return False
        search = found[2].search if found else None
        await self.delete(slug)
        self.enqueue(artist, search)
        return True

    async def delete(self, slug: str) -> bool:
        found = await self.library.find(slug)
        if found is None:
            return False
        await asyncio.to_thread(shutil.rmtree, found[1], True)
        self.library.changed()
        if self._last and self._last.get("slug") == slug:
            self._last = self._shown = None
            if self._artist:
                await self._show(self._artist, count_play=False)
        return True

    async def edit(
        self,
        slug: str,
        hidden: bool | None,
        hidden_clips: list[str] | None,
        pinned: bool | None = None,
    ) -> ArtistView | None:
        found = await self.library.find(slug)
        if found is None:
            return None
        tier, folder, idx = found
        if pinned is not None:
            idx.pinned = pinned
        if hidden is not None:
            idx.hidden = hidden
        if hidden_clips is not None:
            idx.hidden_clips = [c for c in hidden_clips if c in idx.clips]
        await asyncio.to_thread(self.library.write, folder, idx)
        if pinned and tier == "cold":
            # Pinned: back to hot now. Only after the write: a copy started
            # first raced it into the same folder and could fail, leaving
            # the pinned artist in the archive.
            self._spawn(self.promote(slug))
        if self._artist and slugify(self._artist) == slug:
            self._publish(self._ready(slug, idx))
        return ArtistView(**idx.model_dump(), tier=tier, score=heat_now(idx))

    async def archive(self, slug: str) -> str:
        """Move an artist to the archive now (and unpin it): "moved", "missing",
        "cold" (already there), "busy" (playing or fetching) or "unavailable"."""
        hot, cold = self.library.hot, self.library.cold
        found = await self.library.find(slug)
        if found is None:
            return "missing"
        tier, folder, idx = found
        if tier == "cold":
            return "cold"
        if hot is None or cold is None or not await self.library.cold_ok():
            return "unavailable"
        if slug in self._busy():
            return "busy"
        if idx.pinned:
            idx.pinned = False
            await asyncio.to_thread(self.library.write, folder, idx)
        async with self._tier_lock:
            try:
                await asyncio.to_thread(shutil.move, str(folder), str(cold / slug))
            except OSError as exc:
                logger.warning("music videos: archiving %s failed: %s", slug, exc)
                return "unavailable"
            finally:
                self.library.changed()
        return "moved"

    async def restore(self, slug: str) -> bool:
        """Bring an archived artist back to the hot cache now."""
        found = await self.library.find(slug)
        if found is None or found[0] != "cold":
            return False
        self._spawn(self.promote(slug))
        return True

    def _busy(self) -> set[str]:
        """Slugs the tiers mustn't move: playing, being fetched, playing next."""
        busy = {slugify(self._artist)} if self._artist else set()
        if self._fetching:
            busy.add(slugify(self._fetching[0]))
        if self._upcoming:
            busy.add(self._upcoming)
        return busy

    async def _upcoming_loop(self) -> None:
        while True:
            with contextlib.suppress(Exception):
                await self.check_upcoming()
            await asyncio.sleep(UPCOMING_EVERY_S)

    async def check_upcoming(self) -> str | None:
        """Ask who plays next and get them ready: an archived artist is copied
        back to hot, an unknown one is fetched right after the playing one.
        Returns what it did ("promote", "fetch", "ready") or None."""
        if self.up_next is None or not self.enabled or not self._artist:
            self._upcoming = None
            return None
        artist = await self.up_next.artist()
        if not artist:
            self._upcoming = None
            return None
        candidates = [artist]
        if (lead := joint_lead(artist)) is not None:
            candidates.append(lead)
        playing = {slugify(self._artist), slugify(self._heard or "")}
        for name in candidates:
            slug = slugify(name)
            if slug in playing:
                self._upcoming = None
                return None
            found = await self.library.find(slug)
            if found is None:
                continue
            self._upcoming = slug
            if found[0] == "cold":
                logger.info("music videos: %s plays next, bringing them back", name)
                await self.promote(slug)
                return "promote"
            return "ready"
        slug = slugify(artist)
        self._upcoming = slug
        if self.library.nothing_for(slug) or (lead and self.library.nothing_for(slugify(lead))):
            return None
        if self.enqueue(artist):
            # right behind the playing artist's own fetch, ahead of fetch-ahead lists
            item = self._pending.pop()
            at = 1 if self._pending and slugify(self._pending[0][0]) in playing else 0
            self._pending.insert(at, item)
            logger.info("music videos: %s plays next, fetching them now", artist)
        return "fetch"

    async def clip_path(self, slug: str, name: str) -> Path | None:
        if not re.fullmatch(r"[a-z0-9-]{1,60}", slug) or not re.fullmatch(
            r"(clip-\d{1,4}\.mp4|poster\.jpg)", name
        ):
            return None
        for root in (self.library.hot, self.library.cold):
            if root is None or (root is self.library.cold and not await self.library.cold_ok()):
                continue
            path = root / slug / name
            with contextlib.suppress(OSError, TimeoutError):
                if await asyncio.wait_for(asyncio.to_thread(path.is_file), 5):
                    return path
        return None

    # Tiers

    async def promote(self, slug: str) -> None:
        """Bring an archived artist back to the hot cache (it's playing)."""
        hot, cold = self.library.hot, self.library.cold
        if hot is None or cold is None or (hot / slug).exists():
            return
        async with self._tier_lock:
            try:
                await asyncio.to_thread(shutil.copytree, cold / slug, hot / slug)
                await asyncio.to_thread(shutil.rmtree, cold / slug, True)
            except OSError as exc:
                logger.warning("music videos: couldn't bring %s back: %s", slug, exc)
                shutil.rmtree(hot / slug, ignore_errors=True)
            finally:
                self.library.changed()

    async def _tier_loop(self) -> None:
        while True:
            try:
                await self.keep_in_size()
            except Exception:
                logger.exception("music videos: tiering failed")
            self._kick.clear()
            with contextlib.suppress(TimeoutError):
                await asyncio.wait_for(self._kick.wait(), TIER_EVERY_S)

    async def keep_in_size(self) -> dict[str, int]:
        """Move the coldest artists (least heat: plays that fade by half every
        two weeks) from hot to cold while hot is over its limit (or its disk is
        nearly full), and delete the coldest from cold while cold is over its
        limit. With no cold
        archive, hot's overflow is deleted instead."""
        hot = self.library.hot
        if hot is None or not hot.is_dir():
            return {"moved": 0, "deleted": 0}
        prefs = self._household().music_videos
        async with self._tier_lock:
            cold_ok = await self.library.cold_ok()
            moved, deleted = await self._trim_hot(hot, prefs.hot_limit_gb, cold_ok)
            if cold_ok and prefs.cold_limit_gb:
                deleted += await self._trim_cold(prefs.cold_limit_gb)
        if moved or deleted:
            self.library.changed()
            logger.info("music videos: archived %d, deleted %d", moved, deleted)
        return {"moved": moved, "deleted": deleted}

    async def _trim_hot(self, hot: Path, limit_gb: int, cold_ok: bool) -> tuple[int, int]:
        busy = self._busy()
        everyone = self.library._scan(hot, "hot")
        # Pinned, playing and next artists stay, but their space still counts.
        total = sum(r.bytes for r in everyone)
        rows = [r for r in everyone if r.slug not in busy and not r.pinned]
        now = time.time()
        rows.sort(key=lambda r: tier_rank(r, now))
        limit = limit_gb * 1024**3 if limit_gb else None

        def low_disk() -> bool:
            return shutil.disk_usage(hot).free < FREE_FLOOR_BYTES

        if not ((limit is not None and total > limit) or low_disk()):
            return 0, 0
        moved = deleted = 0
        cold = self.library.cold
        for row in rows:
            if not ((limit is not None and total > limit * 0.9) or low_disk()):
                break
            src = hot / row.slug
            if cold_ok and cold is not None:
                try:
                    await asyncio.to_thread(shutil.move, str(src), str(cold / row.slug))
                except OSError as exc:
                    logger.warning("music videos: archiving %s failed: %s", row.slug, exc)
                    continue
                moved += 1
            else:
                await asyncio.to_thread(shutil.rmtree, src, True)
                deleted += 1
            total -= row.bytes
        return moved, deleted

    async def _trim_cold(self, limit_gb: int) -> int:
        cold = self.library.cold
        if cold is None:
            return 0
        rows = [
            r for r in await asyncio.to_thread(self.library._scan, cold, "cold") if not r.pinned
        ]
        now = time.time()
        rows.sort(key=lambda r: tier_rank(r, now))
        total = sum(r.bytes for r in rows)
        deleted = 0
        for row in rows:
            if total <= limit_gb * 1024**3:
                break
            await asyncio.to_thread(shutil.rmtree, cold / row.slug, True)
            total -= row.bytes
            deleted += 1
        return deleted

    async def usage(self) -> dict[str, Any]:
        rows = await self.library.all()
        hot = [r for r in rows if r.tier == "hot"]
        cold = [r for r in rows if r.tier == "cold"]
        fetching = (
            f"{self._fetching[0]} - {self._fetching[2]}"
            if self._fetching and self._fetching[2]
            else (self._fetching[0] if self._fetching else None)
        )
        return {
            "hot_bytes": sum(r.bytes for r in hot),
            "hot_artists": len(hot),
            "cold_bytes": sum(r.bytes for r in cold),
            "cold_artists": len(cold),
            "cold_available": await self.library.cold_ok(),
            "pinned_bytes": sum(r.bytes for r in hot if r.pinned),
            "up_next": self._upcoming,
            "fetching": fetching,
            "queue": [f"{a} - {song}" if song else a for a, _, song in self._pending],
            "last_error": self.last_error,
            "artists": [r.model_dump() for r in rows],
        }

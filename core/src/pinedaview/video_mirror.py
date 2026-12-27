# SPDX-License-Identifier: Apache-2.0
"""Kiosk-side mirror of the music video clips: runs on the screen's Pi.

The server still finds, downloads and cuts every clip (``music_videos.py``),
which is far too heavy for the Pi. This loop just copies the finished clips
of the most recently played artists onto the Pi's own disk, and the Pi's
nginx (packaging/kiosk/pineda-failover.nginx.conf) serves a clip from there when it
has it, and from the server otherwise. So clips play without the Wi-Fi,
and keep playing when the kiosk has failed over to a standby with no clips.

It reads the public ``GET /api/music-videos`` listing through the kiosk's own
nginx (so it follows failover too), keeps artists newest-played first up to
``--max-gb``, and deletes local artists that fall out of that set. Stdlib
only: the Pi's venv is older than the server's.

    python -m pinedaview.video_mirror --dir /var/lib/pineda-videos
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import re
import shutil
import subprocess
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

logger = logging.getLogger("pinedaview.video_mirror")

_SLUG = re.compile(r"[a-z0-9-]{1,60}")
_CLIP = re.compile(r"clip-\d{1,4}\.mp4")
STAMP = ".mirror.json"
CHUNK = 256 * 1024


def _pulse_server() -> str:
    return os.environ.get("PULSE_SERVER") or f"unix:/run/user/{os.getuid()}/pulse/native"


def _shairport_playing(sink_inputs: str) -> bool:
    # The same test as airplay_bridge.shairport_uncorked, kept here so the
    # mirror stays stdlib-only.
    for block in re.split(r"(?m)^Sink Input #", sink_inputs)[1:]:
        if 'application.name = "Shairport Sync"' in block:
            return re.search(r"(?m)^\s*Corked:\s*no\b", block) is not None
    return False


def plan(artists: list[dict[str, Any]], max_bytes: int) -> list[dict[str, Any]]:
    """The artists to keep locally: visible ones with clips, most recently
    played first (then most played), while their total fits ``max_bytes``."""
    rows = [
        a
        for a in artists
        if not a.get("hidden") and a.get("clips") and _SLUG.fullmatch(str(a.get("slug", "")))
    ]
    rows.sort(key=lambda a: (a.get("last_played") or 0, a.get("plays") or 0), reverse=True)
    kept: list[dict[str, Any]] = []
    total = 0
    for a in rows:
        size = int(a.get("bytes") or 0)
        if kept and total + size > max_bytes:
            continue  # a smaller, older artist may still fit
        kept.append(a)
        total += size
    return kept


def wanted_clips(artist: dict[str, Any]) -> list[str]:
    hidden = set(artist.get("hidden_clips") or [])
    names = [c for c in artist.get("clips") or [] if c not in hidden and _CLIP.fullmatch(c)]
    return [*names, "poster.jpg"]


class Mirror:
    def __init__(
        self, root: Path, upstream: str, max_bytes: int, keep_free: int, rate: int
    ) -> None:
        self.root = root
        self.upstream = upstream.rstrip("/")
        self.max_bytes = max_bytes
        self.keep_free = keep_free
        self.rate = rate  # bytes/s, so a first sync doesn't crowd the AirPlay audio
        self._missing: dict[tuple[str, str], float] = {}

    def _get(self, path: str, timeout: float = 20) -> Any:
        return urllib.request.urlopen(self.upstream + path, timeout=timeout)

    def listing(self) -> list[dict[str, Any]] | None:
        try:
            with self._get("/api/music-videos") as r:
                data = json.load(r)
        except (OSError, ValueError) as exc:
            logger.warning("video mirror: listing failed: %s", exc)
            return None
        # A server without clips (the standby) says so: never prune from that.
        if not data.get("configured") or not data.get("artists"):
            return None
        return list(data["artists"])

    def _stamp(self, folder: Path) -> dict[str, Any]:
        try:
            stamp = json.loads((folder / STAMP).read_text())
        except (OSError, ValueError):
            return {}
        return stamp if isinstance(stamp, dict) else {}

    @staticmethod
    def stale(stamp: dict[str, Any], artist: dict[str, Any]) -> bool:
        """Whether the local copy no longer matches the server's clips."""
        fetched = float(artist.get("fetched_at") or 0)
        # A refetch deletes the artist and starts again at clip-1 with
        # fetched_at 0 until it finishes: those names are new clips.
        if fetched == 0 and float(stamp.get("fetched_at") or 0) > 0:
            return True
        # The same clips at a new total size: re-encoded in place.
        return (
            stamp.get("clips") == sorted(artist.get("clips") or [])
            and bool(stamp.get("bytes"))
            and stamp.get("bytes") != artist.get("bytes")
        )

    def _download(self, slug: str, name: str, dest: Path) -> bool:
        part = dest.with_name(dest.name + ".part")
        try:
            with self._get(f"/api/music-videos/{slug}/{name}", 60) as r, part.open("wb") as out:
                start, done = time.monotonic(), 0
                while chunk := r.read(CHUNK):
                    out.write(chunk)
                    done += len(chunk)
                    ahead = done / self.rate - (time.monotonic() - start)
                    if ahead > 0:
                        time.sleep(ahead)
            part.replace(dest)  # nginx only ever sees whole files
            return True
        except urllib.error.HTTPError as exc:
            if exc.code == 404:
                self._missing[(slug, name)] = time.time() + 3600  # e.g. no poster
            else:
                logger.warning("video mirror: %s/%s: %s", slug, name, exc)
        except OSError as exc:
            logger.warning("video mirror: %s/%s: %s", slug, name, exc)
        part.unlink(missing_ok=True)
        return False

    def _room(self) -> bool:
        return shutil.disk_usage(self.root).free > self.keep_free

    def busy(self) -> bool:
        """Music is playing here. Copying then makes things worse: SD card
        writes stall the clip reads nginx is serving (1 s freezes, seen
        2026-11-15), and the server serves a first play smoothly anyway."""
        try:
            out = subprocess.run(
                ["pactl", "list", "sink-inputs"],
                capture_output=True,
                text=True,
                timeout=5,
                env={**os.environ, "PULSE_SERVER": _pulse_server()},
                check=False,
            )
        except (OSError, subprocess.TimeoutExpired):
            return False
        return out.returncode == 0 and _shairport_playing(out.stdout)

    def _prepare(self, a: dict[str, Any]) -> Path:
        """The artist's local folder, emptied first if the server's clips
        changed; its stamp is written only on a change, since SD card writes
        stall the clip reads nginx is serving."""
        folder: Path = self.root / str(a["slug"])
        old = self._stamp(folder) if folder.exists() else {}
        if old and self.stale(old, a):
            shutil.rmtree(folder, ignore_errors=True)
            logger.info("video mirror: %s changed, copying again", a["slug"])
            old = {}
        folder.mkdir(exist_ok=True)
        stamp = {
            "fetched_at": float(a.get("fetched_at") or 0),
            "clips": sorted(a.get("clips") or []),
            "bytes": a.get("bytes"),
        }
        if stamp != old:
            (folder / STAMP).write_text(json.dumps(stamp))
        return folder

    def sync_once(self) -> int:
        """One pass; returns how many files it copied. Waits for a quiet
        moment: nothing is written while music plays."""
        if self.busy():
            return 0
        artists = self.listing()
        if artists is None:
            return 0
        keep = plan(artists, self.max_bytes)
        keep_slugs = {a["slug"] for a in keep}
        for folder in self.root.iterdir():
            if folder.is_dir() and folder.name not in keep_slugs:
                shutil.rmtree(folder, ignore_errors=True)
                logger.info("video mirror: dropped %s", folder.name)
        copied = 0
        for a in keep:
            folder = self._prepare(a)
            for name in wanted_clips(a):
                if (folder / name).exists() or self._missing.get(
                    (a["slug"], name), 0
                ) > time.time():
                    continue
                if not self._room():
                    logger.warning("video mirror: disk nearly full, stopping")
                    return copied
                if self.busy():  # music started mid-pass
                    return copied
                copied += self._download(a["slug"], name, folder / name)
        return copied

    def run(self, every_s: float) -> None:
        self.root.mkdir(parents=True, exist_ok=True)
        for leftover in self.root.glob("*/*.part"):
            leftover.unlink(missing_ok=True)
        logger.info("video mirror: %s → %s", self.upstream, self.root)
        while True:
            try:
                copied = self.sync_once()
                if copied:
                    logger.info("video mirror: copied %d files", copied)
            except Exception:
                logger.exception("video mirror pass failed")
            time.sleep(every_s)


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="pineda-video-mirror", description=__doc__.split("\n")[0])
    p.add_argument("--dir", type=Path, default=Path("/var/lib/pineda-videos"))
    p.add_argument("--upstream", default="http://127.0.0.1:8090")
    p.add_argument("--max-gb", type=float, default=20)
    p.add_argument("--keep-free-gb", type=float, default=10)
    p.add_argument("--rate-mbps", type=float, default=16, help="download cap, megabits/s")
    p.add_argument("--every", type=float, default=15, help="seconds between passes")
    args = p.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s %(message)s")
    Mirror(
        args.dir,
        args.upstream,
        int(args.max_gb * 1e9),
        int(args.keep_free_gb * 1e9),
        int(args.rate_mbps * 1e6 / 8),
    ).run(args.every)
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())

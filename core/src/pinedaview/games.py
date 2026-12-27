# SPDX-License-Identifier: Apache-2.0
"""Games on the kiosk: NES ROMs the household owns, played full screen with a
Bluetooth controller paired to the kiosk ("Antigua, let's play Tetris").

The screen runs the game itself in the browser (FCEUmm, the libretro NES
core, as WebAssembly through Nostalgist.js). This server only keeps what the
browser can't: the ROMs, the core files, and one save state per game. A
kiosk's browser storage goes whenever its cache is cleared after a deploy,
so the state lives here. Off until ``[games] rom_dir`` is set.

Neither ROMs nor the core are in this repository: the ROMs are the
household's own, and the core (GPL-2.0) is fetched at install time
(packaging/server/fetch-game-core.sh)."""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import UTC, datetime
from difflib import SequenceMatcher
from pathlib import Path

from pydantic import BaseModel

from pinedaview.config import GamesConfig

ROM_SUFFIXES = (".nes",)
CORE_FILES = ("fceumm_libretro.js", "fceumm_libretro.wasm", "nostalgist.js")
MAX_STATE_BYTES = 1 << 20
"""A NES save state is a few KB (FCEUmm's are compressed); this is a guard."""

_SLUG_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")


class GameInfo(BaseModel):
    slug: str
    """"tetris-zero": the id the screen and the API use."""
    name: str
    """"Tetris Zero": what it's called aloud and on screen."""
    saved_at: datetime | None
    """When its save state was last written; None for none."""


def _name(path: Path) -> str:
    """ "Tetris Zero (Tetris Zero Mod).nes" → "Tetris Zero": the No-Intro
    style tags in brackets aren't part of what anyone calls it."""
    stem = re.sub(r"\s*[\(\[][^\)\]]*[\)\]]", "", path.stem)
    return " ".join(stem.replace("_", " ").split()) or path.stem


def slugify(name: str) -> str:
    return "-".join(re.findall(r"[a-z0-9]+", name.lower()))


def _words(text: str) -> list[str]:
    return re.findall(r"[a-z0-9]+", text.lower())


@dataclass(frozen=True)
class _Rom:
    slug: str
    name: str
    path: Path


class GameLibrary:
    def __init__(self, config: GamesConfig, state_dir: Path) -> None:
        self.config = config
        self.saves = state_dir / "games"

    @property
    def enabled(self) -> bool:
        return self.config.rom_dir is not None

    def _roms(self) -> list[_Rom]:
        rom_dir = self.config.rom_dir
        if rom_dir is None or not rom_dir.is_dir():
            return []
        roms: dict[str, _Rom] = {}
        for path in sorted(rom_dir.iterdir()):
            if path.suffix.lower() not in ROM_SUFFIXES or not path.is_file():
                continue
            name = self.config.names.get(path.name) or _name(path)
            slug = slugify(name)
            if slug and slug not in roms:
                roms[slug] = _Rom(slug, name, path)
        return list(roms.values())

    def _state_path(self, slug: str) -> Path:
        if not _SLUG_RE.fullmatch(slug):
            raise KeyError(slug)
        return self.saves / f"{slug}.state"

    def all(self) -> list[GameInfo]:
        return [
            GameInfo(slug=r.slug, name=r.name, saved_at=self.saved_at(r.slug)) for r in self._roms()
        ]

    def get(self, slug: str) -> GameInfo | None:
        return next((g for g in self.all() if g.slug == slug), None)

    def find(self, said: str) -> GameInfo | None:
        """The game `said` names ("tetris", "Tetris Zero", "the tetris game"),
        or None. Every word said must be in the name — loosely, for STT's
        spelling; with only one game, "the game" alone names it."""
        games = self.all()
        words = [w for w in _words(said) if w not in ("the", "game", "of", "a", "some")]
        if not words:
            return games[0] if len(games) == 1 else None
        best: tuple[float, GameInfo] | None = None
        for g in games:
            name = _words(g.name)
            scores = [max(SequenceMatcher(None, w, n).ratio() for n in name) for w in words]
            score = min(scores)
            if score >= 0.75 and (best is None or score > best[0]):
                best = (score, g)
        return best[1] if best else None

    def rom(self, slug: str) -> Path | None:
        return next((r.path for r in self._roms() if r.slug == slug), None)

    def core_file(self, name: str) -> Path | None:
        core_dir = self.config.core_dir
        if core_dir is None or name not in CORE_FILES:
            return None
        path = core_dir / name
        return path if path.is_file() else None

    def saved_at(self, slug: str) -> datetime | None:
        try:
            stat = self._state_path(slug).stat()
        except (KeyError, FileNotFoundError):
            return None
        return datetime.fromtimestamp(stat.st_mtime, UTC)

    def read_state(self, slug: str) -> bytes | None:
        try:
            return self._state_path(slug).read_bytes()
        except (KeyError, FileNotFoundError):
            return None

    def write_state(self, slug: str, data: bytes) -> None:
        """Replace `slug`'s save state, atomically (a half-written state
        would load as a crash)."""
        if not data or len(data) > MAX_STATE_BYTES:
            raise ValueError("save state is empty or too big")
        path = self._state_path(slug)
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_bytes(data)
        tmp.replace(path)

    def forget_state(self, slug: str) -> bool:
        """A new game from the start: drop the save. False when there was none."""
        try:
            self._state_path(slug).unlink()
        except (KeyError, FileNotFoundError):
            return False
        return True

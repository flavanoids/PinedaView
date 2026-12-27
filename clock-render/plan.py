# SPDX-License-Identifier: Apache-2.0
"""Which photo is on when. Photos change at :06, :18, :30, :42 and :54, clear
of the minute turning; a turn is numbered from 1970, so its time (and which
way the camera goes) follows from its number."""

from __future__ import annotations

import json
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from pathlib import Path

HOLD_S = 12
FIRST_S = 6
Picker = Callable[[str, list[str], float], Awaitable[str]]


def starts(turn: int) -> int:
    return turn * HOLD_S + FIRST_S


def turns_in(minute: int) -> range:
    """The turns seen in a minute: the one on as it starts, to its last."""
    return range(minute * 60 // HOLD_S - 1, (minute + 1) * 60 // HOLD_S)


def direction(turn: int) -> int:
    return 1 if turn % 2 else -1


@dataclass
class Plan:
    """The photos chosen so far, kept in `path` so a restart carries on."""

    path: Path
    chosen: dict[int, str] = field(default_factory=dict)
    recent: list[str] = field(default_factory=list)
    new: list[str] = field(default_factory=list)
    """Photos just added to the library: on next."""

    def load(self) -> Plan:
        try:
            got = json.loads(self.path.read_text())
            self.chosen = {int(k): str(v) for k, v in got["chosen"].items()}
            self.recent = [str(n) for n in got["recent"]]
        except (OSError, ValueError, KeyError, AttributeError, TypeError):
            self.chosen, self.recent = {}, []
        return self

    def save(self) -> None:
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps({"chosen": self.chosen, "recent": self.recent}))
        tmp.replace(self.path)

    async def fill(self, minute: int, library: set[str], pick: Picker) -> list[tuple[int, str]]:
        """Every turn of `minute` with its photo, choosing what isn't yet."""
        out: list[tuple[int, str]] = []
        for turn in turns_in(minute):
            name = self.chosen.get(turn)
            if name not in library:
                self.new = [n for n in self.new if n in library]
                was = self.chosen.get(turn - 1, "")
                name = self.new.pop(0) if self.new else await pick(was, self.recent, starts(turn))
                self.chosen[turn] = name
                self.recent = [*(n for n in self.recent if n != name), name][-len(library) :]
            out.append((turn, name))
        oldest = turns_in(minute)[0] - 60
        self.chosen = {t: n for t, n in self.chosen.items() if t >= oldest}
        return out

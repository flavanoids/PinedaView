# SPDX-License-Identifier: Apache-2.0
"""A finished minute of video, checked, and where its pieces lie in it."""

from __future__ import annotations

import struct
from pathlib import Path


class BadSegmentError(Exception):
    """A minute that mustn't be shown."""


def boxes(data: bytes) -> list[tuple[str, int, int]]:
    """An MP4's top-level boxes: type, start, end."""
    out: list[tuple[str, int, int]] = []
    at = 0
    while at + 8 <= len(data):
        size, kind = struct.unpack_from(">I4s", data, at)
        if size == 1 and at + 16 <= len(data):
            size = struct.unpack_from(">Q", data, at + 8)[0]
        if size < 8 or at + size > len(data):
            raise BadSegmentError(f"cut short at {at}")
        out.append((kind.decode("latin-1"), at, at + size))
        at += size
    return out


def _samples(moof: bytes) -> int:
    """How many frames a moof's trun boxes say follow."""
    total = at = 0
    while (at := moof.find(b"trun", at)) >= 0:
        total += struct.unpack_from(">I", moof, at + 8)[0]
        at += 4
    return total


def pieces(path: Path, *, frames: int, per_piece: int) -> list[int]:
    """Byte offsets: the header is [0, p0), piece i is [p(i), p(i+1)).
    Raises BadSegmentError unless every frame and piece is there."""
    data = path.read_bytes()
    found = boxes(data)
    starts = [a for kind, a, _ in found if kind == "moof"]
    if not starts or {k for k, _, b in found if b <= starts[0]} < {"ftyp", "moov"}:
        raise BadSegmentError("no header")
    counts = [_samples(data[a:b]) for kind, a, b in found if kind == "moof"]
    want = -(-frames // per_piece)
    if len(starts) != want or any(c != per_piece for c in counts[:-1]) or sum(counts) != frames:
        raise BadSegmentError(
            f"{len(starts)} pieces, {sum(counts)} frames; wanted {want}, {frames}"
        )
    end = [b for kind, _, b in found if kind == "mdat"][-1]
    return [*starts, end]


def blank(frame: memoryview, width: int, height: int) -> bool:
    """Nothing drawn: a frame all of one brightness (NV12, luma first)."""
    luma = bytes(frame[: width * height : 4099])
    return max(luma) - min(luma) < 4

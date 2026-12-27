# SPDX-License-Identifier: Apache-2.0
"""Finding faces (faces.py) and keeping them with the photos."""

from __future__ import annotations

import io
import math
from typing import TYPE_CHECKING

import pytest
from PIL import Image

from pinedaview import faces
from pinedaview.photos import PhotoStore

if TYPE_CHECKING:
    from pathlib import Path


def _outputs(*seen: tuple[int, int, float, float, float]) -> faces.Outputs:
    """The model's raw outputs with a face at each (cell x, cell y) of the
    coarse grid: its score, width and height (px)."""
    out: dict[str, list[float]] = {}
    for stride in (8, 16, 32):
        n = (faces.SIDE // stride) ** 2
        out |= {f"cls_{stride}": [0.0] * n, f"obj_{stride}": [0.0] * n}
        out[f"bbox_{stride}"] = [0.0] * (n * 4)
    for x, y, score, w, h in seen:
        i = y * 20 + x
        out["cls_32"][i] = out["obj_32"][i] = score
        out["bbox_32"][i * 4 : i * 4 + 4] = [0.5, 0.5, math.log(w / 32), math.log(h / 32)]
    return out


def test_a_face_is_a_share_of_the_photo_and_counted_once() -> None:
    sizes = []

    def detect(square: Image.Image) -> faces.Outputs:
        sizes.append(square.size)
        # In the first look only: two cells that saw one face, and a doubt.
        first = len(sizes) == 1
        return (
            _outputs((9, 4, 0.9, 64, 96), (10, 4, 0.8, 64, 96), (2, 2, 0.4, 64, 64))
            if first
            else _outputs()
        )

    found = faces.find(Image.new("RGB", (1280, 960)), detect)
    # Its middle at 304, 144 of 640 x 480.
    assert found == [(0.425, 0.2, 0.1, 0.2)]
    # One look at the whole, then closer in overlapping squares.
    assert set(sizes) == {(640, 640)}
    assert len(sizes) == 1 + 3 * 2


def _jpeg() -> bytes:
    out = io.BytesIO()
    Image.new("RGB", (64, 48), "red").save(out, "JPEG")
    return out.getvalue()


def test_photos_keep_their_faces(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    store = PhotoStore(tmp_path / "photos")
    # No finder here: not known, so looked for again once there is one.
    monkeypatch.setattr(faces, "load_detector", lambda: None)
    assert store.add("a.jpg", _jpeg()).faces is None
    assert store.backfill_faces() == 0

    box = (0.1, 0.2, 0.3, 0.4)
    monkeypatch.setattr(faces, "load_detector", lambda: _outputs)
    monkeypatch.setattr(faces, "find", lambda _image, _detect: [box])
    assert store.backfill_faces() == 1
    assert store.backfill_faces() == 0
    assert [p.faces for p in store.all()] == [[box]]


def test_the_model_is_there_and_runs() -> None:
    assert faces.MODEL.stat().st_size > 200_000
    pytest.importorskip("onnxruntime")
    detect = faces.load_detector()
    assert detect
    assert faces.find(Image.new("RGB", (300, 200), "grey"), detect) == []

# SPDX-License-Identifier: Apache-2.0
"""Where the faces are in a photo, so the Photo Clock can keep off them.

YuNet (models/face_yunet.onnx, 227 KB, MIT), run by the onnxruntime that the
``depth`` extra brings. Without it nothing is known about faces, and the
clock stands where it would have.
"""

from __future__ import annotations

import logging
import math
from collections.abc import Callable, Iterator, Mapping, Sequence
from importlib import import_module
from pathlib import Path

from PIL import Image

logger = logging.getLogger(__name__)

Face = tuple[float, float, float, float]
"""Left, top, width and height, as shares of the photo (EXIF-upright)."""

Outputs = Mapping[str, Sequence[float]]
Detector = Callable[[Image.Image], Outputs]

MODEL = Path(__file__).parent / "models" / "face_yunet.onnx"
SIDE = 640
"""The square the model looks at."""
_FINE = 1280
"""The photo's long side for the second look, in overlapping squares: small
faces (a group, a dance floor) are lost in the first."""
_STRIDES = (8, 16, 32)
_SURE = 0.6
_SAME = 0.3


def _boxes(out: Outputs) -> Iterator[tuple[float, float, float, float, float]]:
    """(score, left, top, width, height), px, from the model's raw outputs.

    It makes one guess a cell, on three grids.
    """
    for stride in _STRIDES:
        cols = SIDE // stride
        box = out[f"bbox_{stride}"]
        both = zip(out[f"cls_{stride}"], out[f"obj_{stride}"], strict=True)
        for i, (cls, obj) in enumerate(both):
            score = math.sqrt(min(max(cls, 0.0), 1.0) * min(max(obj, 0.0), 1.0))
            if score < _SURE:
                continue
            dx, dy, dw, dh = box[i * 4 : i * 4 + 4]
            w, h = math.exp(dw) * stride, math.exp(dh) * stride
            x, y = (i % cols + dx) * stride, (i // cols + dy) * stride
            yield score, x - w / 2, y - h / 2, w, h


def _overlap(a: Face, b: Face) -> float:
    """How much of the smaller box the two share."""
    w = min(a[0] + a[2], b[0] + b[2]) - max(a[0], b[0])
    h = min(a[1] + a[3], b[1] + b[3]) - max(a[1], b[1])
    return max(w, 0.0) * max(h, 0.0) / max(min(a[2] * a[3], b[2] * b[3]), 1e-9)


def _steps(length: int) -> list[int]:
    """Where squares start to cover `length` px, at least a fifth shared."""
    if length <= SIDE:
        return [0]
    n = math.ceil((length - SIDE) / (SIDE * 0.8))
    return [round(i * (length - SIDE) / n) for i in range(n + 1)]


def find(image: Image.Image, detect: Detector) -> list[Face]:
    """The faces in an upright photo, surest first."""
    found: list[tuple[float, Face]] = []
    for side in (SIDE, _FINE):
        k = side / max(image.size)
        small = image.convert("RGB").resize(
            (max(1, round(image.width * k)), max(1, round(image.height * k)))
        )
        for top in _steps(small.height):
            for left in _steps(small.width):
                # Past the photo's edge the square is black.
                square = small.crop((left, top, left + SIDE, top + SIDE))
                for score, x, y, w, h in _boxes(detect(square)):
                    found.append(
                        (
                            score,
                            (
                                (x + left) / small.width,
                                (y + top) / small.height,
                                w / small.width,
                                h / small.height,
                            ),
                        )
                    )
    # The same face seen in several cells, squares or sizes is one face.
    kept: list[Face] = []
    for _, face in sorted(found, reverse=True):
        if all(_overlap(face, k) < _SAME for k in kept):
            kept.append(face)
    return [(round(x, 4), round(y, 4), round(w, 4), round(h, 4)) for x, y, w, h in kept]


def load_detector() -> Detector | None:
    """The model, ready to run, or None where onnxruntime isn't installed."""
    try:
        # An optional extra, and tens of MB: loaded only to look at photos.
        np = import_module("numpy")
        ort = import_module("onnxruntime")
    except ImportError:
        return None
    options = ort.SessionOptions()
    options.intra_op_num_threads = 2
    session = ort.InferenceSession(str(MODEL), options, providers=["CPUExecutionProvider"])
    entry = session.get_inputs()[0].name
    names = [o.name for o in session.get_outputs()]

    def detect(square: Image.Image) -> Outputs:
        bgr = np.asarray(square, dtype=np.float32)[..., ::-1].transpose(2, 0, 1)[None]
        got = session.run(names, {entry: np.ascontiguousarray(bgr)})
        return {n: v.ravel().tolist() for n, v in zip(names, got, strict=True)}

    return detect

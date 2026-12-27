#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Split photos into the layers the rendered Photo Clock moves apart.

For each photo: the filled-in background (`plate.jpg`), the subject with its
own edge colours (`subject.webp`), how far away everything is (`depth.bin`),
any string lights (`bulb.png`, `halo.png`), and `meta.json`: what was found
and how far the camera may move (see `judge`). See docs/CLOCK_VIDEO.md.

    prep.py PHOTOS_DIR OUT_DIR [--reverse] [--only NAME ...] [--watch SECONDS]

Two boxes can share a library: one runs it as is, the other with --reverse,
and their OUT_DIRs are copied to each other as they go.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
import time
from pathlib import Path

import numpy as np
import torch
from layers import key
from PIL import Image, ImageOps
from scipy import ndimage as nd

VERSION = 1
WIDE = 2688  # px across: 1920 on screen, zoomed in to 1.23x, and some to spare
SMALL = 720  # the long side of the depth maps
# Large (…-Large-hf) finds finer edges, but is CC-BY-NC: not for commercial use.
DEPTH = os.environ.get("DEPTH_MODEL") or "depth-anything/Depth-Anything-V2-Small-hf"
# The camera's sideways reach (px on a 1920 screen), as in render/scene.ts.
REACH = 135.0
# The depth at which subject and background move as one (scene shaders).
LOCKED = 0.75

F32 = np.float32


def resized(a: np.ndarray, w: int, h: int, how=Image.Resampling.BICUBIC) -> np.ndarray:
    if a.ndim == 2:
        return np.asarray(Image.fromarray(a.astype(F32)).resize((w, h), how))
    return np.dstack([resized(a[..., i], w, h, how) for i in range(a.shape[2])])


def to8(a: np.ndarray) -> np.ndarray:
    return (np.clip(a, 0, 1) * 255 + 0.5).astype(np.uint8)


def guided(g: np.ndarray, p: np.ndarray, r: int, eps: float) -> np.ndarray:
    def box(x):
        return nd.uniform_filter(x, 2 * r + 1)

    mg, mp = box(g), box(p)
    a = (box(g * p) - mg * mp) / (box(g * g) - mg * mg + eps)
    return box(a) * g + box(mp - a * mg)


def edge_colours(img: np.ndarray, a: np.ndarray) -> np.ndarray:
    """The subject's own colour under its soft edge, so none of the old
    background rides along (blur-fusion foreground estimation)."""

    def step(f, b, r):
        def box(x):
            return nd.uniform_filter(x, (2 * r + 1, 2 * r + 1, 1))

        al = a[..., None]
        ba = box(al)
        fh = box(f * al) / (ba + 1e-5)
        bh = box(b * (1 - al)) / (1 - ba + 1e-5)
        return np.clip(fh + al * (img - al * fh - (1 - al) * bh), 0, 1), bh

    f, b = step(img, img, 45)
    f, _ = step(f, b, 3)
    return np.where(a[..., None] > 0.995, img, f)


class Models:
    def __init__(self, lama: Path, faces: Path) -> None:
        from transformers import AutoImageProcessor, AutoModelForDepthEstimation

        self.faces = faces
        self.lama = torch.jit.load(str(lama), map_location="cpu").eval()
        self.pre = AutoImageProcessor.from_pretrained(DEPTH)
        self.net = AutoModelForDepthEstimation.from_pretrained(DEPTH).eval()

    def depth(self, img: np.ndarray, w: int, h: int) -> np.ndarray:
        ih, iw = img.shape[:2]
        k = (1148 * 770 / (iw * ih)) ** 0.5
        size = {"height": round(ih * k / 14) * 14, "width": round(iw * k / 14) * 14}
        with torch.no_grad():
            x = self.pre(
                images=Image.fromarray(to8(img)),
                return_tensors="pt",
                size=size,
                keep_aspect_ratio=False,
            )
            d = self.net(**x).predicted_depth[None]
            d = torch.nn.functional.interpolate(d, (h, w), mode="area")
        return d[0, 0].numpy().astype(F32)

    def fill(self, img: np.ndarray, hole: np.ndarray) -> np.ndarray:
        h, w = hole.shape
        k = min(1.0, (1440 * 960 / (w * h)) ** 0.5)
        sw, sh = round(w * k / 8) * 8, round(h * k / 8) * 8
        small = np.clip(resized(img, sw, sh, Image.Resampling.LANCZOS), 0, 1)
        m = np.asarray(Image.fromarray(to8(hole.astype(F32))).resize((sw, sh))) > 100
        with torch.no_grad():
            out = (
                self.lama(
                    torch.tensor(small).permute(2, 0, 1)[None],
                    torch.tensor(m[None, None].astype(F32)),
                )[0]
                .permute(1, 2, 0)
                .numpy()
            )
        out = resized(out, w, h)
        soft = np.maximum(np.clip(nd.gaussian_filter(hole.astype(F32), 4) * 2, 0, 1), hole)
        return img * (1 - soft[..., None]) + out * soft[..., None]


def bulbs(plate: np.ndarray) -> tuple[np.ndarray, int]:
    """String lights and the like in a dark photo, shared out between three
    channels so each can twinkle in its own time."""
    h, w = plate.shape[:2]
    k = 1440 / max(w, h)
    sw, sh = round(w * k), round(h * k)
    p = resized(plate, sw, sh, Image.Resampling.BOX)
    out = np.zeros((sh, sw, 3), F32)
    lum = p.max(-1)
    if np.median(lum) > 0.32:
        return out, 0
    lab, _ = nd.label(lum > 0.86)
    rng = np.random.default_rng(4)
    around = nd.median_filter(resized(lum, sw // 8, sh // 8), 9)
    n = 0
    for i, o in enumerate(nd.find_objects(lab), 1):
        q = lab[o] == i
        area, (bh, bw) = q.sum(), q.shape
        cy, cx = (o[0].start + o[0].stop) // 2, (o[1].start + o[1].stop) // 2
        dark = around[min(cy // 8, sh // 8 - 1), min(cx // 8, sw // 8 - 1)]
        round_ = area > 0.55 * bh * bw and max(bh, bw) < 2.2 * min(bh, bw)
        if 25 <= area <= 900 and round_ and cy < sh * 0.6 and dark < 0.45:
            out[o][q, rng.integers(3)] = 1
            n += 1
    return (out, n) if n >= 4 else (np.zeros_like(out), 0)


def smooth_inside(d: np.ndarray, m: np.ndarray) -> np.ndarray:
    """`d` where `m`, carried out past its edges, smoothed."""
    s, k = np.zeros_like(d), np.zeros_like(d)
    for sg, wt in ((5, 1.0), (20, 1e-3), (80, 1e-6)):
        s += wt * nd.gaussian_filter(d * m, sg)
        k += wt * nd.gaussian_filter(m, sg)
    return nd.gaussian_filter(s / (k + 1e-12), 3)


def folding(d: np.ndarray, across: int) -> float:
    """How far the camera could move before near things' edges fold over
    what's behind them (doubled trunks, halved lights): 1 is just that."""
    per_px = np.abs(np.diff(d, axis=1)) * across / 1920
    return float(REACH * np.quantile(per_px, 0.9995))


def made_up_faces(plate: np.ndarray, hole: np.ndarray, model: Path) -> int:
    """Faces in the filled-in background that the fill had a hand in: someone
    half hidden behind the subject, finished with a face that isn't theirs."""
    import cv2

    h, w = hole.shape
    k = min(1.0, 1600 / max(w, h))
    size = (round(w * k), round(h * k))
    small = cv2.resize(to8(plate)[..., ::-1], size, interpolation=cv2.INTER_AREA)
    filled = cv2.resize(hole.astype(np.uint8), size, interpolation=cv2.INTER_NEAREST)
    _, found = cv2.FaceDetectorYN.create(str(model), "", size, 0.65).detect(small)
    n = 0
    for x, y, fw, fh in [] if found is None else found[:, :4]:
        box = filled[max(0, int(y)) : int(y + fh), max(0, int(x)) : int(x + fw)]
        n += int(box.size > 0 and fw < size[0] / 4 and box.mean() > 0.08)
    return n


def judge(share: float, ragged: float, ahead: float, holes: float) -> tuple[float, bool, list[str]]:
    """How far to move (1 is all of it), whether to use the cutout, and
    anything a person should look at."""
    if share < 0.02:
        return 0.7, False, []
    notes = []
    move = 1.0
    if share > 0.6:
        move = 0.5
    if ragged > 0.35:
        move, _ = min(move, 0.45), notes.append("soft or ragged cutout")
    if ahead < 0.04:
        move, _ = (
            min(move, 0.35),
            notes.append("subject isn't in front of its background"),
        )
    if holes > 0.06:
        move, _ = min(move, 0.45), notes.append("holes in the cutout")
    return move, True, notes


def cutout(cut: Path, w: int, h: int) -> np.ndarray:
    """How much of each pixel is the subject; nothing, without a cutout."""
    if not cut.is_file():
        return np.zeros((h, w), F32)
    with Image.open(cut) as c:
        a = c.convert("RGBA").getchannel("A").resize((w, h), Image.Resampling.BICUBIC)
    return np.asarray(a).astype(F32) / 255


def prepare(photos: Path, name: str, out: Path, models: Models) -> dict:
    t0 = time.time()
    src = photos / name
    im = ImageOps.exif_transpose(Image.open(src)).convert("RGB")
    w = min(WIDE, im.width) // 8 * 8
    h = round(im.height * w / im.width) // 8 * 8
    img = np.asarray(im.resize((w, h), Image.Resampling.LANCZOS)).astype(F32) / 255
    sw, sh = (SMALL, round(SMALL * h / w)) if w >= h else (round(SMALL * w / h), SMALL)

    cut = photos / ".cache" / f"subject_{name}.webp"
    a = cutout(cut, w, h)
    share = float((a > 0.5).mean())
    ragged = float(((a > 0.1) & (a < 0.9)).mean() / max(share, 0.01))
    solid = a > 0.5
    holes = float(
        (nd.binary_fill_holes(solid[::4, ::4]) ^ solid[::4, ::4]).mean() / max(share, 0.01)
    )

    near = models.depth(img, sw, sh)
    faces = 0
    if share >= 0.02:
        band = nd.gaussian_filter(((a > 0.02) & (a < 0.98)).astype(F32), 2)
        band = np.clip(band * 2, 0, 1)
        fine = np.clip(guided(img @ np.array([0.299, 0.587, 0.114], F32), a, 4, 2e-4), 0, 1)
        a = np.clip((a * (1 - band) + fine * band - 0.06) / 0.88, 0, 1)
        hole = nd.binary_dilation(a > 0.02, iterations=16)
        plate = models.fill(img, hole)
        faces = made_up_faces(plate, hole, models.faces)
        far = models.depth(plate, sw, sh)
        subject = np.dstack([edge_colours(img, a), a])
    else:
        plate, far, subject = img, near, None

    # One scale for both maps, robust to a stray extreme.
    lo = min(np.quantile(near, 0.005), np.quantile(far, 0.005))
    hi = max(np.quantile(near, 0.995), np.quantile(far, 0.995))
    near, far = (np.clip((d - lo) / max(hi - lo, 1e-3), 0, 1.05) for d in (near, far))
    ahead = 1.0
    front = np.full_like(near, 0.75)
    if subject is not None:
        m = np.asarray(Image.fromarray(a).resize((sw, sh), Image.Resampling.BOX))
        core = nd.binary_erosion(m > 0.9, iterations=2)
        if core.sum() < 50:
            core = m > 0.5
        ring = nd.binary_dilation(m > 0.1, iterations=25) & (m < 0.1)
        if ring.any() and core.any():
            ahead = float(np.median(near[core]) - np.median(near[ring]))
        front = smooth_inside(near, core.astype(F32))

    move, _, notes = judge(share, ragged, ahead, holes)
    if faces:
        # Nothing hidden may come into view: the camera moves, the layers don't.
        far, front = np.full_like(far, LOCKED), np.full_like(front, LOCKED)
        notes.append("someone half hidden behind: layers kept together")
    # Smooth the background's depth until its edges don't fold; past a
    # point, move less instead.
    across = sw if w >= h else round(sw)
    for sigma in (9, 13, 18, 24):
        back = nd.gaussian_filter(far, sigma, mode="nearest")
        if folding(back, across) * move < 0.85:
            break
    fold = folding(back, across)
    move = round(min(move, 0.85 / max(fold, 1e-3)), 3)
    lights, n = bulbs(plate)

    tmp = out / f".{key(name)}.{os.getpid()}"
    shutil.rmtree(tmp, ignore_errors=True)
    tmp.mkdir(parents=True)
    Image.fromarray(to8(plate)).save(tmp / "plate.jpg", quality=95, subsampling=0)
    if subject is not None:
        Image.fromarray(to8(subject)).save(tmp / "subject.webp", quality=95, method=2)
    np.stack([back, front], -1).astype("<f2").tofile(tmp / "depth.bin")
    if n:
        near_glow = nd.gaussian_filter(lights, (2, 2, 0))
        glow = np.clip(nd.gaussian_filter(lights, (16, 16, 0)) * 6, 0, 1)
        Image.fromarray(to8(near_glow)).save(tmp / "bulb.png")
        Image.fromarray(to8(glow)).save(tmp / "halo.png")
    meta = {
        "version": VERSION,
        "name": name,
        "mtime": src.stat().st_mtime,
        "cut": cut.is_file(),
        "w": w,
        "h": h,
        "depth": [sw, sh],
        "move": move,
        "subject": subject is not None,
        "share": round(share, 3),
        "ragged": round(ragged, 3),
        "ahead": round(ahead, 3),
        "holes": round(holes, 3),
        "faces": faces,
        "fold": round(fold, 3),
        "sigma": sigma,
        "bulbs": n,
        "notes": notes,
        "seconds": round(time.time() - t0, 1),
    }
    (tmp / "meta.json").write_text(json.dumps(meta, indent=1))
    final = out / key(name)
    shutil.rmtree(final, ignore_errors=True)
    tmp.rename(final)
    return meta


def library(photos: Path) -> list[str]:
    meta = json.loads((photos / ".cache" / "metadata.json").read_text())
    return sorted(
        n
        for n, e in meta.items()
        if (photos / n).is_file() and not e.get("pending") and not e.get("rotation")
    )


def done(photos: Path, out: Path, name: str) -> bool:
    """Prepared by this version, or tried and given up on, since it changed."""
    for f in (out / key(name) / "meta.json", out / f"{key(name)}.failed"):
        try:
            m = json.loads(f.read_text())
        except (OSError, ValueError):
            continue
        # Prepared before the server had cut its subject out: again, with it.
        late = m.get("cut") is False and (photos / ".cache" / f"subject_{name}.webp").is_file()
        same = m.get("mtime") == (photos / name).stat().st_mtime
        if m.get("version") == VERSION and same and not late:
            return True
    return False


def forget(photos: Path, out: Path) -> None:
    """Delete the layers of photos that have been deleted."""
    for meta in out.glob("*/meta.json"):
        try:
            name = json.loads(meta.read_text())["name"]
        except (OSError, ValueError, KeyError):
            continue
        # Its own folder, and the photo certainly gone (not a disk away).
        if meta.parent.name == key(name) and any(photos.iterdir()) and not (photos / name).exists():
            shutil.rmtree(meta.parent)
            print(f"forgot {meta.parent.name}", flush=True)


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("photos", type=Path)
    p.add_argument("out", type=Path)
    p.add_argument("--lama", type=Path, required=True)
    p.add_argument("--faces", type=Path, required=True, help="the YuNet face finder")
    p.add_argument("--reverse", action="store_true")
    p.add_argument("--only", nargs="*")
    p.add_argument("--redo", action="store_true")
    p.add_argument("--threads", type=int, default=os.cpu_count() or 4)
    p.add_argument("--watch", type=float, default=0)
    o = p.parse_args()
    torch.set_num_threads(o.threads)
    o.out.mkdir(parents=True, exist_ok=True)
    models: Models | None = None
    while True:
        names = o.only or library(o.photos)
        if o.reverse:
            names = names[::-1]
        for name in names:
            if not o.redo and done(o.photos, o.out, name):
                continue
            models = models or Models(o.lama, o.faces)
            try:
                m = prepare(o.photos, name, o.out, models)
                print(
                    json.dumps({k: m[k] for k in ("name", "seconds", "move", "notes")}),
                    flush=True,
                )
            except Exception as exc:  # a bad photo mustn't stop the rest
                print(f"failed {name}: {exc!r}", file=sys.stderr, flush=True)
                fail = {"version": VERSION, "error": repr(exc), "name": name}
                if (o.photos / name).is_file():
                    fail["mtime"] = (o.photos / name).stat().st_mtime
                (o.out / f"{key(name)}.failed").write_text(json.dumps(fail))
        if not o.watch:
            return 0
        models = None  # GBs of RAM: not held between uploads
        forget(o.photos, o.out)
        time.sleep(o.watch)


if __name__ == "__main__":
    raise SystemExit(main())

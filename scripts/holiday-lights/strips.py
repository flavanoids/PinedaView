#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Cut the path-traced string lights into the pictures the clock shows.

    strips.py <renders dir> <web/src/assets/lights>

Reads what render.sh left (``<string>_bulbs.exr``, its ``.json`` and
``<string>_wall.exr``) and writes, for each string:

- ``<string>-<side>.webp``: the string lit, as four edge strips. The bulbs
  that twinkle are down to an ember in it: dim, and orange, as a filament is.
- ``<string>-bulbs.webp``: what each of those bulbs adds when it burns, glow
  and all. Laid over the strips it makes the picture with that bulb fully lit,
  so fading it cools the filament and takes its light off everything round it.
- ``<string>-mirror.webp``: a small soft copy for the clock's glass to mirror.

and ``twinklers.json``, where each of them goes (web/src/lib/holidayLights.ts).

Needs numpy, scipy, Pillow and OpenEXR. Nothing at run time uses this.
"""

from __future__ import annotations

import json
import math
import random
import sys
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import OpenEXR
from PIL import Image
from scipy.ndimage import gaussian_filter

STRIP = 230  # of 1280; web/src/lib/holidayLights.ts STRIP
GROUPS = 8  # lights.py
WARM = (1.0, 0.42, 0.15)
WHITE = (1.0, 1.0, 1.0)
EMBER = (1.0, 0.36, 0.13)  # what cooling takes from each colour
EMBER_LIGHT = 0.035  # of its full light
Rgb = np.ndarray


@dataclass(frozen=True)
class Look:
    """How one string is lit; colours by the bulb's hue (lights.py)."""

    tints: tuple[tuple[float, float, float], ...]
    glow: float  # how strongly its glow
    spill: float  # and its light on the photo show
    body: float  # how far the lit bulbs themselves are stopped down
    room: float  # how bright the wire (and the fir) is by the room's own light
    reach: int  # half the side of the square a bulb's light is cut to
    every: int  # one bulb in so many twinkles


LOOKS = {
    "c9": Look((WHITE,) * 4, 0.8, 0.05, 0.28, 0.9, 150, 3),
    "fairy": Look((WARM,) * 4, 1.15, 0.03, 0.7, 0.9, 100, 4),
    "garland": Look(
        ((1.0, 0.05, 0.04), (0.10, 0.85, 0.16), WARM, WARM), 1.5, 0.03, 0.55, 0.42, 100, 4
    ),
}


def load(path: Path) -> dict[str, Rgb]:
    """Return a render's light groups, its studio light and its coverage."""
    channels = {k: c for p in OpenEXR.File(str(path)).parts for k, c in p.channels.items()}

    def layer(name: str) -> Rgb:
        return next(
            np.asarray(c.pixels, np.float32) for k, c in channels.items() if k.endswith(name)
        )

    out = {
        n: layer(f"Combined_{n}")[..., :3] for n in (*(f"g{i}" for i in range(GROUPS)), "studio")
    }
    out["alpha"] = np.clip(layer("Combined")[..., 3:4], 0, 1)
    return out


def encode(light: Rgb) -> Rgb:
    """Linear light to sRGB, 0-1: hot bulbs keep their colour, only the filament goes white."""
    light = np.maximum(light, 0)
    top = light.max(-1, keepdims=True)
    knee = 0.75
    soft = np.where(
        top > knee, knee + (1 - knee) * (1 - np.exp(-(top - knee) / (1 - knee) / 1.6)), top
    )
    light = light * soft / np.maximum(top, 1e-6)
    light = light + (1 - light) * np.clip((top - 1.6) / 9, 0, 1) * 0.5
    return np.clip(light, 0, 1) ** (1 / 2.2)


def blur(img: Rgb, px: float) -> Rgb:
    return gaussian_filter(img, (px, px, 0))


def fade_in(h: int, w: int) -> Rgb:
    """1 at the edge, 0 where the strips end, so they never show a seam."""
    y, x = np.mgrid[0:h, 0:w]
    edge = np.minimum(np.minimum(x, w - 1 - x), np.minimum(y, h - 1 - y)) / STRIP
    t = np.clip((1 - edge) / 0.55, 0, 1)
    return (t * t * (3 - 2 * t))[..., None]


def save(rgba: Rgb, path: Path) -> None:
    """Save colour multiplied by alpha as a picture, whose colour isn't."""
    alpha = rgba[..., 3:4]
    flat = np.concatenate([rgba[..., :3] / np.maximum(alpha, 1e-4), alpha], -1)
    img = Image.fromarray((np.clip(flat, 0, 1) * 255 + 0.5).astype(np.uint8), "RGBA")
    img.save(path, quality=88, alpha_quality=95, method=6)


class String:
    """One string of lights, to be drawn with any of its bulbs up or down."""

    def __init__(self, name: str, renders: Path) -> None:
        self.look = LOOKS[name]
        self.seen = load(renders / f"{name}_bulbs.exr")
        self.wall = load(renders / f"{name}_wall.exr")
        for i in range(GROUPS):
            self.wall[f"g{i}"] = blur(self.wall[f"g{i}"], 3)
        self.bulbs = json.loads((renders / f"{name}_bulbs.exr.json").read_text())
        h, w = self.seen["alpha"].shape[:2]
        self.size = (h, w)
        self.window = fade_in(h, w)
        # Whose light each pixel of a group's picture is: the nearest of its bulbs.
        y, x = np.mgrid[0:h, 0:w].astype(np.float32)
        self.owner = []
        for g in range(GROUPS):
            mine = [i for i, b in enumerate(self.bulbs) if b["group"] == g]
            far = np.stack(
                [(x - self.bulbs[i]["x"]) ** 2 + (y - self.bulbs[i]["y"]) ** 2 for i in mine]
            )
            self.owner.append(np.array(mine)[far.argmin(0)])

    def colours(self, name: str, down: set[int]) -> Rgb:
        """Each bulb's light: no two alike, as bought; those in `down` nearly out."""
        rng = random.Random(name)
        out = []
        for i, bulb in enumerate(self.bulbs):
            strength = rng.uniform(0.78, 1.12)
            warmer = rng.uniform(0.86, 1.08)
            r, g, b = self.look.tints[bulb["hue"]]
            light = np.array([r, g * warmer, b * warmer**2]) * strength
            if i in down:
                light = light * EMBER * EMBER_LIGHT
            out.append(light)
        return np.array(out, np.float32)

    def draw(self, colours: Rgb, box: tuple[int, int, int, int] | None = None) -> Rgb:
        """The string as RGBA, its colour multiplied by its alpha; only `box`
        (x0, y0, x1, y1) of it if given."""
        h, w = self.size
        x0, y0, x1, y1 = box or (0, 0, w, h)
        # The glow comes from further off than the box.
        pad = 100
        ax, ay, bx, by = max(0, x0 - pad), max(0, y0 - pad), min(w, x1 + pad), min(h, y1 + pad)
        at = np.s_[ay:by, ax:bx]
        lit = sum(self.seen[f"g{g}"][at] * colours[self.owner[g][at]] for g in range(GROUPS))
        cast = sum(self.wall[f"g{g}"][at] * colours[self.owner[g][at]] for g in range(GROUPS))
        alpha = self.seen["alpha"][at]
        look = self.look
        # Only the bulbs bloom, not what they light up.
        hot = np.clip(lit - 0.8, 0, 14)
        bloom = blur(hot, 9) * 0.16 + blur(hot, 30) * 0.15
        # The bulbs exposed for their own colour, not for the light they throw.
        light = np.maximum(
            encode(lit * look.body),
            encode(bloom * look.glow + cast * look.spill) * self.window[at],
        )
        # A lit bulb is solid: what's behind it doesn't show through.
        solid = np.clip(lit.max(-1, keepdims=True) * 1.5, 0, 1) * alpha
        cover = np.maximum(light.max(-1, keepdims=True), solid)
        wire = encode(self.seen["studio"][at] / np.maximum(alpha, 1e-3) * look.room)
        out = np.concatenate([light + wire * alpha * (1 - cover), cover + alpha * (1 - cover)], -1)
        return out[y0 - ay : y1 - ay, x0 - ax : x1 - ax]

    def mirror(self, colours: Rgb) -> Image.Image:
        lit = sum(self.seen[f"g{g}"] * colours[self.owner[g]] for g in range(GROUPS))
        cast = sum(self.wall[f"g{g}"] * colours[self.owner[g]] for g in range(GROUPS))
        soft = encode(blur(np.clip(lit - 0.8, 0, 14), 14) * 1.2 + cast * 0.25)
        return Image.fromarray((soft * 255).astype(np.uint8)).resize(
            (256, 160), Image.Resampling.LANCZOS
        )


def over(want: Rgb, base: Rgb) -> Rgb:
    """What to lay over `base` to get `want` (all colour times alpha), exactly,
    with as little cover as that takes."""
    gain = (want[..., :3] - base[..., :3]) / np.maximum(1 - base[..., :3], 1e-3)
    loss = (base[..., :3] - want[..., :3]) / np.maximum(base[..., :3], 1e-3)
    more = (want[..., 3:] - base[..., 3:]) / np.maximum(1 - base[..., 3:], 1e-3)
    alpha = np.clip(np.concatenate([gain, loss, more], -1).max(-1, keepdims=True), 0, 1)
    colour = np.clip(want[..., :3] - base[..., :3] * (1 - alpha), 0, alpha)
    return np.concatenate([colour, alpha], -1)


def choose(string: String) -> list[int]:
    """The bulbs that twinkle: spread about, never two side by side."""
    n, every = len(string.bulbs), string.look.every
    rng = random.Random(3)
    return [min(n - 1, i + rng.randrange(every - 1)) for i in range(0, n, every)]


def make(name: str, renders: Path, out: Path) -> list[list[int]]:
    string = String(name, renders)
    h, w = string.size
    picked = choose(string)
    down = string.draw(string.colours(name, set(picked)))
    for side, (x0, y0, x1, y1) in {
        "top": (0, 0, w, STRIP),
        "bottom": (0, h - STRIP, w, h),
        "left": (0, STRIP, STRIP, h - STRIP),
        "right": (w - STRIP, STRIP, w, h - STRIP),
    }.items():
        save(down[y0:y1, x0:x1], out / f"{name}-{side}.webp")

    reach = string.look.reach
    side = 2 * reach
    across = math.ceil(math.sqrt(len(picked)))
    sheet = np.zeros((math.ceil(len(picked) / across) * side, across * side, 4), np.float32)
    y, x = np.mgrid[0:side, 0:side] - reach + 0.5
    round_off = np.clip((reach - np.hypot(x, y)) / (reach * 0.35), 0, 1)[..., None]
    places = []
    for k, i in enumerate(picked):
        cx, cy = round(string.bulbs[i]["x"]), round(string.bulbs[i]["y"])
        box = (max(0, cx - reach), max(0, cy - reach), min(w, cx + reach), min(h, cy + reach))
        x0, y0, x1, y1 = box
        base = down[y0:y1, x0:x1]
        lit = string.draw(string.colours(name, set(picked) - {i}), box)
        sx, sy = x0 - cx + reach, y0 - cy + reach
        part = np.s_[sy : sy + y1 - y0, sx : sx + x1 - x0]
        cell = np.zeros((side, side, 4), np.float32)
        cell[part] = over(lit, base) * round_off[part]
        row, col = divmod(k, across)
        sheet[row * side : (row + 1) * side, col * side : (col + 1) * side] = cell
        places.append([cx, cy])
    save(sheet, out / f"{name}-bulbs.webp")
    string.mirror(string.colours(name, set())).save(
        out / f"{name}-mirror.webp", quality=90, method=6
    )
    return places


if __name__ == "__main__":
    source, target = Path(sys.argv[1]), Path(sys.argv[2])
    target.mkdir(parents=True, exist_ok=True)
    twinklers = {
        name: {"size": 2 * look.reach, "at": make(name, source, target)}
        for name, look in LOOKS.items()
    }
    (target / "twinklers.json").write_text(json.dumps(twinklers) + "\n")

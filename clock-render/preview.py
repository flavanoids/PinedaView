#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Look at prepared photos before they're on the wall: a sheet per dozen,
each photo at the start and the end of its camera move.

    preview.py LAYERS_DIR OUT_DIR [--flagged] [--only KEY ...] [--glass liquid]
"""

from __future__ import annotations

import argparse
import asyncio
import base64
import io
import json
from pathlib import Path

from PIL import Image, ImageDraw
from studio import Studio, meta_for

SPEC = {
    "width": 1920, "height": 1200, "family": "Jost", "weight": 800, "size": 384,
    "spacing": -15.4, "line_height": 326.4, "top": 48, "fx": 0, "fy": 0, "glass": "liquid",
    "opacity": 0.95, "tint": None, "depth": True, "transition": "swipe",
}  # fmt: skip


async def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("layers", type=Path)
    p.add_argument("out", type=Path)
    p.add_argument("--flagged", action="store_true")
    p.add_argument("--only", nargs="*")
    p.add_argument("--glass", default="liquid")
    p.add_argument("--time", default="10:28")
    p.add_argument("--photos", type=Path, help="pineda-web's photos: their tints and faces")
    o = p.parse_args()
    metas = [
        json.loads(f.read_text()) | {"key": f.parent.name}
        for f in sorted(o.layers.glob("*/meta.json"))
    ]
    if o.only:
        metas = [m for m in metas if m["key"] in o.only]
    if o.flagged:
        metas = [m for m in metas if m["notes"]]
    known = json.loads((o.photos / ".cache" / "metadata.json").read_text()) if o.photos else {}
    o.out.mkdir(parents=True, exist_ok=True)
    w, h, per = 640, 400, 12
    async with Studio(o.layers) as st:
        print(await st.open(SPEC | {"glass": o.glass}))
        for s in range(0, len(metas), per):
            part = metas[s : s + per]
            sheet = Image.new("RGB", (w * 4, (h + 18) * ((len(part) + 1) // 2)))
            pen = ImageDraw.Draw(sheet)
            for i, m in enumerate(part):
                turn = {
                    "meta": meta_for(o.layers, m["key"], known.get(m["name"], {})),
                    "at": 1000.0,
                    "dir": 1 if i % 2 else -1,
                }
                r = await st.stills(
                    {
                        "start": 1001,
                        "seconds": 11,
                        "fps": 40,
                        "was": o.time,
                        "now": o.time,
                        "hold": 12,
                        "turns": [turn],
                    },
                    [0, 10.5],
                )
                x, y = (i % 2) * 2 * w, i // 2 * (h + 18)
                for j, shot in enumerate(r["shots"]):
                    im = Image.open(io.BytesIO(base64.b64decode(shot.split(",")[1])))
                    sheet.paste(im.resize((w, h)), (x + j * w, y))
                a = r["about"][0]
                pen.text(
                    (x + 4, y + h + 2),
                    f"{m['name'][:28]}  move {m['move']}  fold {m['fold']}/{m['sigma']}"
                    f"  {'behind' if a['tucked'] else 'front'}  {', '.join(m['notes'])}",
                    fill="white",
                )
            f = o.out / f"sheet-{s // per + 1:02}.jpg"
            sheet.save(f, quality=88)
            print(f, flush=True)
        print("errors", st.errors)


asyncio.run(main())

#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Give a clock font figures that are all as wide as each other.

    scripts/dev/tabular-figures.py <in> <out.woff2> <new name>

The Photo Clock bakes each minute's glass ahead of time, which only works
when the next minute stands exactly where this one does: with proportional
figures every turn moves them all and is baked on the spot. The new name is
because a changed font may not go by its reserved one (SIL OFL, clause 3).
Needs fonttools and brotli.
"""

from __future__ import annotations

import sys

from fontTools.pens.boundsPen import BoundsPen
from fontTools.ttLib import TTFont


def main() -> None:
    src, out, name = sys.argv[1:4]
    font = TTFont(src)
    cmap = font.getBestCmap()
    glyphs = font.getGlyphSet()
    metrics = font["hmtx"].metrics
    figures = [cmap[ord(d)] for d in "0123456789"]
    width = max(metrics[g][0] for g in figures)
    for g in figures:
        pen = BoundsPen(glyphs)
        glyphs[g].draw(pen)
        left, _, right, _ = pen.bounds
        glyph = font["glyf"][g]
        move = round((width - (right - left)) / 2 - left)
        glyph.coordinates.translate((move, 0))
        glyph.recalcBounds(font["glyf"])
        metrics[g] = (width, glyph.xMin)
    # Kerning and alternates would move or change them again.
    for table in ("GPOS", "GSUB", "GDEF"):
        if table in font:
            del font[table]
    names = font["name"]
    for record in list(names.names):
        if record.nameID in (1, 4, 16):
            names.setName(name, record.nameID, record.platformID, record.platEncID, record.langID)
        elif record.nameID in (3, 6):
            names.setName(
                name.replace(" ", ""),
                record.nameID,
                record.platformID,
                record.platEncID,
                record.langID,
            )
        elif record.nameID in (7, 17, 18):
            names.removeNames(nameID=record.nameID)
    font.flavor = "woff2"
    font.save(out)


main()

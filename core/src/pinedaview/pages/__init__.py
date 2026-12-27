# SPDX-License-Identifier: Apache-2.0
"""Self-contained pages: plain HTML, CSS and JS files, served as one response.

The phone menu, the photo upload page and the pairing page load at once on a
guest's phone with no SPA build behind them, so each is one HTML response.
They are edited as real files here: ``<name>.html`` names its stylesheet and
script with ``<style data-inline="<file>"></style>`` and
``<script data-inline="<file>"></script>``, and :func:`page` puts the files'
text in their place. A first line carrying the SPDX licence tag is left out.
"""

from __future__ import annotations

import re
from functools import cache
from importlib import resources

_INLINE = re.compile(r'<(style|script) data-inline="([\w.-]+)"></\1>')
_SPDX = "SPDX-License-Identifier:"


def _source(name: str) -> str:
    """A file's text without its SPDX line."""
    text = resources.files(__package__).joinpath(name).read_text(encoding="utf-8")
    first, _, rest = text.partition("\n")
    return rest if _SPDX in first else text


@cache
def page(name: str) -> str:
    """The page ``<name>.html`` with its inline styles and scripts filled in.

    Args:
        name: The page's file name without ``.html``.

    Returns:
        The whole page, as served.
    """
    return _INLINE.sub(lambda m: f"<{m[1]}>\n{_source(m[2])}</{m[1]}>", _source(f"{name}.html"))

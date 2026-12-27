# SPDX-License-Identifier: Apache-2.0
"""The page a browser sees before it's connected to the screen (``/pair``).

Self-contained like :mod:`pinedaview.menu_page`, and dressed like it: the
menu's ink and stage, Fraunces for the headings and the code. The six boxes
are set in the same face as the code on the display, so what's typed looks
like what's on the wall. See :mod:`pinedaview.pairing` for how it works.

The page itself is ``pages/pair.html``, ``.css`` and ``.js`` (see
:mod:`pinedaview.pages`).
"""

from __future__ import annotations

from pinedaview.pages import page

PAIR_HTML = page("pair")

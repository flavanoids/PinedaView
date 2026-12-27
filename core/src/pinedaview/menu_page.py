# SPDX-License-Identifier: Apache-2.0
"""The phone menu: everything a phone can change about the display.

Served at ``/menu`` — what the photo card's QR code points at. There is one
display (DECISIONS 0047), so the menu opens straight on it; an old QR code's
``?screen=`` is dropped. A home page — a live miniature of the screen,
quick timer/alarms/clock-only buttons and four ways in — and, picked by the
URL hash, a page each for Alarms (alarms and reminders, kept by Antigua, see
:mod:`pinedaview.alarms`), Recipes (Antigua's favorites and history, see
:mod:`pinedaview.recipes`), Themes, Add photos (same public upload as
``/upload``), Settings (cards, night clock, overnight dimming) and Device (health and
restarts behind the ``[control] pin``). Pages slide in and out; Back pops
history so the phone's own back gesture agrees.

The page wears the screen's current theme — stage, ink and card colours come
from ``/api/themes`` — so picking a theme re-dyes the phone too. Headings are
set in Fraunces, the clock's typeface, served from the SPA build at
``/menu/fraunces.woff2``.

Deliberately not part of the SPA, same reasoning as
:mod:`pinedaview.upload_page`: self-contained, no build step, loads at once on
a guest's phone. Interface size and accessibility live in each screen's
``localStorage`` (see ``web/src/lib/display.svelte.ts``), so they'd do nothing
set from here and are left out.

The page itself is ``pages/menu.html``, ``.css`` and ``.js`` (see
:mod:`pinedaview.pages`).
"""

from __future__ import annotations

from pinedaview.pages import page

MENU_HTML = page("menu")

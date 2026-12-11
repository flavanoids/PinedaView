# SPDX-License-Identifier: Apache-2.0
"""The standalone "scan to add photos" page.

Served at ``/upload`` for anyone on the LAN who scans the QR shown on the
photo card. Deliberately *not* part of the SPA: it is a single self-contained
HTML document so it stays tiny, loads instantly on an old phone, and works
before setup is complete. Uploads go to the public ``POST /api/photos``.

The page itself is ``pages/upload.html``, ``.css`` and ``.js`` (see
:mod:`pinedaview.pages`).
"""

from __future__ import annotations

from pinedaview.pages import page

UPLOAD_HTML = page("upload")

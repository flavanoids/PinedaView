# SPDX-License-Identifier: Apache-2.0
"""The standalone pages (menu, upload, settings, status) and their icons and fonts."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import TYPE_CHECKING

from fastapi import (
    APIRouter,
    HTTPException,
    Request,
    Response,
)
from fastapi.responses import (
    FileResponse,
    HTMLResponse,
    JSONResponse,
)

from pinedaview.menu_page import MENU_HTML
from pinedaview.observability import render_status_page
from pinedaview.routes.deps import RuntimeDep
from pinedaview.themes import (
    FONTS,
)
from pinedaview.upload_page import UPLOAD_HTML
from pinedaview.webroot import webroot_dir

if TYPE_CHECKING:
    from pinedaview.pairing import Pairing
    from pinedaview.standby import Standby

logger = logging.getLogger(__name__)

router = APIRouter()


@router.get("/status", response_class=HTMLResponse, include_in_schema=False)
async def status_page(runtime: RuntimeDep) -> str:
    """The status page."""
    return await render_status_page(runtime)


@router.get("/upload", response_class=HTMLResponse, include_in_schema=False)
async def upload_page() -> str:
    """The page for adding photos from a phone."""
    # The "scan to add photos" page for anyone on the LAN. Uploads land on
    # the public POST /api/photos (see _write_auth exemption).
    return UPLOAD_HTML


@router.get("/menu", response_class=HTMLResponse, include_in_schema=False)
async def menu_page() -> str:
    """The phone menu."""
    # What the photo card's QR code points at: everything a phone can
    # change about the display.
    return MENU_HTML


@router.get("/api/menu-url", include_in_schema=False)
async def menu_url(request: Request, runtime: RuntimeDep) -> dict[str, str]:
    """The address the menu's QR code should carry."""
    # A standby names the primary while it's up (see pinedaview.standby).
    standby: Standby | None = getattr(request.app.state, "standby", None)
    # With pairing on, the QR carries the day's ticket: scanning it is
    # what lets a phone in (pinedaview.pairing).
    gate: Pairing | None = getattr(request.app.state, "pairing", None)
    page = f"join/{gate.ticket()}" if gate is not None else "menu"
    if standby is not None and await standby.primary_up():
        return {"url": f"{standby.primary}/{page}"}
    if public := runtime.settings.api.public_url:
        return {"url": f"{public.rstrip('/')}/{page}"}
    # The kiosk loads the dashboard through its local failover proxy
    # (127.0.0.1:8090), so its own origin is useless in a QR code. The
    # socket this request arrived on is this server's LAN address.
    server = request.scope.get("server")
    if server and server[0] not in ("127.0.0.1", "::1"):
        host = f"[{server[0]}]" if ":" in server[0] else server[0]
        return {"url": f"http://{host}:{server[1]}/{page}"}
    return {"url": f"{request.base_url}{page}"}


@router.get("/menu/fraunces.woff2", include_in_schema=False)
async def menu_font() -> FileResponse:
    """The clock's typeface, for the menu."""
    # The clock's typeface, for the menu's headings.
    return await menu_specimen_font("fraunces")


@router.get("/menu/fonts/{font_id}.woff2", include_in_schema=False)
async def menu_specimen_font(font_id: str) -> FileResponse:
    """A font for the menu's font picker."""
    # The menu's font picker draws each name in its own face. The SPA
    # build content-hashes filenames, so find whichever one shipped.
    stem = FONTS.get(font_id)
    if stem is None:
        raise HTTPException(status_code=404, detail="unknown font")
    # Aileron ships as static .otf; the menu specimen only needs regular.
    pattern = "Aileron-Regular-*.otf" if stem == "Aileron" else f"{stem}-*.woff2"
    found = sorted(f for f in (webroot_dir() / "assets").glob(pattern) if "Italic" not in f.name)
    if not found:
        raise HTTPException(status_code=404, detail="no bundled font")
    font = found[-1]
    return FileResponse(font, media_type=f"font/{font.suffix.lstrip('.')}")


@router.get("/settings", include_in_schema=False)
async def settings_page() -> Response:
    """The old settings page: redirects to the menu."""
    # The old standalone theme page, folded into the menu.
    return Response(status_code=307, headers={"Location": "/menu#themes"})


@router.get("/apple-touch-icon.png", include_in_schema=False)
@router.get("/apple-touch-icon-precomposed.png", include_in_schema=False)
def apple_touch_icon() -> FileResponse:
    """The home-screen icon."""
    candidates = [
        webroot_dir() / "apple-touch-icon.png",
        Path(__file__).resolve().parents[4] / "web" / "public" / "apple-touch-icon.png",
    ]
    for candidate in candidates:
        if candidate.is_file():
            return FileResponse(candidate, media_type="image/png")
    raise HTTPException(status_code=404, detail="apple touch icon not found")


@router.get("/manifest.json", include_in_schema=False)
async def pwa_manifest() -> Response:
    """The web app manifest, so the menu can be added to a home screen."""
    data = {
        "name": "Pineda Display",
        "short_name": "Display",
        "start_url": "/menu",
        "display": "standalone",
        "background_color": "#000000",
        "theme_color": "#000000",
        "icons": [
            {"src": "/apple-touch-icon.png", "sizes": "180x180", "type": "image/png"},
        ],
    }
    return JSONResponse(data)

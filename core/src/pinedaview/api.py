# SPDX-License-Identifier: Apache-2.0
"""The HTTP + SSE API.

Everything a client needs: the per-device view model, a live stream of it, and
the handful of writes a remote makes (config, theme, playback, timers, pairing).
The pydantic models here and in :mod:`pinedaview.view` are the frozen v0 wire
contract — see ``docs/DECISIONS.md`` 0009.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
from http import HTTPStatus
from typing import TYPE_CHECKING
from uuid import uuid4

from fastapi import FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import (
    RedirectResponse,
)
from starlette.datastructures import MutableHeaders

from pinedaview import connect, pairing
from pinedaview.config import load_settings
from pinedaview.logging_config import request_id
from pinedaview.mcp_server import build_mcp, mcp_app
from pinedaview.pairing import Pairing, PairingMiddleware
from pinedaview.routes import ROUTERS
from pinedaview.routes.deps import broadcast_view_change, now_showing_view
from pinedaview.runtime import Runtime, build_runtime
from pinedaview.standby import PAGES as STANDBY_PAGES
from pinedaview.standby import Standby, is_saving_write
from pinedaview.themes import (
    load_file_themes,
    set_custom_themes,
    set_file_themes,
)
from pinedaview.updates import (
    watch_update_status,
)
from pinedaview.view import PROTOCOL_VERSION
from pinedaview.webroot import mount_web

if TYPE_CHECKING:
    from collections.abc import AsyncIterator

    from starlette.types import ASGIApp, Message, Receive, Scope, Send

logger = logging.getLogger(__name__)


"""A local wall-clock time, "07:30"."""


"""A time, or "" to clear it."""


"""``#rrggbb``, or "" to clear it."""


"""What a screen shows, as the phone menu's Screens page offers it."""


"""The key every screen report is filed under: there is one display."""


async def _retire_cards(runtime: Runtime) -> None:
    """Move saved stacks off cards that have been retired."""
    if "phrase" in runtime.settings.disabled_cards:
        # Retired: the traffic cams take its slot (config.disabled_cards).
        moved = await runtime.devices.retire_card("phrase", "traffic", "affirmation")
        if moved:
            logger.info("phrase card retired: traffic cams moved into %d stack(s)", moved)
    if "moon-climate" in runtime.settings.disabled_cards:
        # Retired: the home cameras take its slot (config.disabled_cards).
        moved = await runtime.devices.retire_card("moon-climate", "home-cams", "photo")
        if moved:
            logger.info("moon-climate card retired: home cams moved into %d stack(s)", moved)
    # Retired for good: the news card took its place.
    moved = await runtime.devices.retire_card("did-you-know", "news", "now-playing")
    if moved:
        logger.info("did-you-know card retired: news moved into %d stack(s)", moved)


def create_app(runtime: Runtime | None = None) -> FastAPI:
    """Build the API app around a runtime (the configured one by default)."""
    runtime = runtime or build_runtime(load_settings())

    @contextlib.asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        await runtime.devices.init(runtime.settings.control.screen)
        set_file_themes(load_file_themes(runtime.settings.themes_dir))
        set_custom_themes(await runtime.devices.custom_themes())
        await _retire_cards(runtime)
        logger.info("the display is %s", runtime.devices.display_id)
        if runtime.mqtt is not None:
            await runtime.mqtt.start()
            runtime.resolve_cards()
        tasks = [
            asyncio.create_task(runtime.scheduler.run(), name="scheduler"),
            asyncio.create_task(runtime.timers.run(), name="timers"),
            asyncio.create_task(runtime.takeover.run(), name="takeover"),
            asyncio.create_task(runtime.cameras.run(), name="cameras"),
            asyncio.create_task(runtime.sun.run(), name="sun"),
            asyncio.create_task(runtime.glance.run(), name="glance"),
            asyncio.create_task(runtime.music_videos.run(), name="music-videos"),
            asyncio.create_task(
                watch_update_status(runtime.settings, runtime.broadcaster.publish),
                name="update-status",
            ),
            # One-off: display copies for photos added before they existed.
            asyncio.create_task(
                asyncio.to_thread(runtime.photos.backfill_display), name="photo-backfill"
            ),
            asyncio.create_task(
                asyncio.to_thread(runtime.photos.backfill_subjects), name="photo-subject-backfill"
            ),
            asyncio.create_task(
                asyncio.to_thread(runtime.photos.backfill_colours), name="photo-colour-backfill"
            ),
            asyncio.create_task(
                asyncio.to_thread(runtime.photos.backfill_aspects), name="photo-aspect-backfill"
            ),
            asyncio.create_task(
                asyncio.to_thread(runtime.photos.backfill_faces), name="photo-face-backfill"
            ),
        ]
        try:
            async with contextlib.AsyncExitStack() as stack:
                if (mcp := getattr(_app.state, "mcp", None)) is not None:
                    await stack.enter_async_context(mcp.session_manager.run())
                yield
        finally:
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
            await runtime.cameras.stop()
            if runtime.mqtt is not None:
                await runtime.mqtt.stop()

    app = FastAPI(title="PinedaView", version=PROTOCOL_VERSION, lifespan=lifespan)
    app.state.runtime = runtime
    app.add_middleware(
        CORSMiddleware,
        allow_origins=runtime.settings.api.cors_origins,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    _install_middleware(app, runtime)
    if runtime.settings.standby.primary:
        _install_standby(app, runtime, runtime.settings.standby.primary)
    for router in ROUTERS:
        app.include_router(router)
    app.include_router(connect.router)
    app.include_router(pairing.router)
    if runtime.settings.mcp.enabled:
        _mount_mcp(app, runtime)
    mount_web(app)
    return app


# The admin surface: config, secrets, playback control, setup, and the
# display's settings. The public surface (view, stream, health, metrics, themes, photos,
# the card list) stays open so any screen on the LAN just works.
_ADMIN_PREFIXES = (
    "/api/config",
    "/api/secrets",
    "/api/control",
    "/api/setup",
    "/api/display",
    "/api/profiles",
    "/api/devices",
    "/api/themes/custom",
    "/api/connect",
)


def _is_public_write(request_or_method: Request | str, path: str | None = None) -> bool:
    """Whether a write is public: open even when a write token is set.

    Guest photo drop-off: ``POST /api/photos`` stays open, so anyone on the LAN
    can scan the card's QR and add a photo. Editing and deleting photos still
    needs the token. The screens' own now-showing reports stay open for the
    same reason: the kiosk has no token.
    """
    if isinstance(request_or_method, str):
        method = request_or_method
        p = path or ""
    else:
        method = request_or_method.method
        p = request_or_method.url.path
    return method == "POST" and p.rstrip("/") in (
        "/api/photos",
        "/api/now-showing",  # the kiosk's cards report what they show; they hold no token
        "/api/now-showing/look",
        "/api/now-showing/motion",
        "/api/display/awake",  # a screen's dashboard is up; only paces the feeds
    )


def _is_admin_path(path: str) -> bool:
    if path.rstrip("/").endswith("/settings"):
        return True  # /api/cards/{id}/settings
    return path.startswith(_ADMIN_PREFIXES)


class CorrelationIdMiddleware:
    """Stamp every request and response with an X-Request-ID.

    Plain ASGI rather than BaseHTTPMiddleware, which breaks streaming and
    client disconnects.
    """

    def __init__(self, app: ASGIApp) -> None:
        """Wrap the app."""
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        """Stamp the request and its response with an X-Request-ID."""
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        rid = ""
        for name, value in scope.get("headers", []):
            if name.lower() == b"x-request-id":
                rid = value.decode("latin1")
                break
        if not rid:
            rid = uuid4().hex[:12]

        token = request_id.set(rid)

        async def send_with_rid(message: Message) -> None:
            if message["type"] == "http.response.start":
                headers = MutableHeaders(scope=message)
                headers["x-request-id"] = rid
            await send(message)

        try:
            await self.app(scope, receive, send_with_rid)
        finally:
            request_id.reset(token)


class AuthMiddleware:
    """The optional API tokens: writes need the write token, admin paths the admin token."""

    def __init__(
        self,
        app: ASGIApp,
        write_token: str | None = None,
        admin_token: str | None = None,
    ) -> None:
        """Wrap the app with the tokens to check (None: not checked)."""
        self.app = app
        self.write_token = write_token
        self.admin_token = admin_token

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        """Answer 401 to a request without the token it needs; pass the rest on."""
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        method = scope.get("method", "")
        path = scope.get("path", "")
        auth_header = ""
        for name, value in scope.get("headers", []):
            if name.lower() == b"authorization":
                auth_header = value.decode("latin1")
                break

        if (
            self.write_token
            and method in ("POST", "PUT", "PATCH", "DELETE")
            and not _is_public_write(method, path)
            and auth_header.removeprefix("Bearer ").strip() != self.write_token
        ):
            resp = Response(
                status_code=401,
                content='{"detail":"write token required"}',
                media_type="application/json",
            )
            await resp(scope, receive, send)
            return

        if (
            self.admin_token
            and _is_admin_path(path)
            and auth_header.removeprefix("Bearer ").strip() != self.admin_token
        ):
            resp = Response(
                status_code=401,
                content='{"detail":"admin token required"}',
                media_type="application/json",
            )
            await resp(scope, receive, send)
            return

        await self.app(scope, receive, send)


class StandbyMiddleware:
    """On a standby: send phones to the primary's pages while it is up, and note saved changes."""

    def __init__(self, app: ASGIApp, standby: Standby) -> None:
        """Wrap the app with the standby's link to the primary."""
        self.app = app
        self.standby = standby

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        """Redirect a page to the primary while it is up; note a successful save."""
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        method = scope.get("method", "")
        path = scope.get("path", "")
        if method == "GET" and path in STANDBY_PAGES and await self.standby.primary_up():
            query = scope.get("query_string", b"").decode("latin1")
            query_str = f"?{query}" if query else ""
            resp = RedirectResponse(f"{self.standby.primary}{path}{query_str}", status_code=307)
            await resp(scope, receive, send)
            return

        status_code = 200

        async def send_wrapper(message: Message) -> None:
            nonlocal status_code
            if message["type"] == "http.response.start":
                status_code = message.get("status", 200)
            await send(message)

        await self.app(scope, receive, send_wrapper)

        if is_saving_write(method, path) and status_code < HTTPStatus.BAD_REQUEST:
            self.standby.mark_changed()


def _install_middleware(app: FastAPI, runtime: Runtime) -> None:
    write_token = runtime.settings.api.write_token
    admin_token = runtime.settings.api.admin_token
    if write_token or admin_token:
        app.add_middleware(AuthMiddleware, write_token=write_token, admin_token=admin_token)
    if runtime.settings.api.pairing:
        gate = Pairing.open(runtime.settings.state_dir, runtime.settings.api.trusted_networks)
        app.state.pairing = gate
        public = runtime.settings.api.public_url
        https_url = public if public and public.startswith("https://") else None
        app.add_middleware(PairingMiddleware, gate=gate, https_url=https_url)
    app.add_middleware(CorrelationIdMiddleware)


def _mount_mcp(app: FastAPI, runtime: Runtime) -> None:
    # The display as an MCP server for Antigua (docs/MCP.md); token-only.
    def saved(reason: str) -> None:
        broadcast_view_change(runtime, reason)
        if (standby := getattr(app.state, "standby", None)) is not None:
            standby.mark_changed()

    app.state.mcp = build_mcp(
        runtime,
        runtime.cameras,
        now_showing_view,
        saved,
        lambda: getattr(app.state, "pairing", None),
    )
    app.mount("/mcp", mcp_app(app.state.mcp, runtime.settings.mcp))


def _install_standby(app: FastAPI, runtime: Runtime, primary: str) -> None:
    # This box is the backup (see pinedaview.standby): phones go to the
    # primary while it's up, and saving anything here flags it for the sync.
    standby = Standby(primary, runtime.settings.state_dir, lambda: runtime.http)
    app.state.standby = standby
    app.add_middleware(StandbyMiddleware, standby=standby)

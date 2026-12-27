# SPDX-License-Identifier: Apache-2.0
"""Browser pairing: only phones and computers that were connected once can
open anything (``[api] pairing = true``).

A browser on the LAN can't prove from its request that it's a person's
phone and not a smart plug — a User-Agent is just text. What a smart device
can't do is read the screen. So a browser gets in one of two ways, both of
which need someone looking at the display:

- the QR in the corner of the photos, which carries a link that changes
  every day (``/join/<ticket>``), or
- a code read off the screen: asking Antigua ("show the pairing code")
  puts six digits along the bottom of the display for 30 seconds, and
  Antigua says them out loud. They're typed on ``/pair``, which works for
  three minutes. When the phone is in, Antigua says so (MQTT
  ``antigua/display_paired``).

Either way the browser gets a long-lived, HttpOnly cookie. Only its SHA-256
is kept, in ``<state_dir>/browsers.json`` (which the standby sync copies).
The menu's Device page lists the paired browsers and removes them.

Loopback and ``[api] trusted_networks`` (the kiosk's WireGuard tunnel) skip
pairing; so do health checks and ``/mcp``, which has its own tokens.
"""

from __future__ import annotations

import hashlib
import hmac
import ipaddress
import json
import logging
import os
import re
import secrets
import time
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from urllib.parse import quote

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field
from starlette.datastructures import MutableHeaders
from starlette.responses import HTMLResponse, JSONResponse, RedirectResponse, Response
from starlette.types import ASGIApp, Message, Receive, Scope, Send

logger = logging.getLogger(__name__)

COOKIE = "pineda_browser"
COOKIE_MAX_AGE = 400 * 24 * 3600
"""400 days, the most a browser keeps a cookie; every visit renews it."""

CODE_TTL_S = 180.0
SHOW_FOR_S = 30.0
"""How long the code stays on the screen; it can be typed for CODE_TTL_S."""
PAIRED_TOPIC = "antigua/display_paired"
CODE_TRIES = 5
_NEW_CODE_EVERY_S = 10.0
_RELOAD_EVERY_S = 5.0
_FILENAME = "browsers.json"

PUBLIC_PATHS = frozenset(
    {
        "/pair",
        "/api/pair",
        "/api/health",
        "/manifest.json",
        "/favicon.ico",
        "/apple-touch-icon.png",
        "/apple-touch-icon-precomposed.png",
        "/menu/fraunces.woff2",
    }
)
PUBLIC_PREFIXES = ("/join/", "/mcp")


def describe(user_agent: str) -> str:
    """What a person would call this browser: "Safari on iPhone"."""
    ua = user_agent or ""
    if "iPhone" in ua:
        where = "iPhone"
    elif "iPad" in ua:
        where = "iPad"
    elif "Android" in ua:
        where = "Android phone" if "Mobile" in ua else "Android tablet"
    elif "CrOS" in ua:
        where = "Chromebook"
    elif "Windows" in ua:
        where = "Windows PC"
    elif "Macintosh" in ua:
        where = "Mac"
    elif "Linux" in ua:
        where = "Linux computer"
    else:
        return "Web browser"
    for needle, name in (
        ("SamsungBrowser", "Samsung Internet"),
        ("Edg", "Edge"),
        ("Firefox", "Firefox"),
        ("FxiOS", "Firefox"),
        ("CriOS", "Chrome"),
        ("Chrome", "Chrome"),
        ("Safari", "Safari"),
    ):
        if needle in ua:
            return f"{name} on {where}"
    return f"Browser on {where}"


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def _today() -> str:
    return datetime.now(UTC).date().isoformat()


@dataclass
class PairCode:
    code: str
    expires: float
    misses: int = 0

    def left_s(self) -> float:
        return max(0.0, self.expires - time.monotonic())


@dataclass
class Pairing:
    """The paired browsers, the code on the screen, and the QR's ticket."""

    path: Path
    trusted: list[ipaddress.IPv4Network | ipaddress.IPv6Network] = field(default_factory=list)
    _secret: str = ""
    _browsers: list[dict[str, Any]] = field(default_factory=list)
    _mtime: float = -1.0
    _checked: float = 0.0
    code: PairCode | None = None
    _code_made: float = -1e9
    _used_code: str | None = None

    @classmethod
    def open(cls, state_dir: Path, trusted_networks: list[str]) -> Pairing:
        nets = [ipaddress.ip_network(n, strict=False) for n in trusted_networks]
        gate = cls(path=state_dir / _FILENAME, trusted=nets)
        gate._load()
        if not gate._secret:
            gate._secret = secrets.token_hex(32)
            gate._save()
        return gate

    # ── storage ──────────────────────────────────────────────────────
    def _load(self) -> None:
        try:
            stat = self.path.stat()
            data = json.loads(self.path.read_text())
        except FileNotFoundError:
            return
        except (OSError, ValueError):
            logger.exception("pairing: can't read %s; keeping what's in memory", self.path)
            return
        self._mtime = stat.st_mtime
        self._secret = str(data.get("secret") or self._secret)
        self._browsers = [b for b in data.get("browsers", []) if isinstance(b, dict)]

    def _fresh(self) -> None:
        # The standby sync may swap the file underneath us.
        now = time.monotonic()
        if now - self._checked < _RELOAD_EVERY_S:
            return
        self._checked = now
        try:
            if self.path.stat().st_mtime != self._mtime:
                self._load()
        except FileNotFoundError:
            pass

    def _save(self) -> None:
        tmp = self.path.with_suffix(".tmp")
        body = json.dumps({"secret": self._secret, "browsers": self._browsers}, indent=1)
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w") as f:
            f.write(body)
        tmp.replace(self.path)
        self._mtime = self.path.stat().st_mtime

    # ── who's in ─────────────────────────────────────────────────────
    def is_trusted(self, host: str | None) -> bool:
        if not host:
            return False
        try:
            addr = ipaddress.ip_address(host)
        except ValueError:
            return False
        if addr.is_loopback:
            return True
        return any(addr in net for net in self.trusted)

    def find(self, token: str | None) -> dict[str, Any] | None:
        if not token:
            return None
        self._fresh()
        digest = _hash(token)
        for b in self._browsers:
            if hmac.compare_digest(str(b.get("hash", "")), digest):
                return b
        return None

    def seen(self, browser: dict[str, Any]) -> None:
        # Kept to the day so the file (and the standby sync) doesn't churn.
        today = _today()
        if browser.get("last_seen") != today:
            browser["last_seen"] = today
            self._save()

    def add(self, user_agent: str, how: str) -> str:
        token = secrets.token_urlsafe(32)
        today = _today()
        self._browsers.append(
            {
                "id": secrets.token_hex(6),
                "hash": _hash(token),
                "name": describe(user_agent),
                "how": how,
                "paired_at": today,
                "last_seen": today,
            }
        )
        self._save()
        return token

    def remove(self, browser_id: str) -> bool:
        kept = [b for b in self._browsers if b.get("id") != browser_id]
        if len(kept) == len(self._browsers):
            return False
        self._browsers = kept
        self._save()
        return True

    def listing(self, current: dict[str, Any] | None) -> list[dict[str, Any]]:
        self._fresh()
        rows = [
            {
                "id": b["id"],
                "name": b.get("name", "Web browser"),
                "paired_at": b.get("paired_at"),
                "last_seen": b.get("last_seen"),
                "this": current is not None and b.get("id") == current.get("id"),
            }
            for b in self._browsers
        ]
        rows.sort(key=lambda r: r["last_seen"] or "", reverse=True)
        return sorted(rows, key=lambda r: not r["this"])

    # ── the QR's daily ticket ────────────────────────────────────────
    def _ticket_for(self, day: int) -> str:
        mac = hmac.new(self._secret.encode(), f"join:{day}".encode(), hashlib.sha256)
        return mac.hexdigest()[:20]

    def ticket(self) -> str:
        return self._ticket_for(int(time.time() // 86400))

    def ticket_ok(self, ticket: str) -> bool:
        day = int(time.time() // 86400)
        return any(hmac.compare_digest(ticket, self._ticket_for(d)) for d in (day, day - 1))

    # ── the code on the screen ───────────────────────────────────────
    def show_code(self) -> PairCode | None:
        """The code to put on the screen: the one that's up, else a new one
        (at most every few seconds, so a script can't flood the screen)."""
        if self.code is not None and self.code.left_s() > 0:
            return self.code
        now = time.monotonic()
        if now - self._code_made < _NEW_CODE_EVERY_S:
            return None
        self._code_made = now
        self.code = PairCode(f"{secrets.randbelow(1_000_000):06d}", now + CODE_TTL_S)
        return self.code

    def try_code(self, given: str) -> str:
        """``ok``, ``wrong``, ``used`` (someone just paired with it) or
        ``expired`` (gone, timed out or out of tries)."""
        code = self.code
        if code is None or code.left_s() <= 0:
            if self._used_code is not None and hmac.compare_digest(given, self._used_code):
                return "used"
            self.code = None
            return "expired"
        if hmac.compare_digest(given, code.code):
            self._used_code = code.code
            self.code = None
            return "ok"
        code.misses += 1
        if code.misses >= CODE_TRIES:
            self.code = None
            return "expired"
        return "wrong"

    def tries_left(self) -> int:
        return CODE_TRIES - self.code.misses if self.code else 0


def cookie_header(token: str, secure: bool = False) -> str:
    flags = "; Secure" if secure else ""
    return f"{COOKIE}={token}; Max-Age={COOKIE_MAX_AGE}; Path=/; HttpOnly; SameSite=Lax{flags}"


def clear_cookie_header(secure: bool = False) -> str:
    flags = "; Secure" if secure else ""
    return f"{COOKIE}=; Max-Age=0; Path=/; HttpOnly; SameSite=Lax{flags}"


def _header(headers: list[tuple[bytes, bytes]], name: bytes) -> str | None:
    for key, value in headers:
        if key.lower() == name:
            return value.decode("latin1")
    return None


def is_https(scope: Scope) -> bool:
    """Whether the browser reached us over https. Behind the LAN proxy
    (Caddy) uvicorn already turns X-Forwarded-Proto into the scheme for
    loopback; a standby the proxy fails over to only sees the header. A
    forged header only marks a cookie Secure, which hurts nobody."""
    if scope.get("scheme") == "https":
        return True
    proto = _header(scope.get("headers", []), b"x-forwarded-proto")
    return proto is not None and proto.split(",")[0].strip() == "https"


_COOKIE_RE = re.compile(rf"(?:^|;\s*){COOKIE}=([A-Za-z0-9_\-]+)")


def token_from(headers: list[tuple[bytes, bytes]]) -> str | None:
    for name, value in headers:
        if name.lower() == b"cookie":
            m = _COOKIE_RE.search(value.decode("latin1"))
            if m:
                return m.group(1)
    return None


def _page_load(scope: Scope, path: str) -> bool:
    return scope.get("method", "") == "GET" and not path.startswith(("/api/", "/assets/"))


def is_public(path: str) -> bool:
    return path in PUBLIC_PATHS or path.startswith(PUBLIC_PREFIXES)


class PairingMiddleware:
    """Lets through loopback, trusted networks, public paths and paired
    browsers. Everyone else gets the pairing page (a page load) or a 401
    (anything else). A paired browser's cookie is renewed on page loads."""

    def __init__(self, app: ASGIApp, gate: Pairing, https_url: str | None = None) -> None:
        self.app = app
        self.gate = gate
        # With an https address for phones, plain-http page loads go there.
        self.https_url = https_url.rstrip("/") if https_url else None

    def _trusted(self, scope: Scope) -> bool:
        client = scope.get("client")
        host = client[0] if client else None
        if not self.gate.is_trusted(host):
            return False
        # Something on this box forwarding for someone else (a proxy that
        # uvicorn didn't unwrap) speaks for them, not for itself.
        headers = scope.get("headers", [])
        proxied = _header(headers, b"x-forwarded-for") or _header(headers, b"forwarded")
        return not (proxied and ipaddress.ip_address(host or "0.0.0.0").is_loopback)

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        path: str = scope.get("path", "")
        scope.setdefault("state", {})
        if self._trusted(scope):
            scope["state"]["pairing_trusted"] = True
            await self.app(scope, receive, send)
            return
        secure = is_https(scope)
        if self.https_url and not secure and _page_load(scope, path):
            query = scope.get("query_string", b"").decode("latin1")
            target = self.https_url + path + (f"?{query}" if query else "")
            await RedirectResponse(target, status_code=307)(scope, receive, send)
            return
        token = token_from(scope.get("headers", []))
        browser = self.gate.find(token)
        scope["state"]["browser"] = browser
        if browser is None and not is_public(path):
            await self._refuse(scope, receive, send, path)
            return
        if browser is None or token is None:
            await self.app(scope, receive, send)
            return

        self.gate.seen(browser)
        if not _page_load(scope, path):
            await self.app(scope, receive, send)
            return

        async def renewing(message: Message) -> None:
            if message["type"] == "http.response.start":
                MutableHeaders(scope=message).append("set-cookie", cookie_header(token, secure))
            await send(message)

        await self.app(scope, receive, renewing)

    @staticmethod
    async def _refuse(scope: Scope, receive: Receive, send: Send, path: str) -> None:
        if _page_load(scope, path):
            query = scope.get("query_string", b"").decode("latin1")
            target = path + (f"?{query}" if query else "")
            resp: Any = RedirectResponse(f"/pair?next={quote(target, safe='')}", status_code=303)
        else:
            resp = JSONResponse(
                {"detail": "Connect this browser to the screen first.", "pair": "/pair"},
                status_code=401,
            )
        await resp(scope, receive, send)


# ── routes ───────────────────────────────────────────────────────────────
router = APIRouter()


def _gate(request: Request) -> Pairing:
    gate: Pairing | None = getattr(request.app.state, "pairing", None)
    if gate is None:
        raise HTTPException(status_code=404, detail="pairing is off")
    return gate


def _let_in(request: Request) -> bool:
    state = request.scope.get("state", {})
    return bool(state.get("pairing_trusted") or state.get("browser"))


def _safe_next(target: str | None) -> str:
    # Only somewhere on this server: never "//elsewhere" or "https://…".
    if target and target.startswith("/") and not target.startswith(("//", "/\\")):
        return target
    return "/menu"


def _publish(request: Request, event: dict[str, Any]) -> None:
    request.app.state.runtime.broadcaster.publish({"type": "pair_code", **event})


def put_code_up(gate: Pairing, runtime: Any, show_for: float = SHOW_FOR_S) -> PairCode | None:
    """The code along the bottom of every screen for `show_for` seconds (the
    one that's up again, else a new one); None right after one was used."""
    code = gate.show_code()
    if code is not None:
        runtime.broadcaster.publish(
            {
                "type": "pair_code",
                "code": code.code,
                "expires_in": round(min(show_for, code.left_s())),
            }
        )
    return code


def _flag_standby(request: Request) -> None:
    if (standby := getattr(request.app.state, "standby", None)) is not None:
        standby.mark_changed()


def _signed_in(request: Request, target: str, token: str) -> Response:
    resp = RedirectResponse(target, status_code=303)
    resp.headers.append("set-cookie", cookie_header(token, is_https(request.scope)))
    return resp


@router.get("/pair", include_in_schema=False)
async def pair_page(request: Request, next: str | None = None) -> Response:
    from pinedaview.pair_page import PAIR_HTML

    _gate(request)
    if _let_in(request):
        return RedirectResponse(_safe_next(next), status_code=303)
    return HTMLResponse(PAIR_HTML, headers={"Cache-Control": "no-store"})


@router.get("/join/{ticket}", include_in_schema=False)
async def join(request: Request, ticket: str) -> Response:
    gate = _gate(request)
    if _let_in(request):
        return RedirectResponse("/menu", status_code=303)
    if not gate.ticket_ok(ticket):
        return RedirectResponse("/pair?old=1", status_code=303)
    token = gate.add(request.headers.get("user-agent", ""), "qr")
    _flag_standby(request)
    return _signed_in(request, "/menu", token)


@router.post("/api/pair/code", include_in_schema=False)
async def show_code(request: Request) -> dict[str, Any]:
    """For the kiosk and paired browsers only (Antigua uses the MCP tool
    ``pair_code_show``): a phone that isn't in can't put a code up."""
    gate = _gate(request)
    code = put_code_up(gate, request.app.state.runtime)
    if code is None:
        raise HTTPException(status_code=429, detail="A code was just shown. Try again in a moment.")
    return {"expires_in": round(code.left_s())}


class CodeBody(BaseModel):
    code: str = Field(pattern=r"^\d{6}$")


@router.post("/api/pair", include_in_schema=False)
async def pair(request: Request, body: CodeBody) -> Response:
    gate = _gate(request)
    result = gate.try_code(body.code)
    if result == "wrong":
        return JSONResponse({"result": "wrong", "tries_left": gate.tries_left()}, status_code=400)
    if result != "ok":
        if result == "expired":
            _publish(request, {"code": None})
        return JSONResponse({"result": result}, status_code=410)
    token = gate.add(request.headers.get("user-agent", ""), "code")
    name = describe(request.headers.get("user-agent", ""))
    _publish(request, {"code": None, "paired": name})
    if (mqtt := request.app.state.runtime.mqtt) is not None:
        mqtt.publish(PAIRED_TOPIC, {"name": name})
    _flag_standby(request)
    resp = JSONResponse({"result": "ok", "name": name})
    resp.headers.append("set-cookie", cookie_header(token, is_https(request.scope)))
    return resp


@router.get("/api/browsers")
async def list_browsers(request: Request) -> list[dict[str, Any]]:
    """The browsers that can open the menu, this one first."""
    gate = _gate(request)
    return gate.listing(request.scope.get("state", {}).get("browser"))


@router.delete("/api/browsers/{browser_id}", status_code=204)
async def remove_browser(request: Request, browser_id: str) -> Response:
    """Disconnect a browser; it needs a new code to get back in."""
    gate = _gate(request)
    current = request.scope.get("state", {}).get("browser")
    if not gate.remove(browser_id):
        raise HTTPException(status_code=404, detail="no such browser")
    resp = Response(status_code=204)
    if current is not None and current.get("id") == browser_id:
        resp.headers.append("set-cookie", clear_cookie_header(is_https(request.scope)))
    return resp

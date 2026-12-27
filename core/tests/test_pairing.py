# SPDX-License-Identifier: Apache-2.0
"""Browser pairing: only connected browsers (and the kiosk's tunnel) get in."""

from __future__ import annotations

import json
import stat
from collections.abc import AsyncIterator
from pathlib import Path

import httpx
import pytest
import pytest_asyncio
from asgi_lifespan import LifespanManager

from pinedaview.config import Settings, load_settings
from pinedaview.pairing import COOKIE, describe
from pinedaview.runtime import build_runtime

IPHONE = (
    "Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) AppleWebKit/605.1.15 "
    "(KHTML, like Gecko) Version/18.0 Mobile/15E148 Safari/604.1"
)


@pytest.fixture
def paired_settings(tmp_path: Path) -> Settings:
    return load_settings(
        overrides={
            "state_dir": tmp_path,
            "photos_dir": str(tmp_path / "photos"),
            "location": {"query": "Houston"},
            "api": {
                "db_path": str(tmp_path / "pineda.db"),
                "pairing": True,
                "trusted_networks": ["10.77.0.0/24"],
            },
            "config_file": str(tmp_path / "config.toml"),
        }
    )


@pytest_asyncio.fixture
async def app(paired_settings: Settings) -> AsyncIterator[object]:
    from pinedaview.api import create_app

    application = create_app(build_runtime(paired_settings, providers=[]))
    async with LifespanManager(application):
        yield application


def _client(app: object, host: str) -> httpx.AsyncClient:
    transport = httpx.ASGITransport(app=app, client=(host, 50000))  # type: ignore[arg-type]
    return httpx.AsyncClient(
        transport=transport, base_url="http://127.0.0.1:8090", headers={"user-agent": IPHONE}
    )


def _code_up(app: object) -> str:
    """What asking Antigua does (the MCP tool pair_code_show)."""
    from pinedaview.pairing import put_code_up

    code = put_code_up(app.state.pairing, app.state.runtime)  # type: ignore[attr-defined]
    assert code is not None
    return code.code


async def _pair(phone: httpx.AsyncClient) -> httpx.Response:
    code = _code_up(phone._transport.app)  # type: ignore[attr-defined]
    return await phone.post("/api/pair", json={"code": code})


async def test_a_stranger_gets_nothing(app: object) -> None:
    async with _client(app, "192.168.1.40") as plug:
        for path in ("/api/view", "/api/photos", "/api/config/backup", "/api/home-cams/x.jpg"):
            r = await plug.get(path)
            assert r.status_code == 401, path
        r = await plug.get("/menu")
        assert r.status_code == 303
        assert r.headers["location"] == "/pair?next=%2Fmenu"
        assert (await plug.post("/api/photos")).status_code == 401
        assert (await plug.get("/api/health")).status_code in (200, 503)
        assert (await plug.get("/pair")).status_code == 200


async def test_loopback_and_the_tunnel_skip_pairing(app: object) -> None:
    for host in ("127.0.0.1", "10.77.0.2"):
        async with _client(app, host) as kiosk:
            assert (await kiosk.get("/api/view")).status_code == 200, host


async def test_code_on_the_screen_pairs_a_phone(app: object) -> None:
    async with _client(app, "192.168.1.29") as phone:
        r = await _pair(phone)
        assert r.status_code == 200
        assert r.json()["name"] == "Safari on iPhone"
        cookie = r.headers["set-cookie"]
        assert "HttpOnly" in cookie and "SameSite=Lax" in cookie
        assert (await phone.get("/api/view")).status_code == 200
        menu = await phone.get("/menu")
        assert menu.status_code == 200
        assert COOKIE in menu.headers["set-cookie"]  # renewed on page loads
        # A paired browser landing on /pair goes straight on.
        r = await phone.get("/pair?next=%2Fmenu%23photos")
        assert r.status_code == 303 and r.headers["location"] == "/menu#photos"


async def test_wrong_codes_burn_the_code(app: object) -> None:
    async with _client(app, "192.168.1.29") as phone:
        real = _code_up(app)
        wrong = "000000" if real != "000000" else "111111"
        for left in (4, 3, 2, 1):
            r = await phone.post("/api/pair", json={"code": wrong})
            assert r.status_code == 400 and r.json()["tries_left"] == left
        assert (await phone.post("/api/pair", json={"code": wrong})).status_code == 410
        # Even the right one is gone now.
        assert (await phone.post("/api/pair", json={"code": real})).json()["result"] == "expired"


async def test_a_used_code_says_so(app: object) -> None:
    async with _client(app, "192.168.1.29") as phone, _client(app, "192.168.1.30") as other:
        code = _code_up(app)
        assert (await phone.post("/api/pair", json={"code": code})).status_code == 200
        r = await other.post("/api/pair", json={"code": code})
        assert r.status_code == 410 and r.json()["result"] == "used"


async def test_only_antigua_or_the_kiosk_puts_a_code_up(app: object) -> None:
    async with _client(app, "192.168.1.40") as plug:
        assert (await plug.post("/api/pair/code")).status_code == 401
    assert app.state.pairing.code is None  # type: ignore[attr-defined]
    async with _client(app, "127.0.0.1") as kiosk:
        first = await kiosk.post("/api/pair/code")
        again = await kiosk.post("/api/pair/code")  # the same code, still up
        assert first.status_code == again.status_code == 200
        app.state.pairing.code = None  # type: ignore[attr-defined]  # used up
        assert (await kiosk.post("/api/pair/code")).status_code == 429


async def test_the_code_is_on_screen_30s_and_pairing_tells_antigua(app: object) -> None:
    runtime = app.state.runtime  # type: ignore[attr-defined]
    events: list[dict[str, object]] = []
    runtime.broadcaster.publish = events.append

    class Mqtt:
        def __init__(self) -> None:
            self.sent: list[tuple[str, dict[str, str]]] = []

        def publish(self, topic: str, payload: dict[str, str]) -> bool:
            self.sent.append((topic, payload))
            return True

    runtime.mqtt = mqtt = Mqtt()
    try:
        async with _client(app, "192.168.1.29") as phone:
            assert (await _pair(phone)).status_code == 200
    finally:
        runtime.mqtt = None
    up = events[0]
    assert up["type"] == "pair_code" and up["expires_in"] == 30 and len(str(up["code"])) == 6
    assert events[-1] == {"type": "pair_code", "code": None, "paired": "Safari on iPhone"}
    assert mqtt.sent == [("antigua/display_paired", {"name": "Safari on iPhone"})]


async def test_qr_ticket_pairs_and_old_ones_dont(app: object) -> None:
    async with _client(app, "10.77.0.2") as kiosk:
        url = (await kiosk.get("/api/menu-url")).json()["url"]
    assert "/join/" in url
    path = url[url.index("/join/") :]
    async with _client(app, "192.168.1.29") as phone:
        r = await phone.get(path)
        assert r.status_code == 303 and r.headers["location"] == "/menu"
        assert COOKIE in r.headers["set-cookie"]
        assert (await phone.get("/api/photos")).status_code == 200
    async with _client(app, "192.168.1.31") as stranger:
        r = await stranger.get("/join/0123456789abcdef0123")
        assert r.headers["location"] == "/pair?old=1"
        assert COOKIE not in r.headers.get("set-cookie", "")


async def test_list_and_remove(app: object, paired_settings: Settings) -> None:
    async with _client(app, "192.168.1.29") as phone, _client(app, "192.168.1.30") as laptop:
        await _pair(phone)
        laptop.headers["user-agent"] = "Mozilla/5.0 (Windows NT 10.0) Chrome/130 Safari/537"
        laptop._transport.app.state.pairing._code_made = -1e9  # type: ignore[attr-defined]
        await _pair(laptop)
        rows = (await phone.get("/api/browsers")).json()
        assert rows[0]["name"] == "Safari on iPhone"
        assert rows[0]["this"] is True and rows[1]["this"] is False
        assert "hash" not in rows[0]
        r = await phone.delete(f"/api/browsers/{rows[1]['id']}")
        assert r.status_code == 204
        assert (await laptop.get("/api/view")).status_code == 401

    saved = paired_settings.state_dir / "browsers.json"
    assert stat.S_IMODE(saved.stat().st_mode) == 0o600
    data = json.loads(saved.read_text())
    assert len(data["browsers"]) == 1
    assert "token" not in json.dumps(data)


async def test_no_open_redirect(app: object) -> None:
    async with _client(app, "127.0.0.1") as kiosk:
        for bad in ("//evil.example", "https://evil.example", "/\\evil.example"):
            r = await kiosk.get("/pair", params={"next": bad})
            assert r.headers["location"] == "/menu", bad


async def test_qr_names_the_public_address(app: object) -> None:
    app.state.runtime.settings.api.public_url = "http://192.168.1.10:8090/"  # type: ignore[attr-defined]
    async with _client(app, "10.77.0.2") as kiosk:
        url = (await kiosk.get("/api/menu-url")).json()["url"]
    assert url.startswith("http://192.168.1.10:8090/join/")


def test_names_read_like_people_say_them() -> None:
    assert describe(IPHONE) == "Safari on iPhone"
    assert describe("Mozilla/5.0 (Linux; Android 15; Pixel 9) Chrome/131 Mobile Safari") == (
        "Chrome on Android phone"
    )
    assert describe("Mozilla/5.0 (Macintosh; Intel Mac OS X 14_0) Firefox/133.0") == (
        "Firefox on Mac"
    )
    assert describe("curl/8.5") == "Web browser"


async def test_pairing_off_changes_nothing(client: httpx.AsyncClient) -> None:
    assert (await client.get("/api/view")).status_code == 200
    assert (await client.get("/pair")).status_code == 404
    assert (await client.get("/api/menu-url")).json()["url"].endswith("/menu")


@pytest_asyncio.fixture
async def https_app(paired_settings: Settings) -> AsyncIterator[object]:
    from pinedaview.api import create_app

    paired_settings.api.public_url = "https://display.example.net"
    application = create_app(build_runtime(paired_settings, providers=[]))
    async with LifespanManager(application):
        yield application


async def test_plain_http_pages_move_to_https(https_app: object) -> None:
    async with _client(https_app, "192.168.1.29") as phone:
        r = await phone.get("/menu?x=1")
        assert r.status_code == 307
        assert r.headers["location"] == "https://display.example.net/menu?x=1"
        # The QR's ticket survives the hop.
        r = await phone.get("/join/abc")
        assert r.headers["location"] == "https://display.example.net/join/abc"
        # Calls aren't page loads: they get the usual answer.
        assert (await phone.get("/api/view")).status_code == 401
        assert (await phone.get("/api/health")).status_code in (200, 503)
    async with _client(https_app, "10.77.0.2") as kiosk:
        assert (await kiosk.get("/menu")).status_code == 200


async def test_https_cookies_are_secure(https_app: object) -> None:
    async with _client(https_app, "192.168.1.29") as phone:
        # As Caddy's failover to the standby delivers it: http, plus the header.
        phone.headers["x-forwarded-proto"] = "https"
        assert (await phone.get("/pair")).status_code == 200
        phone.base_url = httpx.URL("https://display.example.net")  # httpx keeps Secure to https
        r = await _pair(phone)
        assert "; Secure" in r.headers["set-cookie"]
        menu = await phone.get("/menu")
        assert menu.status_code == 200 and "; Secure" in menu.headers["set-cookie"]


async def test_a_proxy_on_loopback_isnt_trusted(app: object) -> None:
    async with _client(app, "127.0.0.1") as proxy:
        proxy.headers["x-forwarded-for"] = "192.168.1.40"
        assert (await proxy.get("/api/view")).status_code == 401

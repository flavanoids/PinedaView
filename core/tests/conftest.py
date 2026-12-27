# SPDX-License-Identifier: Apache-2.0
"""Shared fixtures and a fake provider context."""

from __future__ import annotations

import ipaddress
import json
import socket
from pathlib import Path
from typing import TYPE_CHECKING, Any

import httpx
import pytest
import pytest_asyncio
from asgi_lifespan import LifespanManager

from pinedaview.api import create_app
from pinedaview.config import Settings, load_settings
from pinedaview.providers.base import ProviderContext, ProviderError
from pinedaview.registry import Display, Registry
from pinedaview.runtime import Runtime, build_runtime
from pinedaview.stores import StoreRegistry

if TYPE_CHECKING:
    from collections.abc import AsyncIterator

    from pinedaview.secrets import SecretStore

FIXTURES = Path(__file__).parent / "fixtures"


_LOCAL_NAMES = frozenset({"localhost", "test", "testserver"})


def _is_local(host: str | bytes | None) -> bool:
    """Loopback, or the in-process test app's made-up host names."""
    if host is None:
        return True
    name = host.decode() if isinstance(host, bytes) else host
    if name in _LOCAL_NAMES:
        return True
    try:
        return ipaddress.ip_address(name).is_loopback
    except ValueError:
        return False


@pytest.fixture(autouse=True)
def _offline(monkeypatch: pytest.MonkeyPatch) -> None:
    """Tests never reach the internet: anything but loopback fails as if offline.

    httpx gets a ConnectError (what the code handles when the network is
    down); raw sockets and DNS get OSError. Local test servers still work.
    """
    real_async = httpx.AsyncHTTPTransport.handle_async_request
    real_sync = httpx.HTTPTransport.handle_request

    async def async_local_only(
        self: httpx.AsyncHTTPTransport, request: httpx.Request
    ) -> httpx.Response:
        if not _is_local(request.url.host):
            msg = "tests are offline"
            raise httpx.ConnectError(msg, request=request)
        return await real_async(self, request)

    def sync_local_only(self: httpx.HTTPTransport, request: httpx.Request) -> httpx.Response:
        if not _is_local(request.url.host):
            msg = "tests are offline"
            raise httpx.ConnectError(msg, request=request)
        return real_sync(self, request)

    real_connect = socket.socket.connect
    real_getaddrinfo = socket.getaddrinfo

    def connect_local_only(self: socket.socket, address: tuple[str, int] | str) -> None:
        if isinstance(address, tuple) and not _is_local(address[0]):
            msg = f"tests are offline: {address[0]}"
            raise OSError(msg)
        real_connect(self, address)

    def getaddrinfo_local_only(
        host: str | bytes | None, port: str | int | None, *args: int, **kwargs: int
    ) -> list[Any]:
        if not _is_local(host):
            msg = f"tests are offline: {host!r}"
            raise socket.gaierror(msg)
        return real_getaddrinfo(host, port, *args, **kwargs)

    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", async_local_only)
    monkeypatch.setattr(httpx.HTTPTransport, "handle_request", sync_local_only)
    monkeypatch.setattr(socket.socket, "connect", connect_local_only)
    monkeypatch.setattr(socket, "getaddrinfo", getaddrinfo_local_only)


@pytest.fixture(autouse=True)
def _no_host_config(monkeypatch: pytest.MonkeyPatch) -> None:
    """Keep a dev box's real /etc/pineda-web/config.toml out of the tests."""
    monkeypatch.delenv("PINEDA_CONFIG_FILE", raising=False)
    monkeypatch.setattr("pinedaview.config._SYSTEM_CONFIG", Path("/nonexistent/config.toml"))


def load_fixture(name: str) -> Any:
    return json.loads((FIXTURES / name).read_text())


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return load_settings(
        overrides={
            "state_dir": tmp_path,
            "photos_dir": str(tmp_path / "photos"),
            "location": {"query": "Houston"},
            "api": {"db_path": str(tmp_path / "pineda.db")},
            "config_file": str(tmp_path / "config.toml"),
        }
    )


@pytest_asyncio.fixture
async def runtime(settings: Settings) -> Runtime:
    # No live providers — tests seed stores by hand.
    return build_runtime(settings, providers=[])


@pytest_asyncio.fixture
async def client(runtime: Runtime) -> AsyncIterator[httpx.AsyncClient]:
    app = create_app(runtime)
    async with LifespanManager(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as http:
            yield http


class FakeContext(ProviderContext):
    """A ProviderContext whose HTTP is a queue of canned responses."""

    def __init__(
        self,
        settings: Settings,
        *,
        responses: list[Any] | None = None,
        stores: dict[str, Any] | None = None,
        card_settings: dict[str, dict[str, Any]] | None = None,
        secrets: SecretStore | None = None,
    ) -> None:
        super().__init__(settings, StoreRegistry(), card_settings=card_settings, secrets=secrets)
        self._responses = list(responses or [])
        self._stores = stores or {}
        self.requested_urls: list[str] = []

    def store_value(self, key: str) -> Any:
        return self._stores.get(key)

    async def fetch_json(
        self,
        url: str,
        *,
        headers: dict[str, str] | None = None,
        allow_hosts: list[str] | None = None,
    ) -> Any:
        self.requested_urls.append(url)
        if not self._responses:
            msg = "fake context: no more canned responses"
            raise ProviderError(msg)
        result = self._responses.pop(0)
        if isinstance(result, Exception):
            raise result
        return result


async def the_display(registry: Registry) -> Display:
    """The display, after the registry's init made it."""
    await registry.init()
    return await registry.display()


def display_of(*parts: Display) -> Display:
    """One display from several partial ones, each part's own settings over
    the ones before it."""
    data: dict[str, Any] = {}
    for part in parts:
        data.update(part.model_dump(exclude_unset=True))
    return Display.model_validate(data)

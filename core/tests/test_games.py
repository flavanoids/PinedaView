# SPDX-License-Identifier: Apache-2.0
"""Games on the kiosk (pinedaview.games): the library, the screen's REST
routes, the game takeover and Antigua's MCP tools."""

from __future__ import annotations

from collections.abc import AsyncIterator
from pathlib import Path

import httpx
import pytest
import pytest_asyncio
from asgi_lifespan import LifespanManager

from pinedaview.api import create_app
from pinedaview.config import GamesConfig, Settings, load_settings
from pinedaview.games import GameLibrary
from pinedaview.mcp_server import token_hash
from pinedaview.runtime import Runtime, build_runtime

from .test_mcp import TOKEN, call

ROM = b"NES\x1a" + bytes(16 + 16384)


@pytest.fixture
def roms(tmp_path: Path) -> Path:
    d = tmp_path / "roms"
    d.mkdir()
    (d / "Tetris Zero (Tetris Zero Mod).nes").write_bytes(ROM)
    (d / "Dr. Mario (USA).nes").write_bytes(ROM)
    (d / "notes.txt").write_text("not a rom")
    core = tmp_path / "core"
    core.mkdir()
    (core / "fceumm_libretro.js").write_text("// core")
    (core / "fceumm_libretro.wasm").write_bytes(b"\0asm")
    return d


@pytest.fixture
def settings(tmp_path: Path, roms: Path) -> Settings:
    return load_settings(
        overrides={
            "state_dir": tmp_path,
            "photos_dir": str(tmp_path / "photos"),
            "location": {"query": "Houston"},
            "api": {"db_path": str(tmp_path / "pineda.db")},
            "config_file": str(tmp_path / "config.toml"),
            "games": {"rom_dir": str(roms), "core_dir": str(tmp_path / "core")},
            "mcp": {
                "allowed_hosts": ["testserver"],
                "clients": {
                    "antigua": {
                        "token_sha256": token_hash(TOKEN),
                        "scopes": ["display:read", "display:write"],
                    }
                },
            },
        }
    )


@pytest_asyncio.fixture
async def runtime(settings: Settings) -> Runtime:
    return build_runtime(settings, providers=[])


@pytest_asyncio.fixture
async def client(runtime: Runtime) -> AsyncIterator[httpx.AsyncClient]:
    app = create_app(runtime)
    async with LifespanManager(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as c:
            yield c


def test_library_names_and_finds_games(roms: Path, tmp_path: Path) -> None:
    lib = GameLibrary(GamesConfig(rom_dir=roms), tmp_path)
    assert [(g.slug, g.name) for g in lib.all()] == [
        ("dr-mario", "Dr. Mario"),
        ("tetris-zero", "Tetris Zero"),
    ]
    found = lib.find
    assert (g := found("tetris")) is not None and g.slug == "tetris-zero"
    assert (g := found("the tetris game")) is not None and g.slug == "tetris-zero"
    assert (g := found("Tetras")) is not None and g.slug == "tetris-zero"  # STT spelling
    assert (g := found("doctor mario")) is None or g.slug == "dr-mario"
    assert (g := found("mario")) is not None and g.slug == "dr-mario"
    assert found("zelda") is None
    assert found("the game") is None  # two games: which one?
    renamed = GameLibrary(GamesConfig(rom_dir=roms, names={"Dr. Mario (USA).nes": "Doc"}), tmp_path)
    assert "doc" in [g.slug for g in renamed.all()]


def test_library_is_off_without_a_rom_dir(tmp_path: Path) -> None:
    lib = GameLibrary(GamesConfig(), tmp_path)
    assert not lib.enabled and lib.all() == [] and lib.find("tetris") is None


def test_state_paths_cannot_escape(roms: Path, tmp_path: Path) -> None:
    lib = GameLibrary(GamesConfig(rom_dir=roms), tmp_path)
    assert lib.read_state("../etc/passwd") is None
    with pytest.raises(KeyError):
        lib.write_state("../x", b"data")
    with pytest.raises(ValueError):
        lib.write_state("tetris-zero", b"")


async def test_screen_routes(client: httpx.AsyncClient) -> None:
    games = (await client.get("/api/games")).json()
    assert [g["slug"] for g in games] == ["dr-mario", "tetris-zero"]
    assert games[1]["saved_at"] is None

    rom = await client.get("/api/games/tetris-zero/rom")
    assert rom.status_code == 200 and rom.content == ROM
    assert (await client.get("/api/games/zelda/rom")).status_code == 404

    core = await client.get("/api/games/core/fceumm_libretro.wasm")
    assert core.status_code == 200 and core.headers["content-type"] == "application/wasm"
    assert (await client.get("/api/games/core/..%2Fpineda.db")).status_code == 404
    assert (await client.get("/api/games/core/other.js")).status_code == 404

    assert (await client.get("/api/games/tetris-zero/state")).status_code == 404
    put = await client.put("/api/games/tetris-zero/state", content=b"STATE1")
    assert put.status_code == 204
    got = await client.get("/api/games/tetris-zero/state")
    assert got.status_code == 200 and got.content == b"STATE1"
    assert (await client.get("/api/games")).json()[1]["saved_at"] is not None
    assert (await client.put("/api/games/zelda/state", content=b"x")).status_code == 404
    assert (await client.put("/api/games/tetris-zero/state", content=b"")).status_code == 413
    assert (await client.delete("/api/games/tetris-zero/state")).status_code == 204
    assert (await client.get("/api/games/tetris-zero/state")).status_code == 404


async def test_game_takeover_pauses_and_resumes(client: httpx.AsyncClient) -> None:
    card = {"kind": "game", "game": "tetris-zero", "title": "Tetris Zero"}
    shown = (await client.put("/api/takeover", json={"card": card, "seconds": 3600})).json()
    assert shown["card"]["paused"] is False
    paused = (await client.patch("/api/takeover", json={"paused": True})).json()
    assert paused["card"]["paused"] is True
    # A recipe's fields leave the pause alone, and a null doesn't clear it.
    kept = (await client.patch("/api/takeover", json={"current_step": 2, "paused": None})).json()
    assert kept["card"]["paused"] is True
    # The screen keeps a long game up.
    longer = (await client.patch("/api/takeover", json={"seconds": 3600})).json()
    assert longer["expires_at"] >= shown["expires_at"]
    bad = {"kind": "game", "game": "zelda", "title": "Zelda"}
    assert (await client.put("/api/takeover", json={"card": bad})).status_code == 422


async def test_mcp_play_pause_resume_exit(client: httpx.AsyncClient) -> None:
    listed = (await call(client, "games_list"))["structuredContent"]["result"]
    assert [g["name"] for g in listed] == ["Dr. Mario", "Tetris Zero"]

    played = (await call(client, "game_play", {"game": "tetris"}))["structuredContent"]
    assert played == {"game": "tetris-zero", "name": "Tetris Zero", "resumed": False}
    up = (await client.get("/api/takeover")).json()
    assert up["card"]["kind"] == "game" and up["card"]["paused"] is False

    paused = (await call(client, "game_control", {"action": "pause"}))["structuredContent"]
    assert paused["changed"] is True
    again = (await call(client, "game_control", {"action": "pause"}))["structuredContent"]
    assert again["changed"] is False
    # "Play Tetris" while it's up and paused goes on, without reloading it.
    shown_at = (await client.get("/api/takeover")).json()["shown_at"]
    await call(client, "game_play", {"game": "tetris"})
    now = (await client.get("/api/takeover")).json()
    assert now["shown_at"] == shown_at and now["card"]["paused"] is False

    await client.put("/api/games/tetris-zero/state", content=b"STATE")
    done = (await call(client, "game_control", {"action": "exit"}))["structuredContent"]
    assert done["action"] == "exit"
    assert (await client.get("/api/takeover")).json() is None
    resumed = (await call(client, "game_play", {"game": "Tetris Zero"}))["structuredContent"]
    assert resumed["resumed"] is True
    fresh = await call(client, "game_play", {"game": "tetris", "fresh": True})
    assert fresh["structuredContent"]["resumed"] is False
    assert (await client.get("/api/games/tetris-zero/state")).status_code == 404

    await client.delete("/api/takeover")
    none = await call(client, "game_control", {"action": "resume"})
    assert none["isError"] is True and none["structuredContent"]["error"] == "no_game"
    unknown = await call(client, "game_play", {"game": "zelda"})
    assert unknown["structuredContent"]["error"] == "unknown_game"
    assert unknown["structuredContent"]["games"] == ["Dr. Mario", "Tetris Zero"]

# SPDX-License-Identifier: Apache-2.0
"""The kiosk speaker's transport controls through Music Assistant.

The screen's game controller (web/src/lib/padControls) plays/pauses, skips
and turns the volume up and down with ``POST /api/media/{action}``. Only
music Music Assistant is playing on the kiosk's player can be controlled: a
phone AirPlaying straight to the speaker is the phone's, and pressing play
mustn't start the MA queue over it (``elsewhere``).

Configured by ``[music_videos] music_assistant_url`` / ``_player`` /
``_token_file``, the same Music Assistant the music videos ask what's next.
"""

from __future__ import annotations

import logging
from typing import Any, Literal

import httpx

logger = logging.getLogger(__name__)

Action = Literal["play_pause", "pause", "next", "previous", "volume_up", "volume_down"]
"""``pause`` only ever pauses (a game starting from the controller's menu)."""


class MediaError(Exception):
    """Why an action didn't happen: ``nothing`` (no MA queue to act on),
    ``elsewhere`` (something else is playing on the speaker), ``away`` (MA
    didn't answer)."""

    def __init__(self, code: Literal["nothing", "elsewhere", "away"]):
        super().__init__(code)
        self.code = code


class MediaControl:
    def __init__(
        self, url: str, player: str, token: str, http: httpx.AsyncClient | None = None
    ) -> None:
        self._url = url.rstrip("/") + "/api"
        self._player = player
        self._token = token
        self._http = http
        self._player_id: str | None = None

    async def _cmd(self, command: str, **args: Any) -> Any:
        http = self._http or httpx.AsyncClient(timeout=5)
        try:
            r = await http.post(
                self._url,
                json={"command": command, "args": args},
                headers={"Authorization": f"Bearer {self._token}"},
                timeout=5,
            )
            r.raise_for_status()
            return r.json() if r.content else None
        finally:
            if self._http is None:
                await http.aclose()

    async def _pid(self) -> str:
        if self._player_id is None:
            for p in await self._cmd("players/all") or []:
                if str(p.get("display_name") or p.get("name") or "").casefold() == (
                    self._player.casefold()
                ):
                    self._player_id = str(p.get("player_id"))
            if self._player_id is None:
                raise MediaError("away")
        return self._player_id

    async def act(self, action: Action, speaker_playing: bool) -> dict[str, Any]:
        """Do ``action``; what the speaker is doing after it.

        ``speaker_playing``: the AirPlay bridge hears music on the speaker,
        whoever sent it.
        """
        try:
            pid = await self._pid()
            queue = await self._cmd("player_queues/get", queue_id=pid) or {}
            state = str(queue.get("state") or "idle")
            has_item = bool(queue.get("current_item"))
            ours = state == "playing"
            if speaker_playing and not ours:
                raise MediaError("elsewhere")
            if action == "pause":
                if ours:
                    await self._cmd("player_queues/pause", queue_id=pid)
                    state = "paused"
            elif action in ("volume_up", "volume_down"):
                await self._cmd(f"players/cmd/{action}", player_id=pid)
            elif not has_item:
                raise MediaError("nothing")
            elif action == "play_pause":
                await self._cmd(f"player_queues/{'pause' if ours else 'resume'}", queue_id=pid)
                state = "paused" if ours else "playing"
            else:
                await self._cmd(f"player_queues/{action}", queue_id=pid)
            player = await self._cmd("players/get", player_id=pid) or {}
        except (httpx.HTTPError, ValueError) as exc:
            logger.info("media %s: Music Assistant didn't answer: %s", action, exc)
            self._player_id = None
            raise MediaError("away") from exc
        volume = player.get("volume_level")
        return {
            "action": action,
            "state": state,
            "volume": int(volume) if isinstance(volume, int | float) else None,
        }

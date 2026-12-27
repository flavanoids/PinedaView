# SPDX-License-Identifier: Apache-2.0
"""The voice fallback: typed or spoken commands when Antigua is down."""

from __future__ import annotations

import logging

from fastapi import (
    APIRouter,
    Response,
)
from pydantic import BaseModel, Field

from pinedaview.routes.deps import RuntimeDep
from pinedaview.voice_fallback import VoiceIntent

logger = logging.getLogger(__name__)

router = APIRouter()


class VoiceCommandRequest(BaseModel):
    """A typed or transcribed command."""

    text: str = Field(description="Transcribed voice command query")
    force_offline: bool = Field(default=False, description="Simulate remote outage")


class VoiceFallbackStatusResult(BaseModel):
    """Whether the voice fallback is on and ready."""

    primary_url: str | None
    fallback_url: str | None
    primary_healthy: bool
    fallback_healthy: bool
    active: bool


class VoiceCommandResult(BaseModel):
    """What the voice fallback did with a command."""

    handled: bool
    fallback_active: bool
    intent: VoiceIntent
    reply_text: str
    has_audio: bool = True


@router.get("/api/voice/fallback/status")
async def voice_fallback_status(runtime: RuntimeDep) -> VoiceFallbackStatusResult:
    """Health and failover status of remote Antigua instances and local voice fallback."""
    status = await runtime.voice_fallback.check_health()
    return VoiceFallbackStatusResult(
        primary_url=status.primary_url,
        fallback_url=status.fallback_url,
        primary_healthy=status.primary_healthy,
        fallback_healthy=status.fallback_healthy,
        active=status.active,
    )


@router.post("/api/voice/fallback/command")
async def voice_fallback_command(
    body: VoiceCommandRequest, runtime: RuntimeDep
) -> VoiceCommandResult:
    """Process a spoken command using local intent parsing and timer control."""
    res = await runtime.voice_fallback.handle_command(body.text, force_offline=body.force_offline)
    return VoiceCommandResult(
        handled=res.handled,
        fallback_active=res.fallback_active,
        intent=res.intent,
        reply_text=res.reply_text,
        has_audio=bool(res.audio_wav),
    )


@router.post("/api/voice/fallback/audio")
async def voice_fallback_audio(body: VoiceCommandRequest, runtime: RuntimeDep) -> Response:
    """Process a spoken command and stream synthesized WAV confirmation audio."""
    res = await runtime.voice_fallback.handle_command(body.text, force_offline=body.force_offline)
    return Response(
        content=res.audio_wav,
        media_type="audio/wav",
        headers={"Content-Disposition": 'inline; filename="fallback.wav"'},
    )

# SPDX-License-Identifier: Apache-2.0
"""Local survival voice fallback for timers, alarms, and time checks.

When both the primary voice assistant and its fallback standby are
unreachable, this service allows satellite devices (e.g. Raspberry Pi with
ReSpeaker Lite) to handle basic kitchen timer and clock commands completely
locally using pre-cached audio clips, with zero dependency on an external LLM
or internet connection.
"""

from __future__ import annotations

import io
import logging
import math
import re
import struct
import wave
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Literal

import httpx
from pydantic import BaseModel, Field

from pinedaview.config import Settings
from pinedaview.timers import TimerService

logger = logging.getLogger(__name__)

_WORD_NUMBERS: dict[str, int] = {
    "a": 1,
    "an": 1,
    "zero": 0,
    "one": 1,
    "two": 2,
    "three": 3,
    "four": 4,
    "five": 5,
    "six": 6,
    "seven": 7,
    "eight": 8,
    "nine": 9,
    "ten": 10,
    "eleven": 11,
    "twelve": 12,
    "thirteen": 13,
    "fourteen": 14,
    "fifteen": 15,
    "sixteen": 16,
    "seventeen": 17,
    "eighteen": 18,
    "nineteen": 19,
    "twenty": 20,
    "thirty": 30,
    "forty": 40,
    "forty-five": 45,
    "fifty": 50,
    "sixty": 60,
}

_TIMER_UNITS = {
    "second",
    "seconds",
    "sec",
    "secs",
    "minute",
    "minutes",
    "min",
    "mins",
    "hour",
    "hours",
    "hr",
    "hrs",
}


def _parse_number(text: str) -> int | None:
    text = text.strip().lower()
    if text.isdigit():
        return int(text)
    return _WORD_NUMBERS.get(text)


def _parse_timer_phrase(clean: str) -> tuple[int | None, str | None, str | None]:
    """Extract (number, unit, optional_name) from timer phrases."""
    m = re.search(
        r"\b(\d+|[a-z\-]+)\s*(second|seconds|sec|secs|minute|minutes|min|mins|hour|hours|hr|hrs)\b",
        clean,
    )
    if not m:
        return None, None, None
    num_str, unit_str = m.group(1), m.group(2)
    num = _parse_number(num_str)
    if num is None or num <= 0:
        return None, None, None

    name = None
    m_name = re.search(r"\b([a-zA-Z0-9_]+)\s+timer\b", clean)
    ignore = {"set", "start", "create", "a", "the", "new"}.union(_TIMER_UNITS)
    if m_name and m_name.group(1) not in ignore:
        name = m_name.group(1)
    else:
        m_name2 = re.search(r"\btimer\s+(?:called|named)\s+([a-zA-Z0-9_]+)\b", clean)
        if m_name2 and not m_name2.group(1).isdigit() and m_name2.group(1) not in ignore:
            name = m_name2.group(1)
    return num, unit_str, name


class VoiceIntent(BaseModel):
    kind: Literal["timer_set", "timer_cancel", "time_query", "alarm_set", "stop", "offline_notice"]
    seconds: float | None = None
    label: str = "Timer"
    name: str | None = None
    hour: int | None = None
    minute: int | None = None
    ampm: str | None = None
    raw_text: str = ""


class VoiceCommandResponse(BaseModel):
    handled: bool
    fallback_active: bool
    intent: VoiceIntent
    reply_text: str
    audio_wav: bytes = Field(default=b"", repr=False)


@dataclass
class VoiceFallbackStatus:
    primary_url: str | None
    fallback_url: str | None
    primary_healthy: bool
    fallback_healthy: bool
    active: bool
    """True when both primary and secondary Antigua instances are unreachable,
    engaging local survival voice mode."""


class AudioCacheComposer:
    """Composes concatenative WAV audio clips for offline verbal confirmations."""

    SAMPLE_RATE = 16000
    CHANNELS = 1
    SAMPWIDTH = 2  # 16-bit PCM

    def __init__(self, cache_dir: str | None = None) -> None:
        self.cache_dir = cache_dir

    def synthesize_tone(self, frequency_hz: float, duration_s: float, volume: float = 0.5) -> bytes:
        """Synthesize a pure sine wave chunk with soft cosine ramp envelope."""
        n_samples = int(self.SAMPLE_RATE * duration_s)
        frames = bytearray()
        ramp_len = int(self.SAMPLE_RATE * 0.005)
        for i in range(n_samples):
            envelope = 1.0
            if i < ramp_len:
                envelope = 0.5 * (1.0 - math.cos(math.pi * i / ramp_len))
            elif i > n_samples - ramp_len:
                envelope = 0.5 * (1.0 - math.cos(math.pi * (n_samples - i) / ramp_len))

            sample = int(
                volume
                * envelope
                * 32767.0
                * math.sin(2.0 * math.pi * frequency_hz * i / self.SAMPLE_RATE)
            )
            frames.extend(struct.pack("<h", max(-32768, min(32767, sample))))
        return bytes(frames)

    def synthesize_chime(self, notes: tuple[float, ...] = (523.25, 659.25, 783.99)) -> bytes:
        """Ascending three-note harmonic chime (C5 - E5 - G5)."""
        pcm = bytearray()
        for note in notes:
            pcm.extend(self.synthesize_tone(note, 0.12, volume=0.4))
        return self._wrap_wav(bytes(pcm))

    def _wrap_wav(self, pcm_bytes: bytes) -> bytes:
        buf = io.BytesIO()
        with wave.open(buf, "wb") as wav:
            wav.setnchannels(self.CHANNELS)
            wav.setsampwidth(self.SAMPWIDTH)
            wav.setframerate(self.SAMPLE_RATE)
            wav.writeframes(pcm_bytes)
        return buf.getvalue()

    def compose_timer_set(self, _seconds: float | None = None) -> bytes:
        """Confirmation audio for starting a timer."""
        pcm = bytearray()
        pcm.extend(self.synthesize_tone(523.25, 0.10, 0.4))
        pcm.extend(self.synthesize_tone(659.25, 0.15, 0.45))
        return self._wrap_wav(bytes(pcm))

    def compose_timer_cancel(self) -> bytes:
        """Descending confirmation for timer cancellation."""
        pcm = bytearray()
        pcm.extend(self.synthesize_tone(659.25, 0.10, 0.4))
        pcm.extend(self.synthesize_tone(440.00, 0.18, 0.4))
        return self._wrap_wav(bytes(pcm))

    def compose_time_reply(self, _now: datetime | None = None) -> bytes:
        """Gentle chime for current time response."""
        pcm = bytearray()
        pcm.extend(self.synthesize_tone(440.00, 0.08, 0.35))
        pcm.extend(self.synthesize_tone(554.37, 0.08, 0.35))
        pcm.extend(self.synthesize_tone(659.25, 0.16, 0.4))
        return self._wrap_wav(bytes(pcm))

    def compose_offline_notice(self) -> bytes:
        """Two low advisory beeps indicating offline limited functionality."""
        pcm = bytearray()
        pcm.extend(self.synthesize_tone(349.23, 0.12, 0.4))
        pcm.extend(self.synthesize_tone(0.0, 0.06, 0.0))  # rest
        pcm.extend(self.synthesize_tone(349.23, 0.16, 0.4))
        return self._wrap_wav(bytes(pcm))


class VoiceFallbackService:
    """Handles health tracking of Antigua and offline intent execution."""

    def __init__(
        self,
        settings: Settings,
        timers: TimerService,
        http: httpx.AsyncClient,
        composer: AudioCacheComposer | None = None,
    ) -> None:
        self.settings = settings
        self.timers = timers
        self.http = http
        self.composer = composer or AudioCacheComposer()

    async def check_health(self) -> VoiceFallbackStatus:
        primary_url = self.settings.antigua.url
        fallback_url = self.settings.antigua.fallback_url

        primary_ok = False
        fallback_ok = False

        if primary_url:
            try:
                res = await self.http.get(primary_url.rstrip("/") + "/health", timeout=1.5)
                primary_ok = res.status_code == 200
            except (httpx.HTTPError, OSError):
                primary_ok = False

        if fallback_url:
            try:
                res = await self.http.get(fallback_url.rstrip("/") + "/health", timeout=1.5)
                fallback_ok = res.status_code == 200
            except (httpx.HTTPError, OSError):
                fallback_ok = False

        # If neither is configured, or both fail to answer, fallback is active
        active = not (primary_ok or fallback_ok)
        return VoiceFallbackStatus(
            primary_url=primary_url,
            fallback_url=fallback_url,
            primary_healthy=primary_ok,
            fallback_healthy=fallback_ok,
            active=active,
        )

    def parse_intent(self, text: str) -> VoiceIntent:  # noqa: C901
        clean = text.strip().lower()

        # 1. Stop / Dismiss / Cancel all ringing alerts
        if re.search(r"\b(stop|dismiss|silence|turn off the alarm|quiet)\b", clean):
            return VoiceIntent(kind="stop", raw_text=text)

        # 2. Cancel Timer
        if re.search(r"\b(cancel|stop|delete)\s+(?:the\s+)?timer\b", clean):
            return VoiceIntent(kind="timer_cancel", raw_text=text)

        # 3. Time Query
        time_patterns = (
            r"\b(what\s+time\s+is\s+it|what'?s\s+the\s+time|"
            r"tell\s+me\s+the\s+time|current\s+time|time\s+check)\b"
        )
        if re.search(time_patterns, clean):
            return VoiceIntent(kind="time_query", raw_text=text)

        # 4. Timer: e.g. "set a timer for 10 minutes", "5 minute timer", "pasta timer for 8 minutes"
        if re.search(r"\bhalf\s+an?\s+hour\b", clean):
            name = None
            m_name = re.search(r"\b(?:for|called|named)\s+([a-zA-Z0-9_\s]+)\b", clean)
            if m_name and "hour" not in m_name.group(1):
                name = m_name.group(1).strip()
            return VoiceIntent(
                kind="timer_set",
                seconds=1800.0,
                label=f"{name.title()} Timer" if name else "30 minute timer",
                name=name,
                raw_text=text,
            )

        parsed_num, parsed_unit, parsed_name = _parse_timer_phrase(clean)
        if parsed_num is not None and parsed_unit is not None:
            multiplier = 1
            if parsed_unit.startswith("min"):
                multiplier = 60
            elif parsed_unit.startswith(("hour", "hr")):
                multiplier = 3600
            total_seconds = float(parsed_num * multiplier)
            unit_norm = parsed_unit.rstrip("s")
            if unit_norm in ("sec", "second"):
                unit_label = "second"
            elif unit_norm in ("min", "minute"):
                unit_label = "minute"
            elif unit_norm in ("hr", "hour"):
                unit_label = "hour"
            else:
                unit_label = unit_norm
            label = (
                f"{parsed_name.title()} Timer"
                if parsed_name
                else f"{parsed_num} {unit_label} timer"
            )
            return VoiceIntent(
                kind="timer_set",
                seconds=total_seconds,
                label=label,
                name=parsed_name,
                raw_text=text,
            )

        # 5. Alarm Query / Set: e.g. "set an alarm for 7:30 am", "alarm for 6 am"
        alarm_match = re.search(
            r"\balarm(?:\s+for)?\s+(\d{1,2})(?::(\d{2}))?\s*(am|pm)?\b",
            clean,
        )
        if alarm_match:
            hour = int(alarm_match.group(1))
            minute = int(alarm_match.group(2) or 0)
            ampm = alarm_match.group(3) or ("am" if hour < 12 else "pm")
            return VoiceIntent(
                kind="alarm_set",
                hour=hour,
                minute=minute,
                ampm=ampm.lower(),
                label=f"Alarm for {hour}:{minute:02d} {ampm.upper()}",
                raw_text=text,
            )

        # 6. Unhandled / complex query when offline
        return VoiceIntent(kind="offline_notice", raw_text=text)

    async def handle_command(self, text: str, force_offline: bool = False) -> VoiceCommandResponse:
        status = await self.check_health()
        fallback_active = status.active or force_offline

        intent = self.parse_intent(text)

        if intent.kind == "timer_set" and intent.seconds is not None:
            self.timers.add(
                seconds=intent.seconds,
                label=intent.label,
                kind="timer",
                name=intent.name,
            )
            mins = int(intent.seconds // 60)
            secs = int(intent.seconds % 60)
            dur_str = f"{mins} minute{'s' if mins != 1 else ''}" if mins else f"{secs} seconds"
            reply = f"Timer set for {dur_str}."
            audio = self.composer.compose_timer_set(intent.seconds)
            return VoiceCommandResponse(
                handled=True,
                fallback_active=fallback_active,
                intent=intent,
                reply_text=reply,
                audio_wav=audio,
            )

        if intent.kind == "timer_cancel":
            active_timers = self.timers.list()
            if active_timers:
                soonest = active_timers[0]
                self.timers.cancel(soonest.id)
                reply = f"Cancelled {soonest.label}."
            else:
                reply = "No active timers to cancel."
            audio = self.composer.compose_timer_cancel()
            return VoiceCommandResponse(
                handled=True,
                fallback_active=fallback_active,
                intent=intent,
                reply_text=reply,
                audio_wav=audio,
            )

        if intent.kind == "time_query":
            now = datetime.now()
            reply = f"The time is {now.strftime('%-I:%M %p')}."
            audio = self.composer.compose_time_reply(now)
            return VoiceCommandResponse(
                handled=True,
                fallback_active=fallback_active,
                intent=intent,
                reply_text=reply,
                audio_wav=audio,
            )

        if intent.kind == "alarm_set" and intent.hour is not None:
            now = datetime.now(UTC)
            target_h = intent.hour % 12
            if intent.ampm == "pm":
                target_h += 12
            target_m = intent.minute or 0

            target_dt = now.replace(hour=target_h, minute=target_m, second=0, microsecond=0)
            if target_dt <= now:
                target_dt += timedelta(days=1)

            diff_seconds = max(1.0, (target_dt - now).total_seconds())
            self.timers.add(
                seconds=diff_seconds,
                label=intent.label,
                kind="alarm",
                name="Alarm",
            )
            ampm_str = (intent.ampm or "am").upper()
            reply = f"Alarm set for {intent.hour}:{target_m:02d} {ampm_str}."
            audio = self.composer.compose_timer_set(diff_seconds)
            return VoiceCommandResponse(
                handled=True,
                fallback_active=fallback_active,
                intent=intent,
                reply_text=reply,
                audio_wav=audio,
            )

        if intent.kind == "stop":
            active_timers = self.timers.list()
            if active_timers:
                self.timers.cancel(active_timers[0].id)
            reply = "Stopped."
            audio = self.composer.compose_timer_cancel()
            return VoiceCommandResponse(
                handled=True,
                fallback_active=fallback_active,
                intent=intent,
                reply_text=reply,
                audio_wav=audio,
            )

        # Default notice
        reply = "Antigua is currently offline. I can set timers, alarms, or tell you the time."
        audio = self.composer.compose_offline_notice()
        return VoiceCommandResponse(
            handled=False,
            fallback_active=fallback_active,
            intent=intent,
            reply_text=reply,
            audio_wav=audio,
        )

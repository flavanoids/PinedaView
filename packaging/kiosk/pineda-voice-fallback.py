#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Survival voice fallback daemon for the Raspberry Pi kiosk & ReSpeaker Lite.

Monitors primary Antigua and standby instances. When both are
unreachable, this daemon intercepts voice/intent commands and handles timers,
alarms, and time queries completely locally via pineda-web's local REST API
and pre-cached or synthesized audio clips.
"""

from __future__ import annotations

import argparse
import io
import json
import logging
import math
import os
import re
import struct
import subprocess
import sys
import time
import urllib.error
import urllib.request
import wave
from datetime import datetime

logging.basicConfig(
    level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s"
)
logger = logging.getLogger("pineda-voice-fallback")

DEFAULT_PRIMARY = os.environ.get("PINEDA_PRIMARY", "http://192.168.1.10:9393")
DEFAULT_STANDBY = os.environ.get("PINEDA_STANDBY", "http://192.168.1.12:9394")
DEFAULT_LOCAL_API = os.environ.get("PINEDA_LOCAL_API", "http://127.0.0.1:8090")
DEFAULT_CACHE_DIR = os.environ.get("PINEDA_VOICE_CACHE", "/var/lib/pineda/voice-cache")


def is_healthy(url: str, timeout_s: float = 2.0) -> bool:
    """Check if an Antigua instance responds to health check."""
    if not url:
        return False
    target = url.rstrip("/") + "/health"
    try:
        req = urllib.request.Request(target, method="GET")
        with urllib.request.urlopen(req, timeout=timeout_s) as res:
            return res.status == 200
    except (urllib.error.URLError, TimeoutError, OSError):
        return False


class LocalSynthesizer:
    """Generates melodic confirmation tones and concatenative audio clips."""

    SAMPLE_RATE = 16000

    def __init__(self, cache_dir: str = DEFAULT_CACHE_DIR) -> None:
        self.cache_dir = cache_dir

    def synthesize_tone(
        self, freq: float, duration_s: float, volume: float = 0.4
    ) -> bytes:
        n_samples = int(self.SAMPLE_RATE * duration_s)
        frames = bytearray()
        ramp = int(self.SAMPLE_RATE * 0.005)
        for i in range(n_samples):
            envelope = 1.0
            if i < ramp:
                envelope = 0.5 * (1.0 - math.cos(math.pi * i / ramp))
            elif i > n_samples - ramp:
                envelope = 0.5 * (1.0 - math.cos(math.pi * (n_samples - i) / ramp))
            sample = int(
                volume
                * envelope
                * 32767.0
                * math.sin(2.0 * math.pi * freq * i / self.SAMPLE_RATE)
            )
            frames.extend(struct.pack("<h", max(-32768, min(32767, sample))))
        return bytes(frames)

    def to_wav(self, pcm_bytes: bytes) -> bytes:
        buf = io.BytesIO()
        with wave.open(buf, "wb") as wav:
            wav.setnchannels(1)
            wav.setsampwidth(2)
            wav.setframerate(self.SAMPLE_RATE)
            wav.writeframes(pcm_bytes)
        return buf.getvalue()

    def timer_set_wav(self) -> bytes:
        pcm = bytearray()
        pcm.extend(self.synthesize_tone(523.25, 0.10, 0.4))
        pcm.extend(self.synthesize_tone(659.25, 0.16, 0.45))
        return self.to_wav(bytes(pcm))

    def timer_cancel_wav(self) -> bytes:
        pcm = bytearray()
        pcm.extend(self.synthesize_tone(659.25, 0.10, 0.4))
        pcm.extend(self.synthesize_tone(440.00, 0.18, 0.4))
        return self.to_wav(bytes(pcm))

    def time_reply_wav(self) -> bytes:
        pcm = bytearray()
        pcm.extend(self.synthesize_tone(440.00, 0.08, 0.35))
        pcm.extend(self.synthesize_tone(554.37, 0.08, 0.35))
        pcm.extend(self.synthesize_tone(659.25, 0.16, 0.4))
        return self.to_wav(bytes(pcm))

    def offline_notice_wav(self) -> bytes:
        pcm = bytearray()
        pcm.extend(self.synthesize_tone(349.23, 0.12, 0.4))
        pcm.extend(self.synthesize_tone(0.0, 0.06, 0.0))
        pcm.extend(self.synthesize_tone(349.23, 0.16, 0.4))
        return self.to_wav(bytes(pcm))

    def play(self, wav_bytes: bytes) -> None:
        """Play WAV bytes using aplay (ALSA) or paplay."""
        for player in ("aplay", "paplay", "pw-play"):
            try:
                proc = subprocess.Popen([player, "-q", "-"], stdin=subprocess.PIPE)
                proc.communicate(input=wav_bytes, timeout=5)
                return
            except (FileNotFoundError, subprocess.SubprocessError):
                continue
        logger.warning("No audio player binary found (aplay, paplay, pw-play)")


class LocalVoiceFallback:
    def __init__(
        self,
        primary_url: str = DEFAULT_PRIMARY,
        standby_url: str = DEFAULT_STANDBY,
        local_api: str = DEFAULT_LOCAL_API,
        cache_dir: str = DEFAULT_CACHE_DIR,
    ) -> None:
        self.primary_url = primary_url
        self.standby_url = standby_url
        self.local_api = local_api
        self.synth = LocalSynthesizer(cache_dir)
        self.active_fallback = False

    def check_remotes(self) -> bool:
        """Return True if at least one remote Antigua is healthy."""
        p_ok = is_healthy(self.primary_url)
        s_ok = is_healthy(self.standby_url)
        online = p_ok or s_ok
        if online and self.active_fallback:
            logger.info("Antigua service restored. Returning to standby mode.")
            self.active_fallback = False
        elif not online and not self.active_fallback:
            logger.warning(
                "Primary (%s) and standby (%s) are DOWN. Local voice fallback ACTIVE.",
                self.primary_url,
                self.standby_url,
            )
            self.active_fallback = True
        return online

    def execute_local_command(self, text: str) -> tuple[str, bytes]:
        clean = text.strip().lower()

        # 1. Stop / Dismiss / Cancel
        if re.search(
            r"\b(stop|dismiss|silence|turn off the alarm|quiet|cancel(?:\s+(?:the\s+)?timer)?)\b",
            clean,
        ):
            try:
                # Cancel earliest timer or clear takeover
                req = urllib.request.Request(
                    f"{self.local_api}/api/timers", method="GET"
                )
                with urllib.request.urlopen(req, timeout=2) as r:
                    timers = json.loads(r.read())
                    if timers:
                        t_id = timers[0]["id"]
                        d_req = urllib.request.Request(
                            f"{self.local_api}/api/timers/{t_id}", method="DELETE"
                        )
                        urllib.request.urlopen(d_req, timeout=2)
                req2 = urllib.request.Request(
                    f"{self.local_api}/api/takeover", method="DELETE"
                )
                urllib.request.urlopen(req2, timeout=2)
            except Exception as e:
                logger.debug("Local stop/cancel error: %s", e)
            return "Stopped.", self.synth.timer_cancel_wav()

        # 2. Time query
        if re.search(
            r"\b(what\s+time\s+is\s+it|what'?s\s+the\s+time|current\s+time|tell\s+me\s+the\s+time)\b",
            clean,
        ):
            now = datetime.now()
            reply = f"The time is {now.strftime('%-I:%M %p')}."
            return reply, self.synth.time_reply_wav()

        # 3. Timer query
        num, unit, name = self.parse_timer(clean)
        if num and unit:
            mult = 1
            if unit.startswith("min"):
                mult = 60
            elif unit.startswith(("hour", "hr")):
                mult = 3600
            total_seconds = num * mult
            payload = json.dumps(
                {
                    "seconds": total_seconds,
                    "label": f"{name.title()} Timer" if name else f"{num} {unit} timer",
                    "name": name,
                }
            ).encode()
            try:
                req = urllib.request.Request(
                    f"{self.local_api}/api/timers",
                    data=payload,
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                urllib.request.urlopen(req, timeout=2)
            except Exception as e:
                logger.error("Failed to add local timer: %s", e)
            reply = f"Timer set for {num} {unit}."
            return reply, self.synth.timer_set_wav()

        # 4. Fallback unhandled
        reply = "Antigua is offline. I can set timers, alarms, or tell you the time."
        return reply, self.synth.offline_notice_wav()

    def parse_timer(self, clean: str) -> tuple[int | None, str | None, str | None]:
        m = re.search(
            r"\b(\d+|[a-z\-]+)\s*(second|seconds|sec|secs|minute|minutes|min|mins|hour|hours|hr|hrs)\b",
            clean,
        )
        if not m:
            return None, None, None
        num_str, unit = m.group(1), m.group(2)
        if not num_str.isdigit():
            words = {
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
                "fifteen": 15,
                "twenty": 20,
                "thirty": 30,
                "sixty": 60,
            }
            num = words.get(num_str)
        else:
            num = int(num_str)
        if not num or num <= 0:
            return None, None, None

        units = {
            "second",
            "seconds",
            "sec",
            "minute",
            "minutes",
            "min",
            "hour",
            "hours",
            "hr",
        }
        ignore = {"set", "start", "create", "a", "the", "new"}.union(units)
        name = None
        m_name = re.search(r"\b([a-zA-Z0-9_]+)\s+timer\b", clean)
        if m_name and m_name.group(1) not in ignore:
            name = m_name.group(1)
        else:
            m_name2 = re.search(
                r"\btimer\s+(?:called|named)\s+([a-zA-Z0-9_]+)\b", clean
            )
            if (
                m_name2
                and not m_name2.group(1).isdigit()
                and m_name2.group(1) not in ignore
            ):
                name = m_name2.group(1)
        return num, unit, name

    def run_daemon(self, poll_interval_s: float = 5.0) -> None:
        logger.info(
            "Starting pineda-voice-fallback daemon (primary=%s, standby=%s, local=%s)",
            self.primary_url,
            self.standby_url,
            self.local_api,
        )
        self.check_remotes()
        while True:
            time.sleep(poll_interval_s)
            self.check_remotes()


def main() -> int:
    parser = argparse.ArgumentParser(
        description="PinedaView local survival voice fallback."
    )
    parser.add_argument(
        "--daemon", action="store_true", help="Run background monitor daemon"
    )
    parser.add_argument(
        "--test", metavar="PHRASE", help="Simulate a voice phrase and execute fallback"
    )
    parser.add_argument(
        "--play", action="store_true", help="Play audio out to speaker during test"
    )
    parser.add_argument(
        "--primary", default=DEFAULT_PRIMARY, help="Primary Antigua URL"
    )
    parser.add_argument(
        "--standby", default=DEFAULT_STANDBY, help="Standby Antigua URL"
    )
    parser.add_argument(
        "--local", default=DEFAULT_LOCAL_API, help="Local pineda-web API URL"
    )
    args = parser.parse_args()

    fallback = LocalVoiceFallback(
        primary_url=args.primary,
        standby_url=args.standby,
        local_api=args.local,
    )

    if args.test:
        reply, audio = fallback.execute_local_command(args.test)
        print(f"Reply: {reply}")
        if args.play:
            fallback.synth.play(audio)
        return 0

    if args.daemon:
        fallback.run_daemon()
        return 0

    parser.print_help()
    return 1


if __name__ == "__main__":
    sys.exit(main())

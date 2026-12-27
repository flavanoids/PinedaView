# SPDX-License-Identifier: Apache-2.0
"""Standalone bridge: shairport-sync's metadata pipe → MQTT ``.../track``.

Runs as its own OS process (its own systemd unit, alongside shairport-sync)
rather than inside the API server — it just tails a local FIFO and republishes
a couple of derived fields, so it has no business sharing the server's
lifecycle. It only ever ADDS ``duration_s`` / ``started_at`` to the
``nowPlaying`` store: title/artist/album/genre and the playing/paused/cleared
state already arrive over shairport-sync's own ``publish_parsed`` MQTT topics
(see ``mqtt.py``), which this process never touches.

Why not just read those same values off MQTT? shairport-sync's own MQTT
publisher (``publish_parsed``) never carries song duration or playback
position — that data only exists on the metadata pipe, as the ``ssnc``/``prgr``
item (three RTP frame counts, sample rate 44100 Hz: start/current/end of the
current play sequence).

Pipe wire format (from shairport-sync's metadata/pipe.c): each item is

    <item><type>HEX</type><code>HEX</code><length>N</length>
    <data encoding="base64">
    ...base64...
    </data></item>

with the ``<data>`` block omitted when N is 0. ``type``/``code`` are the
big-endian uint32 of a 4-character tag (``core``, ``ssnc``, ``asal``, ``prgr``,
…) printed as bare hex, no ``0x`` prefix and no zero-padding.
"""

from __future__ import annotations

import argparse
import asyncio
import base64
import json
import logging
import os
import re
import time
from collections.abc import AsyncIterator
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

import paho.mqtt.client as mqtt

from pinedaview import __version__
from pinedaview.config import MqttConfig, load_settings
from pinedaview.logging_config import configure_logging
from pinedaview.system import local_stats

logger = logging.getLogger(__name__)

STATS_EVERY_S = 60
# Is sound actually leaving the speaker? shairport-sync can report "playing"
# while its PulseAudio stream sits corked (seen 2026-11-15: a phone hit next
# and the audio never came back). Checked every AUDIBLE_EVERY_S; silence is
# only reported after SILENT_AFTER_S of it, so a gap between songs is ignored.
AUDIBLE_EVERY_S = 3.0
SILENT_AFTER_S = 10.0
AUDIBLE_REPEAT_S = 30.0
# Watchdog: "playing" and silent this long means the receiver is stuck (twice
# on 2026-11-15, nothing in its log). Restart it; the sender reconnects.
STALL_RESTART_S = 30.0
RESTART_COOLDOWN_S = 300.0
_RESTART_STAMP = Path("/tmp/pineda-airplay-watchdog")

_SAMPLE_RATE = 44100.0

# Item framing: non-greedy so back-to-back items in one read() don't merge.
_ITEM_RE = re.compile(
    r"<item>\s*<type>([0-9a-fA-F]+)</type>\s*<code>([0-9a-fA-F]+)</code>"
    r"\s*<length>(\d+)</length>\s*"
    r'(?:<data encoding="base64">\s*(.*?)\s*</data>)?\s*</item>\s*',
    re.DOTALL,
)


def _tag(hex_value: str) -> str:
    """The 4-char ASCII tag a hex-encoded uint32 like 'ssnc' decodes to."""
    n = int(hex_value, 16)
    return n.to_bytes(4, "big").decode("ascii", "replace")


@dataclass
class ParsedItem:
    kind: str  # 4-char type, e.g. "core" / "ssnc"
    code: str  # 4-char code, e.g. "asal" / "prgr"
    data: bytes


def iter_items(buf: str) -> tuple[list[ParsedItem], str]:
    """Pull every complete ``<item>`` out of `buf`; return them plus the
    unconsumed remainder (a partial item straddling two pipe reads)."""
    items: list[ParsedItem] = []
    end = 0
    for m in _ITEM_RE.finditer(buf):
        end = m.end()
        raw_b64 = m.group(4)
        data = base64.b64decode(raw_b64) if raw_b64 else b""
        items.append(ParsedItem(_tag(m.group(1)), _tag(m.group(2)), data))
    return items, buf[end:]


@dataclass
class TrackState:
    """What we've derived from the pipe since the last play session began."""

    duration_s: float | None = None
    started_at: str | None = None  # ISO 8601, UTC

    def reset(self) -> None:
        self.duration_s = None
        self.started_at = None


def apply_item(
    item: ParsedItem, state: TrackState, *, now: float | None = None
) -> dict[str, float | str] | None:
    """Fold one parsed item into `state`; return a payload to publish, if any.

    `now` is injectable (epoch seconds) so tests don't depend on wall time.
    """
    if item.kind == "ssnc" and item.code == "pend":
        state.reset()
        return None  # shairport's own play_end (native MQTT) clears the card
    if item.kind == "ssnc" and item.code in ("pfls", "pbeg"):
        # Paused, or a new session about to start — drop the stale anchor so a
        # resume without a fresh `prgr` doesn't keep counting from the old one.
        state.duration_s = None
        state.started_at = None
        return None
    if item.kind == "ssnc" and item.code == "prgr":
        text = item.data.decode("ascii", "replace").strip()
        parts = text.split("/")
        if len(parts) != 3:
            return None
        try:
            start, current, end = (int(p) for p in parts)
        except ValueError:
            return None
        if end <= start:
            return None
        duration_s = (end - start) / _SAMPLE_RATE
        elapsed_s = max(0.0, min(duration_s, (current - start) / _SAMPLE_RATE))
        started_at = datetime.fromtimestamp((now or time.time()) - elapsed_s, tz=UTC)
        state.duration_s = duration_s
        state.started_at = started_at.isoformat(timespec="seconds")
        return {"duration_s": round(duration_s, 1), "started_at": state.started_at}
    return None


class PipeTailer:
    """Reopens the FIFO on EOF — the writer (shairport-sync) closing its end
    between sessions is normal, not an error to give up on."""

    def __init__(self, path: Path) -> None:
        self._path = path
        self.state = TrackState()

    async def lines(self) -> AsyncIterator[dict[str, float | str]]:
        state = self.state
        buf = ""
        while True:
            try:
                fd = await asyncio.to_thread(open, self._path, encoding="utf-8", errors="replace")
            except OSError as exc:
                logger.warning("cannot open metadata pipe %s: %s", self._path, exc)
                await asyncio.sleep(2)
                continue
            try:
                while True:
                    chunk = await asyncio.to_thread(fd.read, 4096)
                    if not chunk:  # writer closed its end
                        break
                    buf += chunk
                    items, buf = iter_items(buf)
                    for it in items:
                        payload = apply_item(it, state)
                        if payload is not None:
                            yield payload
            finally:
                fd.close()


class TrackPublisher:
    """Thin fire-and-forget MQTT publisher. It also follows shairport-sync's
    own ``…/playing`` topic, for the watchdog: that topic went to 0 on a
    pause and stayed 1 through both stalls seen, whereas the pipe's codes for
    an AirPlay 2 pause weren't certain (a pause once tripped the watchdog)."""

    def __init__(self, cfg: MqttConfig) -> None:
        self._cfg = cfg
        self._client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2)
        base = cfg.topics[0].rstrip("/#") if cfg.topics else "shairport"
        self._topic = f"{base}/track"
        self._stats_topic = f"{base}/stats"
        self._audible_topic = f"{base}/audible"
        self._playing_topic = f"{base}/playing"
        self.playing = False
        self._client.on_connect = self._on_connect
        self._client.on_message = self._on_message

    def _on_connect(self, client: mqtt.Client, *_a: object) -> None:
        client.subscribe(self._playing_topic)

    def _on_message(self, _c: object, _u: object, msg: mqtt.MQTTMessage) -> None:
        if msg.retain:
            return  # from some earlier session
        self.playing = msg.payload.strip() in (b"1", b"true", b"yes")

    def connect(self) -> None:
        self._client.connect(self._cfg.host, self._cfg.port, 30)
        self._client.loop_start()

    def publish(self, payload: dict[str, float | str]) -> None:
        self._client.publish(self._topic, json.dumps(payload), qos=0, retain=False)

    def publish_stats(self) -> None:
        # Retained, so the server has the latest the moment it (re)connects.
        payload = local_stats().model_dump_json()
        self._client.publish(self._stats_topic, payload, qos=0, retain=True)

    def publish_audible(self, audible: bool) -> None:
        # Not retained: an old "0" must never greet a fresh subscriber.
        self._client.publish(self._audible_topic, "1" if audible else "0", qos=0, retain=False)

    def stop(self) -> None:
        self._client.loop_stop()
        self._client.disconnect()


async def run(cfg: MqttConfig, pipe_path: Path) -> None:
    publisher = TrackPublisher(cfg)
    publisher.connect()
    logger.info("airplay bridge: %s → %s:%d", pipe_path, cfg.host, cfg.port)
    tailer = PipeTailer(pipe_path)
    stats = asyncio.create_task(_stats_loop(publisher))
    audible = asyncio.create_task(_audible_loop(publisher))
    try:
        async for payload in tailer.lines():
            publisher.publish(payload)
    finally:
        stats.cancel()
        audible.cancel()
        publisher.stop()


async def _stats_loop(publisher: TrackPublisher) -> None:
    """The Pi's load, memory and disk for the menu's Device page, once a
    minute — a few /proc reads, nothing the Pi will notice."""
    while True:
        try:
            publisher.publish_stats()
        except Exception:
            logger.exception("stats publish failed")
        await asyncio.sleep(STATS_EVERY_S)


def shairport_uncorked(sink_inputs: str) -> bool:
    """From ``pactl list sink-inputs``: True if shairport-sync's stream is
    running, False if it is corked or absent."""
    for block in re.split(r"(?m)^Sink Input #", sink_inputs)[1:]:
        if 'application.name = "Shairport Sync"' in block:
            corked = re.search(r"(?m)^\s*Corked:\s*(\w+)", block)
            return corked is not None and corked.group(1) == "no"
    return False


async def _pactl_sink_inputs() -> str | None:
    env = dict(os.environ)
    # A system unit with User= has no XDG_RUNTIME_DIR; point at the user's
    # PulseAudio socket directly.
    env.setdefault("PULSE_SERVER", f"unix:/run/user/{os.getuid()}/pulse/native")
    try:
        proc = await asyncio.create_subprocess_exec(
            "pactl",
            "list",
            "sink-inputs",
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.DEVNULL,
            env=env,
        )
        out, _ = await asyncio.wait_for(proc.communicate(), 5)
    except (OSError, TimeoutError):
        return None
    return out.decode("utf-8", "replace") if proc.returncode == 0 else None


class AudibleTracker:
    """Turns 3-second samples into reports: sound is reported at once,
    silence only once it has lasted ``SILENT_AFTER_S``; the current answer
    is repeated every ``AUDIBLE_REPEAT_S`` so the server can tell a live
    answer from a bridge that went away."""

    def __init__(self) -> None:
        self.state: bool | None = None
        self._silent_since: float | None = None
        self._sent_at = 0.0

    def sample(self, uncorked: bool, now: float) -> bool | None:
        new: bool | None
        if uncorked:
            self._silent_since = None
            new = True
        else:
            self._silent_since = self._silent_since if self._silent_since is not None else now
            new = False if now - self._silent_since >= SILENT_AFTER_S else self.state
        if new is None:
            return None
        if new != self.state or now - self._sent_at >= AUDIBLE_REPEAT_S:
            self.state, self._sent_at = new, now
            return new
        return None


class StallWatch:
    """Says when to restart the receiver: it has been "playing" yet silent
    for ``STALL_RESTART_S``, and the last restart was long enough ago."""

    def __init__(self) -> None:
        self._since: float | None = None

    def sample(self, playing: bool, uncorked: bool, now: float, last_restart: float) -> bool:
        if not playing or uncorked:
            self._since = None
            return False
        self._since = self._since if self._since is not None else now
        if now - self._since < STALL_RESTART_S or now - last_restart < RESTART_COOLDOWN_S:
            return False
        self._since = None
        return True


def _last_restart() -> float:
    try:
        return float(_RESTART_STAMP.read_text())
    except (OSError, ValueError):
        return 0.0


async def _restart_receiver() -> None:
    _RESTART_STAMP.write_text(str(time.time()))  # survives this process (PartOf)
    proc = await asyncio.create_subprocess_exec(
        "systemctl", "restart", "--no-block", "shairport-sync.service"
    )
    await asyncio.wait_for(proc.wait(), 10)


async def _audible_loop(publisher: TrackPublisher) -> None:
    tracker = AudibleTracker()
    watch = StallWatch()
    while True:
        try:
            text = await _pactl_sink_inputs()
            if text is not None:
                uncorked = shairport_uncorked(text)
                report = tracker.sample(uncorked, time.monotonic())
                if report is not None:
                    publisher.publish_audible(report)
                if watch.sample(publisher.playing, uncorked, time.time(), _last_restart()):
                    logger.warning(
                        "airplay watchdog: playing but silent for %.0f s, restarting"
                        " shairport-sync",
                        STALL_RESTART_S,
                    )
                    await _restart_receiver()
        except Exception:
            logger.exception("audible check failed")
        await asyncio.sleep(AUDIBLE_EVERY_S)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="pineda-airplay-bridge",
        description="Tail shairport-sync's metadata pipe and publish duration/position to MQTT.",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    parser.add_argument("--config", type=Path, metavar="PATH", help="path to a TOML config file")
    parser.add_argument(
        "--pipe",
        type=Path,
        default=Path("/tmp/shairport-sync-metadata"),
        help="shairport-sync metadata pipe path",
    )
    args = parser.parse_args(argv)

    settings = load_settings(args.config)
    configure_logging(level=settings.log_level, json_output=settings.log_json)
    if not settings.mqtt.enabled:
        logger.error("mqtt is disabled in config — nothing to publish to")
        return 2

    try:
        asyncio.run(run(settings.mqtt, args.pipe))
    except KeyboardInterrupt:  # pragma: no cover
        logger.info("interrupted")
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())

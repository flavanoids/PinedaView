# SPDX-License-Identifier: Apache-2.0
"""Kiosk-side: switch the game controllers off when a game comes down.

Runs on the screen's Pi, where the Bluetooth controllers are paired (ADR
0051). It watches the public ``GET /api/takeover`` through the kiosk's own
nginx (so it follows failover too) and, when a ``game`` card goes away for
any reason (exit, five idle minutes, a camera at the door), disconnects every
connected Bluetooth device whose icon is ``input-gaming``. A disconnected
PS4/PS5 or Xbox pad powers itself off; the PS button or Xbox button wakes it
and it reconnects (it's trusted). Other Bluetooth devices are left alone.

Outside a game it also switches off a pad nobody has touched for
``--idle-min`` minutes (10): it reads each pad's joystick device
(/dev/input/jsN, found by its Bluetooth address in /proc/bus/input/devices)
for button presses and real stick or d-pad movement.
Stdlib only: the Pi's venv is older than the server's.

    python -m pinedaview.pad_sleep
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import re
import struct
import subprocess
import time
import urllib.error
import urllib.request
from pathlib import Path

logger = logging.getLogger("pinedaview.pad_sleep")

_DEVICE = re.compile(r"^Device ((?:[0-9A-F]{2}:){5}[0-9A-F]{2})\b", re.MULTILINE)


def game_up(takeover: object) -> bool:
    """Whether the takeover (``GET /api/takeover``'s JSON) is a game."""
    if not isinstance(takeover, dict):
        return False
    card = takeover.get("card")
    return isinstance(card, dict) and card.get("kind") == "game"


def addresses(devices_out: str) -> list[str]:
    """The MACs in ``bluetoothctl devices`` output."""
    return _DEVICE.findall(devices_out)


def is_gamepad(info_out: str) -> bool:
    """Whether ``bluetoothctl info`` describes a game controller."""
    return bool(re.search(r"^\s*Icon:\s*input-gaming\s*$", info_out, re.MULTILINE))


def _ctl(*args: str) -> str:
    r = subprocess.run(
        ["bluetoothctl", *args], capture_output=True, text=True, timeout=15, check=False
    )
    return r.stdout


def sleep_pads() -> list[str]:
    """Disconnect every connected game controller; the MACs it did."""
    done = []
    for mac in addresses(_ctl("devices", "Connected")):
        if is_gamepad(_ctl("info", mac)):
            _ctl("disconnect", mac)
            done.append(mac)
    return done


_JS_EVENT = struct.Struct("<IhBB")  # time (ms), value, type, number
_JS_BUTTON, _JS_AXIS, _JS_INIT = 0x01, 0x02, 0x80
# The standard joystick axes that are a hand on the pad: the sticks and the
# d-pad (hat). The triggers (2, 5) rest at full negative and are left out.
_MOVING_AXES = frozenset({0, 1, 3, 4, 6, 7})
_MOVED = 20000


def joysticks(devices: str) -> dict[str, str]:
    """{MAC: "/dev/input/jsN"} from /proc/bus/input/devices: each Bluetooth
    pad's joystick device, by the address the kernel gives it (Uniq)."""
    out: dict[str, str] = {}
    for block in devices.split("\n\n"):
        uniq = re.search(r"^U: Uniq=((?:[0-9a-fA-F]{2}:){5}[0-9a-fA-F]{2})\s*$", block, re.M)
        js = re.search(r"^H: Handlers=.*\b(js\d+)\b", block, re.M)
        if uniq and js:
            out[uniq.group(1).upper()] = f"/dev/input/{js.group(1)}"
    return out


def touched(data: bytes) -> bool:
    """Whether joystick events show a hand on the pad: a button going down,
    or a stick or the d-pad pushed well over (not the startup state, not
    drift)."""
    for _t, value, kind, number in _JS_EVENT.iter_unpack(data[: len(data) // 8 * 8]):
        if kind & _JS_INIT:
            continue
        if kind == _JS_BUTTON and value:
            return True
        if kind == _JS_AXIS and number in _MOVING_AXES and abs(value) >= _MOVED:
            return True
    return False


class Activity:
    """When each connected pad was last touched."""

    def __init__(self, devices: Path = Path("/proc/bus/input/devices")) -> None:
        self._devices = devices
        self._fds: dict[str, tuple[str, int]] = {}
        self.last: dict[str, float] = {}

    def poll(self, now: float) -> None:
        try:
            found = joysticks(self._devices.read_text())
        except OSError:
            found = {}
        self._sync(found, now)
        for mac, (_path, fd) in self._fds.items():
            try:
                data = os.read(fd, 64 * _JS_EVENT.size)
            except OSError:  # nothing new (EAGAIN), or it just went
                continue
            if data and touched(data):
                self.last[mac] = now

    def _sync(self, found: dict[str, str], now: float) -> None:
        """Open the pads that came on, close the ones that went."""
        for mac in list(self._fds):
            if self._fds[mac][0] != found.get(mac):
                os.close(self._fds.pop(mac)[1])
                self.last.pop(mac, None)
        for mac, path in found.items():
            if mac in self._fds:
                continue
            try:
                self._fds[mac] = (path, os.open(path, os.O_RDONLY | os.O_NONBLOCK))
            except OSError as e:
                logger.debug("%s: %s", path, e)
                continue
            self.last[mac] = now  # just switched on

    def idle(self, now: float, after_s: float) -> list[str]:
        return [mac for mac, at in self.last.items() if now - at >= after_s]

    def busy(self, now: float) -> None:
        """In a game: the game minds its own idle time."""
        for mac in self.last:
            self.last[mac] = now


def fetch(url: str) -> object:
    with urllib.request.urlopen(url, timeout=5) as r:
        return json.loads(r.read() or b"null")


def run(url: str, every: float, idle_s: float, activity: Activity | None = None) -> None:
    was_up = False
    pads = activity or Activity()
    while True:
        now = time.monotonic()
        pads.poll(now)
        try:
            up = game_up(fetch(url))
        except (urllib.error.URLError, OSError, ValueError) as e:
            # Server away (a restart, a failover): no change either way.
            logger.debug("takeover: %s", e)
        else:
            if was_up and not up:
                off = sleep_pads()
                logger.info("game over: switched off %s", ", ".join(off) or "no pads")
            was_up = up
        if was_up:
            pads.busy(now)
        elif idle_s > 0:
            for mac in pads.idle(now, idle_s):
                _ctl("disconnect", mac)
                pads.last.pop(mac, None)
                logger.info("untouched %d min: switched off %s", idle_s // 60, mac)
        time.sleep(every)


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="pineda-pad-sleep", description=__doc__.split("\n")[0])
    p.add_argument("--url", default="http://127.0.0.1:8090/api/takeover")
    p.add_argument("--every", type=float, default=2.0, help="seconds between checks")
    p.add_argument(
        "--idle-min", type=float, default=10.0, help="outside a game; 0 never switches off"
    )
    a = p.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s %(message)s")
    run(a.url, a.every, a.idle_min * 60)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

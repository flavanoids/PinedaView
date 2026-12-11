# SPDX-License-Identifier: Apache-2.0
"""The kiosk's controller switch-off (pinedaview.pad_sleep)."""

from __future__ import annotations

import struct
from pathlib import Path
from typing import Any

import pytest

from pinedaview import pad_sleep

PAD = "AA:BB:CC:00:11:22"
LIGHT = "AA:BB:CC:33:44:55"


def test_game_up() -> None:
    assert pad_sleep.game_up({"card": {"kind": "game", "game": "tetris-zero"}})
    assert not pad_sleep.game_up({"card": {"kind": "camera"}})
    assert not pad_sleep.game_up(None)
    assert not pad_sleep.game_up({"card": "game"})


def test_parsing() -> None:
    out = f"Device {PAD} Wireless Controller\nDevice {LIGHT} Some Lamp\n"
    assert pad_sleep.addresses(out) == [PAD, LIGHT]
    assert pad_sleep.is_gamepad("\tClass: 0x00002508\n\tIcon: input-gaming\n")
    assert not pad_sleep.is_gamepad("\tIcon: audio-card\n")


def test_sleep_pads_only_disconnects_controllers(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[tuple[str, ...]] = []
    info = {PAD: "\tIcon: input-gaming\n", LIGHT: "\tIcon: light\n"}

    def ctl(*args: str) -> str:
        calls.append(args)
        if args[0] == "devices":
            return f"Device {PAD} Wireless Controller\nDevice {LIGHT} Govee\n"
        return info.get(args[-1], "") if args[0] == "info" else ""

    monkeypatch.setattr(pad_sleep, "_ctl", ctl)
    assert pad_sleep.sleep_pads() == [PAD]
    assert ("disconnect", PAD) in calls
    assert ("disconnect", LIGHT) not in calls


def test_run_switches_off_when_the_game_goes(monkeypatch: pytest.MonkeyPatch) -> None:
    game = {"card": {"kind": "game"}}
    seen: list[Any] = [None, game, OSError("restart"), game, None, None]
    slept: list[int] = []

    def fetch(_url: str) -> object:
        if not seen:
            raise KeyboardInterrupt
        v = seen.pop(0)
        if isinstance(v, Exception):
            raise v
        return v

    monkeypatch.setattr(pad_sleep, "fetch", fetch)

    def sleep_pads() -> list[str]:
        slept.append(1)
        return [PAD]

    monkeypatch.setattr(pad_sleep, "sleep_pads", sleep_pads)
    monkeypatch.setattr("pinedaview.pad_sleep.time.sleep", lambda _s: None)
    with pytest.raises(KeyboardInterrupt):
        pad_sleep.run("http://x/api/takeover", 0, 0, NoPads())
    # Up, a failed check (no change), still up, then gone: once.
    assert slept == [1]


class NoPads(pad_sleep.Activity):
    def poll(self, now: float) -> None:
        pass


DEVICES = """I: Bus=0005 Vendor=054c Product=09cc Version=8100
N: Name="Wireless Controller"
U: Uniq=aa:bb:cc:00:11:22
H: Handlers=event3 js0

I: Bus=0005 Vendor=054c Product=09cc Version=8100
N: Name="Wireless Controller Touchpad"
U: Uniq=aa:bb:cc:00:11:22
H: Handlers=mouse0 event5

I: Bus=0003 Vendor=046d Product=c52b
N: Name="Logitech Receiver"
U: Uniq=
H: Handlers=kbd event0
"""


def js(*events: tuple[int, int, int]) -> bytes:
    return b"".join(struct.pack("<IhBB", 0, v, k, n) for v, k, n in events)


def test_joysticks_by_address() -> None:
    assert pad_sleep.joysticks(DEVICES) == {PAD: "/dev/input/js0"}


def test_touched_ignores_startup_and_drift() -> None:
    assert not pad_sleep.touched(js((1, 0x81, 0), (-32767, 0x82, 2)))  # init state
    assert not pad_sleep.touched(
        js((900, 2, 0), (-32767, 2, 2), (0, 1, 3))
    )  # drift, trigger, release
    assert pad_sleep.touched(js((1, 1, 0)))  # ✕ down
    assert pad_sleep.touched(js((-32767, 2, 6)))  # d-pad left
    assert pad_sleep.touched(js((25000, 2, 1)))  # stick pushed


def test_activity_finds_idle_pads(tmp_path: Path) -> None:
    dev = tmp_path / "js0"
    dev.write_bytes(b"")
    devices = tmp_path / "devices"
    devices.write_text(DEVICES.replace("/dev/input/js0", str(dev)))
    act = pad_sleep.Activity(devices)
    real_joysticks = pad_sleep.joysticks

    def at_tmp(text: str) -> dict[str, str]:
        return {m: str(dev) for m in real_joysticks(text)}

    mp = pytest.MonkeyPatch()
    mp.setattr(pad_sleep, "joysticks", at_tmp)
    try:
        act.poll(100.0)  # switched on: counts as touched
        assert act.idle(500.0, 600) == []
        assert act.idle(700.0, 600) == [PAD]
        with dev.open("ab") as f:
            f.write(js((1, 1, 0)))
        act.poll(650.0)
        assert act.idle(700.0, 600) == []
        devices.write_text("")  # switched off
        act.poll(800.0)
        assert act.last == {}
    finally:
        mp.undo()

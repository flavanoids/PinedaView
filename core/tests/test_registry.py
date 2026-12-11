# SPDX-License-Identifier: Apache-2.0
from __future__ import annotations

from pathlib import Path

import pytest

from pinedaview.registry import Registry
from tests.conftest import the_display


@pytest.fixture
async def registry(tmp_path: Path) -> Registry:
    reg = Registry(tmp_path / "reg.db")
    await reg.init()
    return reg


async def test_the_display_is_made_and_fetched(registry: Registry) -> None:
    display = await the_display(registry)
    assert display.name == "Display" and display.card_stack[0] == "clock"


async def test_update_device_allow_lists_fields(registry: Registry) -> None:
    await the_display(registry)
    updated = await registry.update_display(name="Bedside", tier="lite", bogus="x")
    assert updated is not None
    assert updated.name == "Bedside"
    assert updated.tier == "lite"


async def test_cards_off_round_trips(registry: Registry) -> None:
    device = await the_display(registry)
    assert device.cards_off == []
    await registry.update_display(cards_off=["photo"])
    assert (await registry.display()).cards_off == ["photo"]


async def test_touch_sets_last_seen(registry: Registry) -> None:
    device = await the_display(registry)
    assert device.last_seen is None
    await registry.touch()
    assert (await registry.display()).last_seen is not None


async def test_retire_card_moves_its_successor_into_the_slot(registry: Registry) -> None:
    # The cams were in the quote's cell: they move, the quote returns.
    await registry.update_display(card_stack=["clock", "traffic", "phrase", "moon"])
    assert await registry.retire_card("phrase", "traffic", "affirmation") == 1
    shown = await registry.display()
    assert shown.card_stack == ["clock", "affirmation", "traffic", "moon"]
    assert await registry.retire_card("phrase", "traffic", "affirmation") == 0


async def test_animated_background_round_trips_and_switches_off(registry: Registry) -> None:
    start = await registry.display()
    assert start is not None and start.animated_background is False
    on = await registry.update_display(animated_background=True)
    assert on is not None and on.animated_background is True
    # False isn't None, so it must still be written, not skipped as "unset".
    off = await registry.update_display(animated_background=False)
    assert off is not None and off.animated_background is False


async def test_font_round_trips_and_clears_back_to_the_theme(registry: Registry) -> None:
    start = await registry.display()
    assert start is not None and start.font is None
    on = await registry.update_display(font="geist")
    assert on is not None and on.font == "geist"
    # "" hands the type back to the theme.
    off = await registry.update_display(font="")
    assert off is not None and off.font is None

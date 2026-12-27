# SPDX-License-Identifier: Apache-2.0
from __future__ import annotations

import httpx

from pinedaview.config import Settings
from pinedaview.registry import Display
from pinedaview.state import DisplayState
from pinedaview.stores import StoreRegistry
from pinedaview.view import build_view_model


def _alternate(device: Display) -> bool:
    vm = build_view_model(
        display=device,
        settings=Settings(),
        stores=StoreRegistry(),
        state=DisplayState.IDLE,
    )
    return vm.alternate


def test_alternate_is_off_until_switched_on() -> None:
    def device(**fields: object) -> Display:
        return Display(id="d", name="d", **fields)

    assert _alternate(device()) is False
    assert _alternate(device(alternate=True)) is True


async def test_alternate_round_trips_through_a_patch(client: httpx.AsyncClient) -> None:
    url = "/api/display"
    assert (await client.patch(url, json={"alternate": True})).json()["alternate"] is True
    assert (await client.patch(url, json={"alternate": False})).json()["alternate"] is False

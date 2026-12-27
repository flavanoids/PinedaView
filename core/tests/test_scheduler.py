# SPDX-License-Identifier: Apache-2.0
from __future__ import annotations

import asyncio
from typing import Any

from pinedaview.config import ProviderConfig, Settings
from pinedaview.providers.base import Provider, ProviderContext, ProviderError
from pinedaview.providers.scheduler import Scheduler
from pinedaview.stores import Store, StoreRegistry


class _StubProvider(Provider):
    key = "stub"

    def __init__(self, result: dict[str, Any] | Exception | None, key: str = "stub") -> None:
        super().__init__()
        self.key = key  # type: ignore[misc]
        self._result = result
        self.calls = 0

    def _default_interval_s(self, cfg: ProviderConfig) -> int:
        return 300

    async def poll(self, ctx: ProviderContext) -> dict[str, Any] | None:
        self.calls += 1
        if isinstance(self._result, Exception):
            raise self._result
        return self._result


def _fixture() -> tuple[Scheduler, StoreRegistry, ProviderContext, Store]:
    settings = Settings()
    registry = StoreRegistry()
    scheduler = Scheduler(settings, registry, [])
    ctx = ProviderContext(settings, registry)
    store = registry.get_or_create("stub", stale_after_s=600)
    return scheduler, registry, ctx, store


async def test_success_publishes_and_returns_interval_plus_jitter() -> None:
    scheduler, _reg, ctx, store = _fixture()
    provider = _StubProvider({"ok": 1})
    delay = await scheduler._poll_once(provider, ctx, store, 300)
    assert 300 <= delay <= 300 + ProviderConfig().jitter_s
    snap = store.snapshot()
    assert snap is not None and snap.value == {"ok": 1}


async def test_none_result_retries_soon_without_touching_store() -> None:
    scheduler, _reg, ctx, store = _fixture()
    delay = await scheduler._poll_once(_StubProvider(None), ctx, store, 300)
    assert delay == ProviderConfig().defer_interval_s
    assert store.snapshot() is None


async def test_provider_error_retries_and_notes_failure() -> None:
    scheduler, reg, ctx, store = _fixture()
    seen: list[str] = []
    reg.on_change(seen.append)
    store.publish({"old": 1})
    delay = await scheduler._poll_once(_StubProvider(ProviderError("boom")), ctx, store, 300)
    assert delay == ProviderConfig().retry_interval_s
    assert seen == ["stub"]


async def test_unexpected_exception_is_contained() -> None:
    scheduler, _reg, ctx, store = _fixture()
    delay = await scheduler._poll_once(_StubProvider(RuntimeError("kaboom")), ctx, store, 300)
    assert delay == ProviderConfig().retry_interval_s


async def test_run_starts_a_loop_per_provider_and_sync_adds_and_removes() -> None:
    settings = Settings()
    registry = StoreRegistry()
    pool = [_StubProvider({"ok": 1}, key="a")]

    async def quick_sleep(_seconds: float) -> None:
        await asyncio.sleep(0)

    scheduler = Scheduler(settings, registry, lambda: list(pool), sleep=quick_sleep)
    run_task = asyncio.create_task(scheduler.run())
    await asyncio.sleep(0.02)
    assert set(scheduler.provider_keys) == {"a"}
    assert pool[0].calls >= 1

    # a card becomes ready → its provider appears without a restart
    pool.append(_StubProvider({"ok": 2}, key="b"))
    scheduler.sync()
    await asyncio.sleep(0)
    assert set(scheduler.provider_keys) == {"a", "b"}

    # a card becomes blocked → its loop is cancelled
    pool.pop(0)
    scheduler.sync()
    await asyncio.sleep(0)
    assert set(scheduler.provider_keys) == {"b"}

    run_task.cancel()
    await asyncio.gather(run_task, return_exceptions=True)


def test_sync_is_a_noop_before_run() -> None:
    scheduler = Scheduler(Settings(), StoreRegistry(), [_StubProvider({"ok": 1})])
    scheduler.sync()
    assert scheduler.provider_keys == ["stub"]  # reported from the source, no tasks yet


async def test_refresh_polls_a_provider_again_now() -> None:
    settings = Settings()
    registry = StoreRegistry()
    stub = _StubProvider({"ok": 1}, key="a")

    async def long_sleep(_seconds: float) -> None:
        await asyncio.sleep(3600)

    scheduler = Scheduler(settings, registry, [stub], sleep=long_sleep)
    runner = asyncio.create_task(scheduler.run())
    for _ in range(5):
        await asyncio.sleep(0)
    assert stub.calls == 1
    scheduler.refresh("a")
    scheduler.refresh("missing")  # not running: nothing to do
    for _ in range(5):
        await asyncio.sleep(0)
    assert stub.calls == 2
    runner.cancel()
    await asyncio.gather(runner, return_exceptions=True)


# ── idling under the held clock (DECISIONS 0054) ──────────────────────────


def _idle_scheduler(idle: list[bool], slept: list[float]) -> Scheduler:
    async def is_idle() -> bool:
        return idle[0]

    async def record(seconds: float) -> None:
        slept.append(seconds)

    return Scheduler(
        Settings(),
        StoreRegistry(),
        [],
        sleep=record,
        idle=is_idle,
        always=frozenset({"weather"}),
    )


async def test_without_an_idle_check_the_wait_is_one_plain_sleep() -> None:
    slept: list[float] = []

    async def record(seconds: float) -> None:
        slept.append(seconds)

    scheduler = Scheduler(Settings(), StoreRegistry(), [], sleep=record)
    await scheduler._wait("news", 300)
    assert slept == [300]


async def test_a_card_only_feed_waits_an_hour_while_idle() -> None:
    from pinedaview.providers.scheduler import IDLE_INTERVAL_S

    slept: list[float] = []
    scheduler = _idle_scheduler([True], slept)
    await scheduler._wait("traffic", 180)
    assert sum(slept) == IDLE_INTERVAL_S


async def test_a_feed_the_clock_reads_keeps_its_pace_while_idle() -> None:
    slept: list[float] = []
    scheduler = _idle_scheduler([True], slept)
    await scheduler._wait("weather", 900)
    assert slept == [900]


async def test_the_cards_coming_back_end_a_long_idle_wait() -> None:
    idle = [True]
    slept: list[float] = []

    async def is_idle() -> bool:
        return idle[0]

    async def record(seconds: float) -> None:
        slept.append(seconds)
        if sum(slept) >= 600:
            idle[0] = False  # a peek ten minutes in

    scheduler = Scheduler(Settings(), StoreRegistry(), [], sleep=record, idle=is_idle)
    await scheduler._wait("traffic", 180)
    assert sum(slept) == 600  # past its own 3 minutes: polls now


async def test_a_failing_idle_check_counts_as_not_idle() -> None:
    slept: list[float] = []

    async def broken() -> bool:
        raise RuntimeError("db away")

    async def record(seconds: float) -> None:
        slept.append(seconds)

    scheduler = Scheduler(Settings(), StoreRegistry(), [], sleep=record, idle=broken)
    await scheduler._wait("news", 300)
    assert sum(slept) == 300


async def test_wake_polls_now_only_idled_feeds_older_than_their_interval() -> None:
    from datetime import UTC, datetime, timedelta

    from pinedaview import stores as stores_mod

    registry = StoreRegistry()
    news, fresh, weather = (
        _StubProvider({"n": 1}, key="news"),
        _StubProvider({"f": 1}, key="fresh"),
        _StubProvider({"w": 1}, key="weather"),
    )

    async def nap(_seconds: float) -> None:
        await asyncio.sleep(3600)

    async def idle() -> bool:
        return True

    scheduler = Scheduler(
        Settings(),
        registry,
        [news, fresh, weather],
        sleep=nap,
        idle=idle,
        always=frozenset({"weather"}),
    )
    runner = asyncio.create_task(scheduler.run())
    for _ in range(5):
        await asyncio.sleep(0)
    assert (news.calls, fresh.calls, weather.calls) == (1, 1, 1)

    # news last polled long ago; "fresh" just now; weather never idles.
    old = datetime.now(UTC) - timedelta(seconds=400)
    for key in ("news", "weather"):
        entry = registry.get(key)
        assert entry is not None
        entry._entry = stores_mod.StoreEntry(value={}, updated_at=old, stale=False)
    scheduler.wake()
    for _ in range(5):
        await asyncio.sleep(0)
    assert (news.calls, fresh.calls, weather.calls) == (2, 1, 1)
    runner.cancel()
    await asyncio.gather(runner, return_exceptions=True)

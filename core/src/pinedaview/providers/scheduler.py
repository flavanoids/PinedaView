# SPDX-License-Identifier: Apache-2.0
"""Runs every provider on its own loop: poll, publish, sleep, repeat."""

from __future__ import annotations

import asyncio
import logging
import random
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from typing import Any

import httpx

from pinedaview.config import Settings
from pinedaview.providers.base import Provider, ProviderContext, ProviderError
from pinedaview.secrets import SecretStore
from pinedaview.stores import Store, StoreRegistry

logger = logging.getLogger(__name__)

_STALE_INTERVAL_MULTIPLE = 2

IDLE_INTERVAL_S = 3600
"""How often a card-only feed polls while nothing shows its card (the held
Photo Clock is all that's up): it still refreshes now and then, so a peek past
the clock never meets day-old cards. DECISIONS 0054."""

_IDLE_CHECK_S = 30.0
"""How often an idling loop asks whether the cards came back on screen."""


ProviderSource = list[Provider] | Callable[[], list[Provider]]
IdleCheck = Callable[[], Awaitable[bool]]


class Scheduler:
    """Owns one poll loop per provider. ``sync()`` reconciles the running loops
    against the current provider list, so cards that become ready (a secret was
    added) start fetching without a restart."""

    def __init__(
        self,
        settings: Settings,
        registry: StoreRegistry,
        providers: ProviderSource,
        *,
        secrets: SecretStore | None = None,
        card_settings: dict[str, dict[str, Any]] | None = None,
        client: httpx.AsyncClient | None = None,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
        idle: IdleCheck | None = None,
        always: frozenset[str] = frozenset(),
    ) -> None:
        self._settings = settings
        self._registry = registry
        self._source = providers
        self._secrets = secrets
        self._card_settings = card_settings
        self._client = client
        self._sleep = sleep  # injectable for tests
        self._tasks: dict[str, asyncio.Task[None]] = {}
        self._ctx: ProviderContext | None = None
        # Whether no screen shows the cards right now; None = never idle.
        self._idle = idle
        # Feeds that keep their own pace regardless (the held clock reads them).
        self._always = always
        self._intervals: dict[str, int] = {}

    def _current_providers(self) -> list[Provider]:
        return self._source() if callable(self._source) else self._source

    @property
    def provider_keys(self) -> list[str]:
        return sorted(self._tasks) if self._tasks else [p.key for p in self._current_providers()]

    async def run(self) -> None:
        self._ctx = ProviderContext(
            self._settings,
            self._registry,
            secrets=self._secrets,
            card_settings=self._card_settings,
            client=self._client,
        )
        self.sync()
        stop = asyncio.Event()
        try:
            await stop.wait()
        finally:
            for task in self._tasks.values():
                task.cancel()
            await asyncio.gather(*self._tasks.values(), return_exceptions=True)
            self._tasks.clear()

    def sync(self) -> None:
        """Start loops for newly-ready providers, cancel loops for gone ones.
        Idempotent; a no-op until ``run()`` has started."""
        if self._ctx is None:
            return
        wanted = {p.key: p for p in self._current_providers()}
        for key in list(self._tasks):
            if key not in wanted:
                self._tasks.pop(key).cancel()
                logger.info("stopped provider=%s", key)
        for key, provider in wanted.items():
            if key not in self._tasks:
                self._tasks[key] = asyncio.create_task(
                    self._loop(provider, self._ctx), name=f"provider:{key}"
                )
                logger.info("started provider=%s", key)

    def wake(self) -> None:
        """The cards are on screen again: poll now each idling feed whose value
        is older than its own interval, instead of at its next idle turn."""
        if self._ctx is None or self._idle is None:
            return
        now = datetime.now(UTC)
        for key in list(self._tasks):
            if key in self._always:
                continue
            interval = self._intervals.get(key)
            store = self._registry.get(key)
            snap = store.snapshot() if store is not None else None
            if interval is None or snap is None:
                continue  # first poll still under way
            if (now - snap.updated_at).total_seconds() >= interval:
                self.refresh(key)

    def refresh(self, key: str) -> None:
        """Poll ``key``'s provider now instead of at its next turn — its card's
        settings just changed. A no-op for a provider that isn't running."""
        task = self._tasks.pop(key, None)
        if task is None:
            return
        task.cancel()
        self.sync()

    async def _loop(self, provider: Provider, ctx: ProviderContext) -> None:
        cfg = self._settings.providers
        interval = provider.interval_s(cfg)
        self._intervals[provider.key] = interval
        store = self._registry.get_or_create(
            provider.key, stale_after_s=interval * _STALE_INTERVAL_MULTIPLE
        )
        while True:
            delay = await self._poll_once(provider, ctx, store, interval)
            await self._wait(provider.key, delay)

    async def _is_idle(self) -> bool:
        if self._idle is None:
            return False
        try:
            return await self._idle()
        except Exception:
            logger.exception("idle check failed; polling at the normal pace")
            return False

    async def _wait(self, key: str, delay: float) -> None:
        """Sleep ``delay``, stretched to IDLE_INTERVAL_S while no screen shows
        the cards. Checked every _IDLE_CHECK_S, so a feed whose cards come back
        polls at its own pace again (now, if that much time has passed)."""
        if self._idle is None or key in self._always:
            await self._sleep(delay)
            return
        waited = 0.0
        while True:
            limit = max(delay, IDLE_INTERVAL_S) if await self._is_idle() else delay
            if waited >= limit:
                return
            step = min(_IDLE_CHECK_S, limit - waited)
            await self._sleep(step)
            waited += step

    async def _poll_once(
        self, provider: Provider, ctx: ProviderContext, store: Store, interval: int
    ) -> float:
        cfg = self._settings.providers
        try:
            value = await provider.poll(ctx)
        except ProviderError as exc:
            logger.warning("poll failed provider=%s: %s", provider.key, exc)
            store.note_failure()
            self._registry.notify(provider.key)
            return cfg.retry_interval_s
        except Exception:
            logger.exception("poll crashed provider=%s", provider.key)
            store.note_failure()
            self._registry.notify(provider.key)
            return cfg.retry_interval_s

        if value is None:
            logger.debug("poll deferred provider=%s (dependency not ready)", provider.key)
            return min(interval, cfg.defer_interval_s)

        store.publish(value)
        self._registry.notify(provider.key)
        logger.info("poll ok provider=%s", provider.key)
        return interval + random.uniform(0, cfg.jitter_s)

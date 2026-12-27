# SPDX-License-Identifier: Apache-2.0
"""The live object graph for one server process."""

from __future__ import annotations

import json
import logging
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

import httpx

from pinedaview.broadcast import Broadcaster
from pinedaview.cameras import CameraService
from pinedaview.cards import CardRegistry, build_providers
from pinedaview.clock_video import ClockVideo
from pinedaview.config import Settings
from pinedaview.connections import load_connections
from pinedaview.games import GameLibrary
from pinedaview.glance import GlanceService
from pinedaview.google_oauth import PendingAuthStore
from pinedaview.household import HouseholdPrefs, load_household, save_household
from pinedaview.image_proxy import ImageProxy
from pinedaview.media_control import MediaControl
from pinedaview.mqtt import MqttBridge
from pinedaview.music_videos import MusicVideoService, read_ma_token
from pinedaview.now_showing import NowShowingStore
from pinedaview.photos import PhotoStore
from pinedaview.providers import Provider, Scheduler
from pinedaview.registry import Registry
from pinedaview.secrets import SecretStore
from pinedaview.state import StateController
from pinedaview.stores import StoreRegistry
from pinedaview.sun import SunScheduler
from pinedaview.takeover import ALARM_SECONDS, AlarmTakeover, TakeoverService
from pinedaview.timers import Timer, TimerService
from pinedaview.view import CLOCK_STORES
from pinedaview.voice_fallback import VoiceFallbackService
from pinedaview.wallpaper import WallpaperStore

logger = logging.getLogger(__name__)

AWAKE_TTL_S = 90.0
"""A screen showing its dashboard says so every 30 s (POST /api/display/awake);
this long after the last word, the cards count as off screen again."""


def _load_card_settings(settings: Settings, cards: CardRegistry) -> dict[str, dict[str, Any]]:
    defaults = {
        manifest.id: dict(manifest.setting_defaults())
        for manifest in cards.all()
        if manifest.settings
    }
    path = settings.state_dir / "card_settings.json"
    try:
        saved: object = json.loads(path.read_text())
    except (OSError, json.JSONDecodeError):
        saved = {}
    if isinstance(saved, dict):
        for card_id, values in saved.items():
            if isinstance(values, dict):
                defaults.setdefault(card_id, {}).update(values)
    return defaults


@dataclass
class Runtime:
    settings: Settings
    stores: StoreRegistry
    devices: Registry
    broadcaster: Broadcaster
    state: StateController
    timers: TimerService
    takeover: TakeoverService
    cameras: CameraService
    sun: SunScheduler
    secrets: SecretStore
    photos: PhotoStore
    wallpaper: WallpaperStore
    cards: CardRegistry
    http: httpx.AsyncClient
    images: ImageProxy
    card_settings: dict[str, dict[str, Any]] = field(default_factory=dict)
    household: HouseholdPrefs = field(default_factory=HouseholdPrefs)
    provider_override: list[Provider] | None = None
    mqtt: MqttBridge | None = None
    on_playing: Callable[[bool], None] | None = None
    """Kept so a bridge rebuilt from Settings → Connect reports the same way."""
    oauth_pending: PendingAuthStore = field(default_factory=PendingAuthStore)
    now_showing: NowShowingStore = field(default_factory=NowShowingStore)
    scheduler: Scheduler = field(init=False)
    voice_fallback: VoiceFallbackService = field(init=False)
    glance: GlanceService = field(init=False)
    music_videos: MusicVideoService = field(init=False)
    clock_video: ClockVideo = field(init=False)
    games: GameLibrary = field(init=False)
    media: MediaControl | None = field(init=False, default=None)
    awake_at: float = field(init=False, default=float("-inf"))
    """time.monotonic() of the last "dashboard is up" from a screen."""

    def resolve_cards(self) -> None:
        self.cards.resolve(
            settings=self.settings,
            secrets=self.secrets,
            mqtt_connected=self.mqtt.connected if self.mqtt is not None else False,
            has_photos=self.photos.count() > 0,
        )
        self.scheduler.sync()

    def __post_init__(self) -> None:
        self.cards.resolve(
            settings=self.settings,
            secrets=self.secrets,
            has_photos=self.photos.count() > 0,
        )
        source = (
            self.provider_override
            if self.provider_override is not None
            else (lambda: build_providers(self.cards))
        )
        self.scheduler = Scheduler(
            self.settings,
            self.stores,
            source,
            secrets=self.secrets,
            card_settings=self.card_settings,
            client=self.http,
            idle=self.cards_idle,
            always=CLOCK_STORES,
        )
        self.stores.on_change(lambda key: self.broadcaster.publish({"type": "store", "key": key}))
        self.voice_fallback = VoiceFallbackService(self.settings, self.timers, self.http)
        self.glance = GlanceService(self.settings, self.stores, self.http, lambda: self.household)
        self.music_videos = MusicVideoService(self.settings, self.stores, lambda: self.household)
        self.music_videos.start_listening()
        self.clock_video = ClockVideo(self.settings.clock_video.dir)
        self.games = GameLibrary(self.settings.games, self.settings.state_dir)
        mv = self.settings.music_videos
        ma_token = read_ma_token(mv)
        if mv.music_assistant_url and ma_token:
            self.media = MediaControl(mv.music_assistant_url, mv.music_assistant_player, ma_token)
        if self.mqtt is not None:
            self.mqtt.on_ready = self.resolve_cards

    async def cards_idle(self) -> bool:
        """Whether no screen shows the cards: the Photo Clock is held and no
        screen has peeked past it (or opened Settings) lately. Card-only feeds
        then poll hourly (Scheduler, DECISIONS 0054)."""
        if time.monotonic() - self.awake_at < AWAKE_TTL_S:
            return False
        display = await self.devices.display()
        return bool(display.night_clock and display.night_clock_hold)

    def note_awake(self) -> None:
        """A screen shows its dashboard: feeds back to their own pace, and any
        that idled past it poll now."""
        was_idle = time.monotonic() - self.awake_at >= AWAKE_TTL_S
        self.awake_at = time.monotonic()
        if was_idle:
            self.scheduler.wake()

    async def reconnect_mqtt(self) -> None:
        """Swap in a bridge for the broker ``settings.mqtt`` now names — or
        none, once it's turned off."""
        if self.mqtt is not None:
            await self.mqtt.stop()
            self.mqtt = None
        if self.settings.mqtt.enabled:
            self.mqtt = MqttBridge(
                self.settings.mqtt,
                self.stores,
                on_playing=self.on_playing,
                on_ready=self.resolve_cards,
            )
            await self.mqtt.start()
        self.resolve_cards()

    def save_household(self) -> None:
        save_household(self.settings, self.household)

    def save_card_settings(self) -> None:
        path = self.settings.state_dir / "card_settings.json"
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(self.card_settings))
        except OSError as exc:
            logger.error("could not persist card settings: %s", exc)


def build_runtime(
    settings: Settings,
    *,
    cards: CardRegistry | None = None,
    providers: list[Provider] | None = None,
) -> Runtime:
    broadcaster = Broadcaster()
    household = load_household(settings)  # before anything reads settings
    load_connections(settings)
    secrets = SecretStore(settings.state_dir)
    registry = cards or CardRegistry.load(settings.cards_dir, set(settings.disabled_cards))
    photos = PhotoStore(settings.photos_dir)
    wallpaper = WallpaperStore(settings.state_dir)
    stores = StoreRegistry()
    state = StateController(settings.countdown)

    def _on_playing(playing: bool) -> None:
        state.playing = playing
        broadcaster.publish({"type": "state", "playing": playing})

    def _voice_level(event: dict[str, Any]) -> None:
        broadcaster.publish({**event, "type": "voice_level"})

    mqtt = (
        MqttBridge(settings.mqtt, stores, on_playing=_on_playing, on_voice_level=_voice_level)
        if settings.mqtt.enabled
        else None
    )

    takeover = TakeoverService(broadcaster)

    def _ring(timer: Timer) -> None:
        if timer.kind in ("alarm", "reminder"):
            label = timer.label[:1].upper() + timer.label[1:]  # a reminder's "call mom"
            card = AlarmTakeover(kind="alarm", label=label, fires_at=timer.fires_at)
            takeover.show(card, ALARM_SECONDS)

    timers = TimerService(broadcaster, on_fire=_ring)
    http = httpx.AsyncClient(timeout=settings.providers.http_timeout_s)

    return Runtime(
        settings=settings,
        stores=stores,
        devices=Registry(settings.api.db_path),
        broadcaster=broadcaster,
        state=state,
        timers=timers,
        takeover=takeover,
        cameras=CameraService(settings.cameras, takeover, http),
        sun=SunScheduler(settings, stores, broadcaster),
        secrets=secrets,
        photos=photos,
        wallpaper=wallpaper,
        cards=registry,
        http=http,
        images=ImageProxy(takeover, disk=settings.state_dir / "image_cache"),
        card_settings=_load_card_settings(settings, registry),
        household=household,
        provider_override=providers,
        mqtt=mqtt,
        on_playing=_on_playing,
    )

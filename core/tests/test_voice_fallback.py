# SPDX-License-Identifier: Apache-2.0
from __future__ import annotations

import io
import wave
from datetime import datetime

import httpx

from pinedaview.broadcast import Broadcaster
from pinedaview.config import Settings
from pinedaview.timers import TimerService
from pinedaview.voice_fallback import AudioCacheComposer, VoiceFallbackService


def test_audio_cache_composer_produces_valid_wav() -> None:
    composer = AudioCacheComposer()
    wav_bytes = composer.compose_timer_set(300)

    assert len(wav_bytes) > 44
    with wave.open(io.BytesIO(wav_bytes), "rb") as r:
        assert r.getnchannels() == 1
        assert r.getsampwidth() == 2
        assert r.getframerate() == 16000
        assert r.getnframes() > 0

    cancel_wav = composer.compose_timer_cancel()
    with wave.open(io.BytesIO(cancel_wav), "rb") as r:
        assert r.getframerate() == 16000

    time_wav = composer.compose_time_reply(datetime.now())
    with wave.open(io.BytesIO(time_wav), "rb") as r:
        assert r.getframerate() == 16000

    notice_wav = composer.compose_offline_notice()
    with wave.open(io.BytesIO(notice_wav), "rb") as r:
        assert r.getframerate() == 16000


def test_parse_timer_intents() -> None:
    svc = VoiceFallbackService(Settings(), TimerService(Broadcaster()), httpx.AsyncClient())

    i1 = svc.parse_intent("set a timer for 10 minutes")
    assert i1.kind == "timer_set" and i1.seconds == 600.0 and i1.name is None

    i2 = svc.parse_intent("5 minute timer")
    assert i2.kind == "timer_set" and i2.seconds == 300.0

    i3 = svc.parse_intent("set a pasta timer for 8 minutes")
    assert i3.kind == "timer_set" and i3.seconds == 480.0 and i3.name == "pasta"

    i4 = svc.parse_intent("timer for 30 seconds")
    assert i4.kind == "timer_set" and i4.seconds == 30.0

    i5 = svc.parse_intent("start an hour timer")
    assert i5.kind == "timer_set" and i5.seconds == 3600.0

    i6 = svc.parse_intent("set a timer for half an hour")
    assert i6.kind == "timer_set" and i6.seconds == 1800.0


def test_parse_time_and_alarm_intents() -> None:
    svc = VoiceFallbackService(Settings(), TimerService(Broadcaster()), httpx.AsyncClient())

    t1 = svc.parse_intent("what time is it?")
    assert t1.kind == "time_query"

    t2 = svc.parse_intent("what's the time")
    assert t2.kind == "time_query"

    a1 = svc.parse_intent("set an alarm for 7:30 am")
    assert a1.kind == "alarm_set" and a1.hour == 7 and a1.minute == 30 and a1.ampm == "am"

    s1 = svc.parse_intent("stop the alarm")
    assert s1.kind == "stop"

    c1 = svc.parse_intent("cancel the timer")
    assert c1.kind == "timer_cancel"

    u1 = svc.parse_intent("what is the weather in Paris?")
    assert u1.kind == "offline_notice"


async def test_health_monitoring_and_fallback_activation() -> None:
    settings = Settings()
    settings.antigua.url = "http://primary.test"
    settings.antigua.fallback_url = "http://fallback.test"

    # 1. Primary is healthy -> fallback not active
    def handle_both_healthy(_req: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"status": "ok"})

    client1 = httpx.AsyncClient(transport=httpx.MockTransport(handle_both_healthy))
    svc1 = VoiceFallbackService(settings, TimerService(Broadcaster()), client1)
    status1 = await svc1.check_health()
    assert status1.primary_healthy is True and status1.active is False

    # 2. Primary down, standby up -> fallback not active
    def handle_primary_down(req: httpx.Request) -> httpx.Response:
        if "primary" in str(req.url):
            return httpx.Response(503, json={"error": "down"})
        return httpx.Response(200, json={"status": "ok"})

    client2 = httpx.AsyncClient(transport=httpx.MockTransport(handle_primary_down))
    svc2 = VoiceFallbackService(settings, TimerService(Broadcaster()), client2)
    status2 = await svc2.check_health()
    assert (
        status2.primary_healthy is False
        and status2.fallback_healthy is True
        and status2.active is False
    )

    # 3. Both primary and standby down -> fallback ACTIVE
    def handle_all_down(_req: httpx.Request) -> httpx.Response:
        return httpx.Response(503, json={"error": "outage"})

    client3 = httpx.AsyncClient(transport=httpx.MockTransport(handle_all_down))
    svc3 = VoiceFallbackService(settings, TimerService(Broadcaster()), client3)
    status3 = await svc3.check_health()
    assert (
        status3.primary_healthy is False
        and status3.fallback_healthy is False
        and status3.active is True
    )


async def test_handle_command_execution() -> None:
    settings = Settings()
    timers = TimerService(Broadcaster())
    client = httpx.AsyncClient(transport=httpx.MockTransport(lambda _req: httpx.Response(503)))
    svc = VoiceFallbackService(settings, timers, client)

    # Timer execution
    res1 = await svc.handle_command("set a timer for 5 minutes", force_offline=True)
    assert res1.handled is True
    assert "Timer set for 5 minutes" in res1.reply_text
    assert len(timers.list()) == 1
    assert timers.list()[0].label == "5 minute timer"

    # Time check execution
    res2 = await svc.handle_command("what time is it", force_offline=True)
    assert res2.handled is True
    assert "The time is" in res2.reply_text

    # Timer cancel execution
    res3 = await svc.handle_command("cancel timer", force_offline=True)
    assert res3.handled is True
    assert len(timers.list()) == 0

    # Offline notice for complex queries
    res4 = await svc.handle_command("tell me about Mars", force_offline=True)
    assert res4.handled is False
    assert "Antigua is currently offline" in res4.reply_text

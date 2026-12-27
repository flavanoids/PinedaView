# SPDX-License-Identifier: Apache-2.0
"""The API's routes, one module per area of the display."""

from __future__ import annotations

from pinedaview.routes import (
    calendar,
    clock_video,
    config,
    control,
    display,
    games,
    media,
    music_videos,
    now_showing,
    pages,
    photos,
    recipes,
    system,
    takeover,
    themes,
    timers,
    voice,
)

# In the order they were registered before the split (route matching is
# first match wins).
ROUTERS = (
    system.router,
    pages.router,
    display.router,
    calendar.router,
    config.router,
    themes.router,
    control.router,
    timers.router,
    voice.router,
    takeover.router,
    games.router,
    media.router,
    music_videos.router,
    recipes.router,
    now_showing.router,
    photos.router,
    clock_video.router,
)

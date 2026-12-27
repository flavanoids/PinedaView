# SPDX-License-Identifier: Apache-2.0
"""Air quality — Open-Meteo, keyless. Follows the weather location by reading
its resolved coordinates out of the ``weather`` store."""

from __future__ import annotations

from typing import Any

from pinedaview.config import ProviderConfig
from pinedaview.providers.base import Provider, ProviderContext, ProviderError

_URL = (
    "https://air-quality-api.open-meteo.com/v1/air-quality"
    "?latitude={lat:.4f}&longitude={lon:.4f}"
    "&current=us_aqi,pm2_5,pm10,ozone"
)


class AirQualityProvider(Provider):
    key = "airQuality"

    def _default_interval_s(self, cfg: ProviderConfig) -> int:
        return cfg.air_quality_interval_s

    async def poll(self, ctx: ProviderContext) -> dict[str, Any] | None:
        coords = ctx.home_point()
        if coords is None:
            return None
        data = await ctx.fetch_json(_URL.format(lat=coords[0], lon=coords[1]))
        current = data.get("current") if isinstance(data, dict) else None
        if not isinstance(current, dict):
            raise ProviderError("no 'current' block in Open-Meteo response")
        return {
            "usAqi": current.get("us_aqi"),
            "pm25": current.get("pm2_5"),
            "pm10": current.get("pm10"),
            "ozone": current.get("ozone"),
        }

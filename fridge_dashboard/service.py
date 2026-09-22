"""Aggregate independently cached dashboard providers."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from typing import Any

from .cache import LastGoodCache
from .config import LOCATION_NAME, WEATHER_CACHE_SECONDS
from .transit import TransitProvider
from .weather import WeatherClient


class DashboardService:
    def __init__(
        self,
        weather_client: WeatherClient,
        transit_provider: TransitProvider,
        *,
        weather_cache: LastGoodCache[dict[str, Any]] | None = None,
    ) -> None:
        self._weather_client = weather_client
        self._transit_provider = transit_provider
        self._weather_cache = weather_cache or LastGoodCache(WEATHER_CACHE_SECONDS)

    def snapshot(self) -> dict[str, Any]:
        with ThreadPoolExecutor(max_workers=2) as executor:
            weather_future = executor.submit(
                self._weather_cache.get, self._weather_client.fetch
            )
            transit_future = executor.submit(self._transit_provider.get_all)
            weather_result = weather_future.result()
            transit = transit_future.result()

        weather = {
            "status": weather_result.status,
            "updated_at": (
                weather_result.updated_at.isoformat() if weather_result.updated_at else None
            ),
            "data": weather_result.value,
        }
        return {
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "location": LOCATION_NAME,
            "weather": weather,
            "transit": transit,
        }

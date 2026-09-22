"""Application configuration that is safe to expose to the frontend."""

from __future__ import annotations

from dataclasses import dataclass


LOCATION_NAME = "Sutton Place"
WEATHER_LATITUDE = 40.7587
WEATHER_LONGITUDE = -73.9642
TIMEZONE_NAME = "America/New_York"


@dataclass(frozen=True, slots=True)
class StopConfig:
    code: str
    label: str
    direction: str
    walk_minutes: int


STOPS = (
    StopConfig("401704", "Uptown", "Uptown", 5),
    StopConfig("402222", "Westside", "Westbound", 5),
    StopConfig("401765", "Downtown", "Downtown SBS", 8),
    StopConfig("405387", "Downtown", "Downtown Local", 8),
)

# Nearby physical stops that should share one card on the dashboard.
STOP_DISPLAY_GROUPS = (
    ("401704",),
    ("401765", "405387"),
    ("402222",),
)

WEATHER_CACHE_SECONDS = 600
TRANSIT_CACHE_SECONDS = 20
ADVICE_HOURS = 12

from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from fridge_dashboard.weather import WeatherProviderError, condition_for, normalize_weather


NY = ZoneInfo("America/New_York")


def weather_payload():
    start = datetime(2026, 8, 30, 20)
    times = [(start + timedelta(hours=hour)).isoformat(timespec="minutes") for hour in range(14)]
    return {
        "current": {
            "time": "2026-08-30T20:15",
            "temperature_2m": 76.2,
            "apparent_temperature": 78.1,
            "precipitation": 0,
            "weather_code": 2,
            "wind_speed_10m": 7.8,
            "wind_gusts_10m": 12.2,
            "uv_index": 1.2,
        },
        "hourly": {
            "time": times,
            "temperature_2m": [76, 75, 73, 71, 69, 67, 65, 63, 61, 60, 59, 58, 57, 40],
            "apparent_temperature": [78, 77, 74, 72, 70, 68, 66, 64, 62, 61, 60, 58, 56, 39],
            "precipitation_probability": [5, 10, 20, 42, 35, 10, 5, 5, 0, 0, 5, 15, 60, 99],
            "precipitation": [0, 0, 0.01, 0.03, 0.01, 0, 0, 0, 0, 0, 0, 0, 0.04, 1],
            "snowfall": [0] * len(times),
            "weather_code": [2, 2, 3, 61, 61, 3, 2, 1, 0, 0, 1, 2, 61, 65],
            "uv_index": [1.2, 0.5, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0],
            "wind_gusts_10m": [12, 13, 14, 26, 23, 20, 18, 15, 12, 10, 9, 8, 16, 35],
        },
        "daily": {
            "time": ["2026-08-30", "2026-08-31"],
            "weather_code": [61, 1],
            "temperature_2m_max": [82.4, 79.1],
            "temperature_2m_min": [67.1, 61.3],
            "apparent_temperature_max": [86, 80],
            "apparent_temperature_min": [68, 60],
            "precipitation_probability_max": [42, 10],
            "precipitation_sum": [0.05, 0],
            "uv_index_max": [7.1, 6.8],
            "sunrise": ["2026-08-30T06:20", "2026-08-31T06:21"],
            "sunset": ["2026-08-30T19:31", "2026-08-31T19:29"],
            "wind_gusts_10m_max": [26, 18],
        },
    }


def test_weather_normalization_uses_twelve_hour_window_across_midnight():
    result = normalize_weather(
        weather_payload(), now=datetime(2026, 8, 30, 20, 15, tzinfo=NY)
    )
    assert result["current"]["temperature_f"] == 76
    assert result["current"]["condition"] == "Partly cloudy"
    assert result["today"]["high_f"] == 82
    assert result["next_12_hours"]["maximum_precipitation_probability"] == 60
    assert result["next_12_hours"]["minimum_feels_like_f"] == 56
    assert result["advice"]["umbrella"]["level"] == "take"
    assert "Wind-resistant outer layer" in result["advice"]["clothing"]["detail"]
    assert len(result["timeline"]) == 4
    assert result["timeline"][-1]["time"] == "2026-08-31T08:00:00-04:00"


def test_weather_requires_current_temperature():
    payload = weather_payload()
    del payload["current"]["temperature_2m"]
    with pytest.raises(WeatherProviderError):
        normalize_weather(payload, now=datetime(2026, 8, 30, 20, 15, tzinfo=NY))


def test_condition_fallback_and_mapping():
    assert condition_for(95) == ("Thunderstorms", "storm")
    assert condition_for(999) == ("Unknown", "cloud")

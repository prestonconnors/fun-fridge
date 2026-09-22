"""Open-Meteo client and response normalization."""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any, Callable
from zoneinfo import ZoneInfo

import requests

from .advice import build_advice
from .config import ADVICE_HOURS, TIMEZONE_NAME, WEATHER_LATITUDE, WEATHER_LONGITUDE


OPEN_METEO_URL = "https://api.open-meteo.com/v1/forecast"
REQUEST_TIMEOUT = (2, 5)


WMO_CONDITIONS: dict[int, tuple[str, str]] = {
    0: ("Clear", "sun"),
    1: ("Mostly clear", "sun"),
    2: ("Partly cloudy", "partly-cloudy"),
    3: ("Overcast", "cloud"),
    45: ("Fog", "fog"),
    48: ("Freezing fog", "fog"),
    51: ("Light drizzle", "rain"),
    53: ("Drizzle", "rain"),
    55: ("Heavy drizzle", "rain"),
    56: ("Freezing drizzle", "rain"),
    57: ("Freezing drizzle", "rain"),
    61: ("Light rain", "rain"),
    63: ("Rain", "rain"),
    65: ("Heavy rain", "rain"),
    66: ("Freezing rain", "rain"),
    67: ("Freezing rain", "rain"),
    71: ("Light snow", "snow"),
    73: ("Snow", "snow"),
    75: ("Heavy snow", "snow"),
    77: ("Snow grains", "snow"),
    80: ("Rain showers", "rain"),
    81: ("Rain showers", "rain"),
    82: ("Heavy showers", "rain"),
    85: ("Snow showers", "snow"),
    86: ("Heavy snow showers", "snow"),
    95: ("Thunderstorms", "storm"),
    96: ("Thunderstorms with hail", "storm"),
    99: ("Thunderstorms with hail", "storm"),
}


class WeatherProviderError(RuntimeError):
    pass


class WeatherClient:
    def __init__(self, *, get: Callable[..., Any] = requests.get) -> None:
        self._get = get

    def fetch(self, *, now: datetime | None = None) -> dict[str, Any]:
        payload = self._fetch_json()
        return normalize_weather(payload, now=now)

    def _fetch_json(self) -> dict[str, Any]:
        params = {
            "latitude": WEATHER_LATITUDE,
            "longitude": WEATHER_LONGITUDE,
            "timezone": TIMEZONE_NAME,
            "temperature_unit": "fahrenheit",
            "wind_speed_unit": "mph",
            "precipitation_unit": "inch",
            "forecast_days": 2,
            "current": (
                "temperature_2m,apparent_temperature,precipitation,rain,showers,"
                "snowfall,weather_code,wind_speed_10m,wind_gusts_10m,is_day,uv_index"
            ),
            "hourly": (
                "temperature_2m,apparent_temperature,precipitation_probability,"
                "precipitation,snowfall,weather_code,uv_index,wind_gusts_10m"
            ),
            "daily": (
                "weather_code,temperature_2m_max,temperature_2m_min,"
                "apparent_temperature_max,apparent_temperature_min,"
                "precipitation_probability_max,precipitation_sum,uv_index_max,"
                "sunrise,sunset,wind_gusts_10m_max"
            ),
        }
        last_error: Exception | None = None
        for _attempt in range(2):
            try:
                response = self._get(OPEN_METEO_URL, params=params, timeout=REQUEST_TIMEOUT)
                response.raise_for_status()
                payload = response.json()
                if not isinstance(payload, dict) or payload.get("error"):
                    raise WeatherProviderError("Invalid Open-Meteo response")
                return payload
            except Exception as exc:
                last_error = exc
        raise WeatherProviderError("Open-Meteo request failed") from last_error


def normalize_weather(payload: dict[str, Any], *, now: datetime | None = None) -> dict[str, Any]:
    timezone = ZoneInfo(TIMEZONE_NAME)
    local_now = now.astimezone(timezone) if now else datetime.now(timezone)
    current = payload.get("current") or {}
    hourly = payload.get("hourly") or {}
    daily = payload.get("daily") or {}

    current_feels = _number(current.get("apparent_temperature"))
    current_temp = _number(current.get("temperature_2m"))
    if current_feels is None or current_temp is None:
        raise WeatherProviderError("Current temperature is missing")

    hourly_rows = _hourly_rows(hourly, timezone)
    window_start = local_now.replace(minute=0, second=0, microsecond=0)
    window_end = local_now + timedelta(hours=ADVICE_HOURS)
    window = [row for row in hourly_rows if window_start <= row["time"] <= window_end]
    if not window:
        raise WeatherProviderError("Hourly forecast window is missing")

    probability = max(_numbers(row.get("precipitation_probability") for row in window), default=0.0)
    forecast_precipitation = sum(_numbers(row.get("precipitation") for row in window))
    minimum_feels = min(_numbers(row.get("apparent_temperature") for row in window), default=current_feels)
    maximum_gust = max(
        [_number(current.get("wind_gusts_10m")) or 0.0]
        + _numbers(row.get("wind_gusts_10m") for row in window)
    )
    current_uv = _number(current.get("uv_index"))
    maximum_uv = max(
        ([current_uv] if current_uv is not None else [])
        + _numbers(row.get("uv_index") for row in window),
        default=0.0,
    )
    current_precipitation = _number(current.get("precipitation")) or 0.0

    today_index = _daily_index(daily.get("time") or [], local_now.date().isoformat())
    current_condition = condition_for(current.get("weather_code"))
    today_condition = condition_for(_daily_value(daily, "weather_code", today_index))
    timeline = _timeline(window)

    advice = build_advice(
        current_feels_like=current_feels,
        minimum_feels_like=minimum_feels,
        maximum_precipitation_probability=probability,
        current_precipitation=current_precipitation,
        forecast_precipitation=forecast_precipitation,
        maximum_uv=maximum_uv,
        maximum_gust_mph=maximum_gust,
    )

    return {
        "current": {
            "temperature_f": round(current_temp),
            "feels_like_f": round(current_feels),
            "condition": current_condition[0],
            "icon": current_condition[1],
            "wind_mph": round(_number(current.get("wind_speed_10m")) or 0.0),
            "gust_mph": round(_number(current.get("wind_gusts_10m")) or 0.0),
            "precipitation_in": round(current_precipitation, 2),
            "uv_index": round(current_uv if current_uv is not None else maximum_uv, 1),
            "observed_at": str(current.get("time") or local_now.isoformat()),
        },
        "today": {
            "condition": today_condition[0],
            "icon": today_condition[1],
            "high_f": _rounded_daily(daily, "temperature_2m_max", today_index),
            "low_f": _rounded_daily(daily, "temperature_2m_min", today_index),
            "feels_high_f": _rounded_daily(daily, "apparent_temperature_max", today_index),
            "feels_low_f": _rounded_daily(daily, "apparent_temperature_min", today_index),
            "precipitation_probability": _rounded_daily(
                daily, "precipitation_probability_max", today_index
            ),
            "precipitation_in": _daily_value(daily, "precipitation_sum", today_index),
            "uv_max": _daily_value(daily, "uv_index_max", today_index),
            "sunrise": _daily_value(daily, "sunrise", today_index),
            "sunset": _daily_value(daily, "sunset", today_index),
        },
        "next_12_hours": {
            "maximum_precipitation_probability": round(probability),
            "precipitation_in": round(forecast_precipitation, 2),
            "minimum_feels_like_f": round(minimum_feels),
            "maximum_uv": round(maximum_uv, 1),
            "maximum_gust_mph": round(maximum_gust),
        },
        "timeline": timeline,
        "advice": advice,
    }


def condition_for(value: Any) -> tuple[str, str]:
    code = int(_number(value) or 0)
    return WMO_CONDITIONS.get(code, ("Unknown", "cloud"))


def _hourly_rows(hourly: dict[str, Any], timezone: ZoneInfo) -> list[dict[str, Any]]:
    times = hourly.get("time") or []
    fields = (
        "temperature_2m",
        "apparent_temperature",
        "precipitation_probability",
        "precipitation",
        "snowfall",
        "weather_code",
        "uv_index",
        "wind_gusts_10m",
    )
    rows: list[dict[str, Any]] = []
    for index, raw_time in enumerate(times):
        try:
            parsed = datetime.fromisoformat(str(raw_time))
        except ValueError:
            continue
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone)
        row: dict[str, Any] = {"time": parsed}
        for field in fields:
            values = hourly.get(field) or []
            row[field] = values[index] if index < len(values) else None
        rows.append(row)
    return rows


def _timeline(window: list[dict[str, Any]]) -> list[dict[str, Any]]:
    if len(window) <= 4:
        selected = window
    else:
        last_index = len(window) - 1
        selected = [window[round(position * last_index / 3)] for position in range(4)]
    result = []
    for row in selected:
        condition = condition_for(row.get("weather_code"))
        result.append(
            {
                "time": row["time"].isoformat(),
                "temperature_f": round(_number(row.get("temperature_2m")) or 0.0),
                "precipitation_probability": round(
                    _number(row.get("precipitation_probability")) or 0.0
                ),
                "condition": condition[0],
                "icon": condition[1],
            }
        )
    return result


def _daily_index(times: list[Any], target: str) -> int:
    try:
        return [str(value) for value in times].index(target)
    except ValueError:
        return 0


def _daily_value(daily: dict[str, Any], field: str, index: int) -> Any:
    values = daily.get(field) or []
    return values[index] if index < len(values) else None


def _rounded_daily(daily: dict[str, Any], field: str, index: int) -> int | None:
    value = _number(_daily_value(daily, field, index))
    return round(value) if value is not None else None


def _number(value: Any) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _numbers(values: Any) -> list[float]:
    return [number for value in values if (number := _number(value)) is not None]

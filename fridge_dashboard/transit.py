"""MTA Bus Time SIRI client and stop-specific caches."""

from __future__ import annotations

import math
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Callable
from zoneinfo import ZoneInfo

import requests

from .cache import LastGoodCache
from .config import STOP_DISPLAY_GROUPS, STOPS, TIMEZONE_NAME, TRANSIT_CACHE_SECONDS, StopConfig


MTA_STOP_MONITORING_URL = "https://bustime.mta.info/api/siri/stop-monitoring.json"
REQUEST_TIMEOUT = (2, 5)


class TransitProviderError(RuntimeError):
    pass


class TransitClient:
    def __init__(
        self,
        api_key_path: str,
        *,
        get: Callable[..., Any] = requests.get,
    ) -> None:
        self._api_key_path = Path(api_key_path)
        self._get = get

    def fetch_stop(self, stop: StopConfig, *, now: datetime | None = None) -> dict[str, Any]:
        api_key = self._read_key()
        payload = self._fetch_json(api_key, stop.code)
        return normalize_stop(payload, stop, now=now)

    def _read_key(self) -> str:
        try:
            key = self._api_key_path.read_text(encoding="utf-8").strip()
        except OSError as exc:
            raise TransitProviderError("MTA key file is unavailable") from exc
        if not key:
            raise TransitProviderError("MTA key file is empty")
        return key

    def _fetch_json(self, api_key: str, stop_code: str) -> dict[str, Any]:
        params = {
            "key": api_key,
            "MonitoringRef": f"MTA_{stop_code}",
            # Request every available candidate. A visit cap can be consumed by
            # buses that are too close to catch or have no timed prediction.
            "StopMonitoringDetailLevel": "minimum",
            "version": 2,
        }
        last_error: Exception | None = None
        for _attempt in range(2):
            try:
                response = self._get(
                    MTA_STOP_MONITORING_URL,
                    params=params,
                    timeout=REQUEST_TIMEOUT,
                )
                response.raise_for_status()
                payload = response.json()
                if not isinstance(payload, dict):
                    raise TransitProviderError("Invalid MTA response")
                return payload
            except Exception as exc:
                last_error = exc
        # Do not include the requests exception: its URL contains the API key.
        raise TransitProviderError(f"MTA request failed for stop {stop_code}") from last_error


class TransitProvider:
    def __init__(
        self,
        client: TransitClient,
        *,
        caches: dict[str, LastGoodCache[dict[str, Any]]] | None = None,
    ) -> None:
        self._client = client
        self._caches = caches or {
            stop.code: LastGoodCache(TRANSIT_CACHE_SECONDS) for stop in STOPS
        }

    def get_all(self) -> dict[str, Any]:
        results: dict[str, dict[str, Any]] = {}
        with ThreadPoolExecutor(max_workers=len(STOPS)) as executor:
            futures = {
                executor.submit(self._get_stop, stop): stop for stop in STOPS
            }
            for future in as_completed(futures):
                stop = futures[future]
                results[stop.code] = future.result()

        ordered = [
            combine_stop_results([results[code] for code in group])
            for group in STOP_DISPLAY_GROUPS
        ]
        available = [item for item in ordered if item["status"] != "unavailable"]
        if not available:
            overall_status = "unavailable"
        elif any(item["status"] != "ok" for item in ordered):
            overall_status = "stale"
        else:
            overall_status = "ok"

        updated_values = [item["updated_at"] for item in available if item.get("updated_at")]
        return {
            "status": overall_status,
            "updated_at": min(updated_values) if updated_values else None,
            "stops": ordered,
        }

    def _get_stop(self, stop: StopConfig) -> dict[str, Any]:
        result = self._caches[stop.code].get(lambda: self._client.fetch_stop(stop))
        value = result.value or {
            "code": stop.code,
            "label": stop.label,
            "direction": stop.direction,
            "walk_minutes": stop.walk_minutes,
            "arrivals": [],
        }
        return {
            **value,
            "status": result.status,
            "updated_at": result.updated_at.isoformat() if result.updated_at else None,
        }


def combine_stop_results(stops: list[dict[str, Any]]) -> dict[str, Any]:
    """Combine adjacent physical stops into one display card."""
    if len(stops) == 1:
        return stops[0]

    available = [stop for stop in stops if stop["status"] != "unavailable"]
    if not available:
        status = "unavailable"
    elif any(stop["status"] != "ok" for stop in stops):
        status = "stale"
    else:
        status = "ok"

    arrivals = [arrival for stop in available for arrival in stop.get("arrivals", [])]
    arrivals.sort(key=lambda item: item["arrival_at"])
    updated_values = [stop["updated_at"] for stop in available if stop.get("updated_at")]
    first = stops[0]
    return {
        "code": "+".join(stop["code"] for stop in stops),
        "label": first["label"],
        "direction": first["label"],
        "walk_minutes": max(stop["walk_minutes"] for stop in stops),
        # Keep later buses for the browser to fill slots as the countdown moves.
        "arrivals": arrivals,
        "status": status,
        "updated_at": min(updated_values) if updated_values else None,
    }


def normalize_stop(
    payload: dict[str, Any],
    stop: StopConfig,
    *,
    now: datetime | None = None,
) -> dict[str, Any]:
    local_timezone = ZoneInfo(TIMEZONE_NAME)
    local_now = now.astimezone(local_timezone) if now else datetime.now(local_timezone)
    deliveries = (
        payload.get("Siri", {})
        .get("ServiceDelivery", {})
        .get("StopMonitoringDelivery", [])
    )
    delivery = _first(deliveries) or {}
    if isinstance(delivery, dict) and delivery.get("ErrorCondition"):
        raise TransitProviderError(f"MTA returned an error for stop {stop.code}")
    visits = delivery.get("MonitoredStopVisit", []) if isinstance(delivery, dict) else []
    visits = visits if isinstance(visits, list) else [visits]
    arrivals: list[dict[str, Any]] = []

    for visit in visits:
        journey = visit.get("MonitoredVehicleJourney", {}) if isinstance(visit, dict) else {}
        journey = _first(journey) if isinstance(journey, list) else journey
        if not isinstance(journey, dict):
            continue
        call = journey.get("MonitoredCall", {})
        call = _first(call) if isinstance(call, list) else call
        if not isinstance(call, dict):
            continue

        raw_arrival = _scalar(call.get("ExpectedArrivalTime")) or _scalar(
            call.get("ExpectedDepartureTime")
        )
        if not raw_arrival:
            continue
        arrival_at = _parse_datetime(str(raw_arrival), local_timezone)
        if arrival_at is None or arrival_at < local_now - timedelta(seconds=60):
            continue

        route = str(_scalar(journey.get("PublishedLineName")) or "Bus")
        destination = str(_scalar(journey.get("DestinationName")) or stop.direction)
        monitored_value = _scalar(journey.get("Monitored"))
        monitored = monitored_value is True or str(monitored_value).lower() == "true"
        eta_minutes = max(0, math.ceil((arrival_at - local_now).total_seconds() / 60))
        if eta_minutes < stop.walk_minutes:
            continue

        arrivals.append(
            {
                "route": route,
                "destination": _short_destination(destination),
                "arrival_at": arrival_at.isoformat(),
                "eta_minutes": eta_minutes,
                "is_live": monitored,
            }
        )

    arrivals.sort(key=lambda item: item["arrival_at"])
    return {
        "code": stop.code,
        "label": stop.label,
        "direction": stop.direction,
        "walk_minutes": stop.walk_minutes,
        "arrivals": arrivals,
    }


def _first(value: Any) -> Any:
    if isinstance(value, list):
        return value[0] if value else None
    return value


def _scalar(value: Any) -> Any:
    while isinstance(value, list):
        value = value[0] if value else None
    if isinstance(value, dict):
        for key in ("value", "Value", "_text"):
            if key in value:
                return _scalar(value[key])
    return value


def _parse_datetime(value: str, timezone_value: ZoneInfo) -> datetime | None:
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone_value)
    return parsed.astimezone(timezone_value)


def _short_destination(value: str) -> str:
    cleaned = " ".join(value.replace("SELECT BUS SERVICE", "SBS").split())
    return cleaned.title().replace("Sbs", "SBS")

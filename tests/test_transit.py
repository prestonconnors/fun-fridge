from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from fridge_dashboard.config import STOPS
from fridge_dashboard.cache import LastGoodCache
import json

import pytest

from fridge_dashboard.transit import (
    TransitClient,
    TransitProvider,
    TransitProviderError,
    combine_stop_results,
    normalize_stop,
)


NY = ZoneInfo("America/New_York")


def visit(route, destination, arrival, *, monitored=True):
    return {
        "MonitoredVehicleJourney": {
            "PublishedLineName": [route],
            "DestinationName": [destination],
            "Monitored": [monitored],
            "MonitoredCall": {
                "ExpectedArrivalTime": arrival.isoformat(),
            },
        }
    }


def payload(visits):
    return {
        "Siri": {
            "ServiceDelivery": {
                "StopMonitoringDelivery": [{"MonitoredStopVisit": visits}]
            }
        }
    }


def test_transit_keeps_later_candidates_after_filtering_uncatchable_buses():
    now = datetime(2026, 8, 30, 20, 0, tzinfo=NY)
    visits = [visit("M15", "EAST HARLEM 125 ST via 1 AV", now - timedelta(minutes=2))]
    for minutes in (3, 8, 14):
        visits.append(visit("M15", "EAST HARLEM 125 ST via 1 AV", now + timedelta(minutes=minutes)))
    for minutes in (5, 11, 20):
        visits.append(
            visit("M15-SBS", "SELECT BUS SERVICE 125 ST via 1 AV", now + timedelta(minutes=minutes))
        )

    result = normalize_stop(payload(visits), STOPS[0], now=now)
    assert len(result["arrivals"]) == 5
    assert [arrival["route"] for arrival in result["arrivals"]] == [
        "M15-SBS",
        "M15",
        "M15-SBS",
        "M15",
        "M15-SBS",
    ]
    assert result["arrivals"][0]["eta_minutes"] == 5
    assert result["arrivals"][0]["destination"].startswith("SBS")
    assert result["arrivals"][0]["is_live"] is True


def test_transit_keeps_replacement_arrivals_for_single_route():
    now = datetime(2026, 8, 30, 20, 0, tzinfo=NY)
    visits = [
        visit("M15-SBS", "SOUTH FERRY via 2 AV", now + timedelta(minutes=minutes))
        for minutes in (5, 8, 12, 16, 20)
    ]
    result = normalize_stop(payload(visits), STOPS[2], now=now)
    assert [arrival["eta_minutes"] for arrival in result["arrivals"]] == [8, 12, 16, 20]


def test_m57_is_included_when_it_is_among_three_shortest_waits():
    now = datetime(2026, 8, 30, 20, 0, tzinfo=NY)
    visits = [
        visit("M31", "CLINTON 11 AV via 57 ST", now + timedelta(minutes=3)),
        visit("M31", "CLINTON 11 AV via 57 ST", now + timedelta(minutes=20)),
        visit("M31", "CLINTON 11 AV via 57 ST", now + timedelta(minutes=40)),
        visit("M57", "WEST SIDE BROADWAY-72 ST", now + timedelta(minutes=7)),
    ]
    result = normalize_stop(payload(visits), STOPS[1], now=now)
    assert [(arrival["route"], arrival["eta_minutes"]) for arrival in result["arrivals"]] == [
        ("M57", 7),
        ("M31", 20),
        ("M31", 40),
    ]


def test_adjacent_downtown_stops_keep_all_candidates_in_arrival_order():
    def stop_result(stop, route, minutes):
        return {
            "code": stop.code,
            "label": stop.label,
            "direction": stop.direction,
            "walk_minutes": stop.walk_minutes,
            "arrivals": [
                {
                    "route": route,
                    "arrival_at": f"2026-08-31T08:{minute:02d}:00-04:00",
                }
                for minute in minutes
            ],
            "status": "ok",
            "updated_at": "2026-08-31T12:00:00+00:00",
        }

    result = combine_stop_results(
        [
            stop_result(STOPS[2], "M15-SBS", [4, 12, 20]),
            stop_result(STOPS[3], "M15", [7, 15, 23]),
        ]
    )

    assert result["code"] == "401765+405387"
    assert result["label"] == "Downtown"
    assert [arrival["route"] for arrival in result["arrivals"]] == [
        "M15-SBS",
        "M15",
        "M15-SBS",
        "M15",
        "M15-SBS",
        "M15",
    ]
    assert [arrival["arrival_at"][14:16] for arrival in result["arrivals"]] == [
        "04", "07", "12", "15", "20", "23",
    ]


def test_cached_provider_retains_replacements_for_all_three_cards():
    now = datetime(2026, 9, 15, 12, tzinfo=NY)
    calls = []

    class FakeClient:
        def fetch_stop(self, stop):
            calls.append(stop.code)
            visits = [
                visit("M31" if stop.code == "402222" else "M15", "Destination",
                      now + timedelta(minutes=stop.walk_minutes + offset))
                for offset in (0, 4, 8, 12, 16)
            ]
            return normalize_stop(payload(visits), stop, now=now)

    caches = {stop.code: LastGoodCache(20, clock=lambda: now) for stop in STOPS}
    provider = TransitProvider(FakeClient(), caches=caches)
    first = provider.get_all()
    now += timedelta(seconds=15)
    cached = provider.get_all()

    assert len(calls) == 4
    assert cached == first
    assert [stop["label"] for stop in cached["stops"]] == ["Uptown", "Downtown", "Westside"]
    assert [len(stop["arrivals"]) for stop in cached["stops"]] == [5, 10, 5]


def test_transit_requests_do_not_cap_candidates_before_walking_filter(tmp_path):
    key_path = tmp_path / "bus_key"
    key_path.write_text("test-key", encoding="utf-8")
    now = datetime(2026, 9, 15, 12, tzinfo=NY)
    visits = [visit("M31", "Westside", now + timedelta(minutes=2)) for _ in range(12)]
    visits += [
        visit("M57", "Westside", now + timedelta(minutes=minutes))
        for minutes in (6, 12, 18, 24)
    ]

    class Response:
        def __init__(self, returned_visits):
            self.returned_visits = returned_visits

        def raise_for_status(self):
            pass

        def json(self):
            return payload(self.returned_visits)

    def get(_url, *, params, timeout):
        return Response(visits[:params.get("MaximumStopVisits")])

    result = TransitClient(str(key_path), get=get).fetch_stop(STOPS[1], now=now)
    assert [arrival["eta_minutes"] for arrival in result["arrivals"]] == [6, 12, 18, 24]
    assert all(arrival["route"] == "M57" for arrival in result["arrivals"])


def test_transit_handles_missing_visits():
    result = normalize_stop(payload([]), STOPS[3], now=datetime(2026, 8, 30, 20, 0, tzinfo=NY))
    assert result["arrivals"] == []


def test_transit_accepts_plain_string_fields():
    now = datetime(2026, 8, 30, 20, 0, tzinfo=NY)
    plain_visit = visit("M31", "CLINTON 11 AV via 57 ST", now + timedelta(minutes=7))
    journey = plain_visit["MonitoredVehicleJourney"]
    journey["PublishedLineName"] = "M31"
    journey["DestinationName"] = "CLINTON 11 AV via 57 ST"
    journey["Monitored"] = True
    result = normalize_stop(payload([plain_visit]), STOPS[1], now=now)
    assert result["arrivals"][0]["route"] == "M31"
    assert result["arrivals"][0]["is_live"] is True


def test_transit_provider_error_never_exposes_key(tmp_path):
    key = "super-secret-test-key"
    key_path = tmp_path / "bus_key"
    key_path.write_text(key, encoding="utf-8")

    def fail_get(_url, **_kwargs):
        raise RuntimeError(f"upstream URL contained {key}")

    client = TransitClient(str(key_path), get=fail_get)
    with pytest.raises(TransitProviderError) as error:
        client.fetch_stop(STOPS[0])

    assert key not in str(error.value)
    assert key not in json.dumps({"error": type(error.value).__name__})


def test_transit_treats_siri_error_as_provider_failure():
    error_payload = {
        "Siri": {
            "ServiceDelivery": {
                "StopMonitoringDelivery": [
                    {"ErrorCondition": {"Description": "Rate limited"}}
                ]
            }
        }
    }
    with pytest.raises(TransitProviderError):
        normalize_stop(error_payload, STOPS[0], now=datetime(2026, 8, 30, 20, 0, tzinfo=NY))

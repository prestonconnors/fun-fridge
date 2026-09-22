from datetime import datetime, timedelta, timezone
from concurrent.futures import ThreadPoolExecutor
from threading import Lock
from time import sleep

from fridge_dashboard.cache import LastGoodCache


class Clock:
    def __init__(self):
        self.now = datetime(2026, 8, 31, tzinfo=timezone.utc)

    def __call__(self):
        return self.now


def test_cache_reuses_fresh_value_then_returns_stale_on_failure():
    clock = Clock()
    cache = LastGoodCache(20, clock=clock)
    calls = 0

    def fetch():
        nonlocal calls
        calls += 1
        return {"calls": calls}

    first = cache.get(fetch)
    clock.now += timedelta(seconds=10)
    second = cache.get(fetch)
    assert first.value == second.value == {"calls": 1}
    assert calls == 1

    clock.now += timedelta(seconds=11)

    def fail():
        raise TimeoutError("provider down")

    stale = cache.get(fail)
    assert stale.status == "stale"
    assert stale.value == {"calls": 1}
    assert stale.error_code == "TimeoutError"


def test_cache_reports_unavailable_without_last_good_value():
    cache = LastGoodCache(20)

    def fail():
        raise ValueError("bad data")

    result = cache.get(fail)
    assert result.status == "unavailable"
    assert result.value is None
    assert result.error_code == "ValueError"


def test_cache_suppresses_concurrent_refreshes():
    cache = LastGoodCache(20)
    call_lock = Lock()
    calls = 0

    def fetch():
        nonlocal calls
        with call_lock:
            calls += 1
        sleep(0.03)
        return "shared"

    with ThreadPoolExecutor(max_workers=5) as executor:
        results = list(executor.map(lambda _index: cache.get(fetch), range(5)))

    assert calls == 1
    assert [result.value for result in results] == ["shared"] * 5

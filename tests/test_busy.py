"""A busy service says so instead of leaving the search waiting."""
import asyncio

import httpx
import pytest

from server import config
from server.errors import RateLimitedError
from server.rate_limiter import TokenBucket
from server.services import locations, weather


def _used_up() -> TokenBucket:
    bucket = TokenBucket(1, 600)  # the next free slot is ten minutes away
    asyncio.run(bucket.try_acquire())
    return bucket


@pytest.mark.parametrize(
    "service,limiter,call",
    [
        (locations, "_rate_limiter", lambda: locations.find_locations(23.6, 58.5, 5, "coastal sunset")),
        (locations, "_destination_rate_limiter", lambda: locations.search_destinations("Busy service test")),
        (weather, "_rate_limiter", lambda: weather.fetch_conditions(23.6, 58.5)),
    ],
    ids=["places", "destinations", "weather"],
)
def test_a_long_queue_is_reported_not_waited_out(service, limiter, call, monkeypatch):
    monkeypatch.setattr(service, limiter, _used_up())
    monkeypatch.setattr(config, "RATE_LIMIT_MAX_WAIT_SECONDS", 0.05, raising=False)

    async def answer_within_five_seconds():
        return await asyncio.wait_for(call(), 5)

    with pytest.raises(RateLimitedError, match="busy"):
        asyncio.run(answer_within_five_seconds())


def test_typing_a_destination_does_not_use_up_searches(monkeypatch):
    # One slot each: the lookups a person makes by typing must not take the search's.
    monkeypatch.setattr(locations, "_rate_limiter", TokenBucket(1, 600))
    monkeypatch.setattr(locations, "_destination_rate_limiter", TokenBucket(1, 600), raising=False)
    monkeypatch.setattr(config, "RATE_LIMIT_MAX_WAIT_SECONDS", 0.05)

    async def no_places(*args):
        return []

    async def no_matches(self, url, **kwargs):
        return httpx.Response(200, json={"features": []}, request=httpx.Request("GET", url))

    monkeypatch.setattr(locations, "_find_photon_locations", no_places)
    monkeypatch.setattr(httpx.AsyncClient, "get", no_matches)

    async def type_then_search():
        await locations.search_destinations("Typing test")
        return await locations.find_locations(23.6, 58.5, 5, "coastal sunset")

    assert asyncio.run(type_then_search()) == []


def test_the_wait_limit_covers_one_refill():
    # A lone request is at most one refill from a free slot; it must not be refused.
    refill = config.LOCATIONS_RATE_LIMIT_PER_SECONDS / config.LOCATIONS_RATE_LIMIT_MAX_CALLS
    assert config.RATE_LIMIT_MAX_WAIT_SECONDS > refill


def test_a_short_queue_is_still_waited_for():
    bucket = TokenBucket(1, 0.05)

    async def twice():
        return [await bucket.acquire(max_wait=1), await bucket.acquire(max_wait=1)]

    assert asyncio.run(twice()) == [True, True]

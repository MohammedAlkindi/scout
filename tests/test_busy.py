"""A busy service says so instead of leaving the search waiting."""
import asyncio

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
    "service,call",
    [
        (locations, lambda: locations.find_locations(23.6, 58.5, 5, "coastal sunset")),
        (locations, lambda: locations.search_destinations("Busy service test")),
        (weather, lambda: weather.fetch_conditions(23.6, 58.5)),
    ],
    ids=["places", "destinations", "weather"],
)
def test_a_long_queue_is_reported_not_waited_out(service, call, monkeypatch):
    monkeypatch.setattr(service, "_rate_limiter", _used_up())
    monkeypatch.setattr(config, "RATE_LIMIT_MAX_WAIT_SECONDS", 0.05, raising=False)

    async def answer_within_five_seconds():
        return await asyncio.wait_for(call(), 5)

    with pytest.raises(RateLimitedError, match="busy"):
        asyncio.run(answer_within_five_seconds())


def test_a_short_queue_is_still_waited_for():
    bucket = TokenBucket(1, 0.05)

    async def twice():
        return [await bucket.acquire(max_wait=1), await bucket.acquire(max_wait=1)]

    assert asyncio.run(twice()) == [True, True]

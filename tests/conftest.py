"""Shared test setup."""

import os

import pytest

# A developer's own diagnostics switch must not decide what the tests see; the
# config reads it at import, so drop it before anything imports the server.
os.environ.pop("SCOUT_DIAGNOSTICS", None)

from server.rate_limiter import TokenBucket  # noqa: E402
from server.services import locations, place_media, weather  # noqa: E402


@pytest.fixture(autouse=True)
def fresh_provider_queues(monkeypatch: pytest.MonkeyPatch) -> None:
    """Each test gets its own outbound limiters, so none waits on (or is told
    Scout is busy because of) another test's searches."""
    for service in (locations, weather):
        monkeypatch.setattr(service, "_rate_limiter", TokenBucket(100, 1.0))
    monkeypatch.setattr(locations, "_destination_rate_limiter", TokenBucket(100, 1.0))


@pytest.fixture(autouse=True)
def no_live_place_media(monkeypatch: pytest.MonkeyPatch, request: pytest.FixtureRequest) -> None:
    """Recommendation tests must not reach Nominatim, Wikidata or Commons.

    The photo lookup runs after ranking for every live recommendation, so it
    is stubbed to find nothing unless a test is marked `live_media_code`
    (the place_media unit tests, which mock HTTP themselves).
    """
    if request.node.get_closest_marker("live_media_code") is not None:
        return

    async def nothing(refs):  # noqa: ANN001
        return {}

    monkeypatch.setattr(place_media, "lookup", nothing)


def pytest_configure(config: pytest.Config) -> None:
    config.addinivalue_line("markers", "live_media_code: run the real place_media code (HTTP still mocked)")

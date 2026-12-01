"""Shared test setup."""

import pytest

from server.services import place_media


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

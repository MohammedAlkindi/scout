"""Linked photos and opening hours for shortlisted places (HTTP mocked)."""

import asyncio

import httpx
import pytest

from server.cache import TTLCache
from server.services import place_media

pytestmark = pytest.mark.live_media_code


@pytest.fixture(autouse=True)
def fresh_state(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(place_media, "_cache", TTLCache())
    monkeypatch.setattr(place_media, "_nominatim_limiter", place_media.TokenBucket(100, 1.0))


def _install(monkeypatch: pytest.MonkeyPatch, respond) -> list[httpx.Request]:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return respond(request)

    original = httpx.AsyncClient
    monkeypatch.setattr(
        place_media.httpx, "AsyncClient", lambda **kwargs: original(transport=httpx.MockTransport(handler), **kwargs)
    )
    return seen


def _commons_page(title: str, artist: str = '<a href="//x">Jane&nbsp;Doe</a>', licence: str = "CC BY-SA 4.0") -> dict:
    return {
        "title": title,
        "imageinfo": [
            {
                "thumburl": "https://thumb.wikimedia.org/wikipedia/commons/thumb/a/ab/X.jpg/960px-X.jpg?utm_source=commons",
                "descriptionurl": f"https://commons.wikimedia.org/wiki/{title.replace(' ', '_')}",
                "extmetadata": {"Artist": {"value": artist}, "LicenseShortName": {"value": licence}},
            }
        ],
    }


def _respond(request: httpx.Request) -> httpx.Response:
    host = request.url.host
    if host == "nominatim.openstreetmap.org":
        return httpx.Response(
            200,
            json=[
                {"osm_type": "relation", "osm_id": 1, "extratags": {"wikimedia_commons": "File:Admiralty_Arch.jpg"}},
                {"osm_type": "way", "osm_id": 2, "extratags": {"wikidata": "Q1254964", "opening_hours": "Mo-Su 06:00-22:00"}},
                {"osm_type": "node", "osm_id": 3, "extratags": {"wikimedia_commons": "Category:Somewhere", "image": "https://example.com/a.jpg"}},
            ],
        )
    if host == "www.wikidata.org":
        return httpx.Response(
            200,
            json={"entities": {"Q1254964": {"claims": {"P18": [{"mainsnak": {"datavalue": {"value": "Horse Guards Parade.jpg"}}}]}}}},
        )
    if host == "commons.wikimedia.org":
        return httpx.Response(
            200,
            json={
                "query": {
                    "normalized": [{"from": "File:Admiralty Arch.jpg", "to": "File:Admiralty Arch.jpg"}],
                    "pages": {
                        "1": _commons_page("File:Admiralty Arch.jpg"),
                        "2": _commons_page("File:Horse Guards Parade.jpg", "Lcw27 , Lucia Wallbank", "CC BY-SA 3.0"),
                    },
                }
            },
        )
    return httpx.Response(404)


def test_follows_only_the_places_own_links_and_credits_the_author(monkeypatch):
    seen = _install(monkeypatch, _respond)
    media = asyncio.run(place_media.lookup([("R", 1), ("W", 2), ("N", 3)]))

    arch = media[("R", 1)]
    assert arch.image_url == "https://thumb.wikimedia.org/wikipedia/commons/thumb/a/ab/X.jpg/960px-X.jpg"
    assert arch.image_attribution == "Jane Doe, CC BY-SA 4.0, Wikimedia Commons"
    assert arch.image_source_url == "https://commons.wikimedia.org/wiki/File:Admiralty_Arch.jpg"
    assert arch.opening_hours is None

    parade = media[("W", 2)]
    assert parade.image_attribution == "Lcw27, Lucia Wallbank, CC BY-SA 3.0, Wikimedia Commons"
    assert parade.opening_hours == "Mo-Su 06:00-22:00"

    # A Commons category is not a photo, and an image hosted elsewhere has no
    # known licence, so neither is shown.
    assert media[("N", 3)].image_url is None

    lookup = seen[0]
    assert lookup.url.params["osm_ids"] == "R1,W2,N3"
    assert lookup.url.params["extratags"] == "1"
    assert "github.com/MohammedAlkindi/scout" in lookup.headers["user-agent"]


def test_results_are_cached_per_place(monkeypatch):
    seen = _install(monkeypatch, _respond)
    asyncio.run(place_media.lookup([("R", 1)]))
    calls = len(seen)
    again = asyncio.run(place_media.lookup([("R", 1)]))
    assert len(seen) == calls
    assert again[("R", 1)].image_url is not None


def test_provider_failure_returns_no_media_instead_of_raising(monkeypatch):
    _install(monkeypatch, lambda request: httpx.Response(503))
    assert asyncio.run(place_media.lookup([("W", 2)])) == {}


def test_slow_provider_is_cut_off_at_the_deadline(monkeypatch):
    async def slow(refs):
        await asyncio.sleep(5)
        return {}

    monkeypatch.setattr(place_media, "_fetch", slow)
    monkeypatch.setattr(place_media.config, "PLACE_MEDIA_DEADLINE_SECONDS", 0.05)
    assert asyncio.run(place_media.lookup([("W", 2)])) == {}


def test_invalid_references_are_ignored(monkeypatch):
    seen = _install(monkeypatch, _respond)
    assert asyncio.run(place_media.lookup([(None, 5), ("X", 1), ("N", 0)])) == {}
    assert seen == []


@pytest.mark.parametrize(
    ("tags", "expected"),
    [
        ({"wikimedia_commons": "File:A_b.jpg"}, "A b.jpg"),
        ({"image": "https://commons.wikimedia.org/wiki/File:Some_place.jpg"}, "Some place.jpg"),
        ({"image": "https://upload.wikimedia.org/wikipedia/commons/a/ab/Pic.jpg"}, "Pic.jpg"),
        ({"image": "https://example.com/pic.jpg"}, None),
        ({"wikimedia_commons": "Category:Things"}, None),
    ],
)
def test_commons_file_from_tags(tags, expected):
    assert place_media.commons_file_from_tags(tags) == expected

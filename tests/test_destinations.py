import asyncio

import httpx
import pytest
from fastapi.testclient import TestClient

from server.api import app
from server.cache import TTLCache
from server.services import locations
from server.errors import UpstreamServiceError


@pytest.fixture(autouse=True)
def cache(monkeypatch):
    monkeypatch.setattr(locations, "_destination_cache", TTLCache())


def install(monkeypatch, respond):
    original = httpx.AsyncClient
    monkeypatch.setattr(locations.httpx, "AsyncClient", lambda **kwargs: original(transport=httpx.MockTransport(respond), **kwargs))


def test_destination_search_validates_results_and_caches_queries(monkeypatch):
    calls = []
    def respond(request):
        calls.append(request)
        return httpx.Response(200, json={"features": [
            {"properties": {"name": "Tampa", "osm_value": "city", "city": "Tampa", "state": "Florida", "country": "United States"}, "geometry": {"type": "Point", "coordinates": [-82.46, 27.95]}},
            {"properties": {"name": "Invalid"}, "geometry": {"type": "Point", "coordinates": [300, 100]}}
        ]})
    install(monkeypatch, respond)
    response = TestClient(app).get("/api/destinations", params={"q": "Tampa"})
    assert response.status_code == 200
    assert response.json()[0]["region"] == "Florida, United States"
    assert response.json()[0]["latitude"] == 27.95
    assert len(response.json()) == 1
    assert asyncio.run(locations.search_destinations("tampa")) == response.json()
    assert len(calls) == 1


def test_destination_search_upstream_failure_is_structured(monkeypatch):
    install(monkeypatch, lambda request: httpx.Response(503))
    response = TestClient(app).get("/api/destinations", params={"q": "Unavailable city"})
    assert response.status_code == 502
    assert response.json()["code"] == "upstream_unavailable"
    assert "coordinates" in response.json()["error"]


def test_destination_search_rejects_short_input_before_upstream(monkeypatch):
    def unexpected(request):
        pytest.fail("invalid input must not call upstream")
    install(monkeypatch, unexpected)
    assert TestClient(app).get("/api/destinations", params={"q": "x"}).status_code == 422


def _feature(name, lng, lat, **props):
    return {"properties": {"name": name, **props}, "geometry": {"type": "Point", "coordinates": [lng, lat]}}


def test_destination_search_drops_transit_duplicates_and_labels_kinds(monkeypatch):
    def respond(request):
        assert request.url.params["limit"] == "12"
        lrt = dict(type="house", osm_key="railway", osm_value="light_rail", city="Jakarta", state="Java", country="Indonesia")
        return httpx.Response(200, json={"features": [
            _feature("Jakarta", 106.83, -6.18, type="city", osm_key="place", osm_value="city", state="Java", country="Indonesia"),
            _feature("Jakarta LRT", 106.90, -6.16, **lrt),
            _feature("Jakarta LRT", 106.85, -6.20, **lrt),
            _feature("Jakarta Kota", 106.81, -6.14, type="house", osm_key="railway", osm_value="station", city="Jakarta", state="Java", country="Indonesia"),
            _feature("Indonesia", 117.89, -2.48, type="country", osm_key="place", osm_value="country", country="Indonesia"),
        ]})
    install(monkeypatch, respond)
    results = TestClient(app).get("/api/destinations", params={"q": "Jakarta"}).json()
    assert [(r["name"], r["kind"], r["region"]) for r in results] == [
        ("Jakarta", "City", "Java, Indonesia"),
        ("Indonesia", "Country", ""),
    ]


def test_destination_search_keeps_same_named_places_apart_and_settlements_first(monkeypatch):
    def respond(request):
        return httpx.Response(200, json={"features": [
            _feature("San Diego", -117.16, 32.72, type="city", osm_key="place", osm_value="city", county="San Diego", state="California", country="United States"),
            _feature("San Diego Zoo", -117.15, 32.74, type="house", osm_key="tourism", osm_value="zoo", city="San Diego", state="California", country="United States"),
            _feature("San Diego", -116.77, 32.96, type="county", osm_key="place", osm_value="county", state="California", country="United States"),
            _feature("San Diego", -98.24, 27.76, type="city", osm_key="place", osm_value="town", state="Texas", country="United States"),
            _feature("San Diego", -117.16, 32.72, type="city", osm_key="place", osm_value="city", state="California", country="United States"),
        ]})
    install(monkeypatch, respond)
    results = TestClient(app).get("/api/destinations", params={"q": "San Diego"}).json()
    assert [(r["name"], r["kind"], r["region"]) for r in results] == [
        ("San Diego", "City", "California, United States"),
        ("San Diego", "County", "California, United States"),
        ("San Diego", "City", "Texas, United States"),
        ("San Diego Zoo", "Place", "San Diego, California, United States"),
    ]


def test_destination_search_labels_numbered_landmarks_as_places(monkeypatch):
    def respond(request):
        return httpx.Response(200, json={"features": [
            _feature("San Diego State University", -117.07, 32.78, type="house", osm_key="amenity", osm_value="university", housenumber="5500", city="San Diego", state="California", country="United States"),
            _feature("1600", -117.1, 32.7, type="house", osm_key="building", osm_value="yes", housenumber="1600", city="San Diego", state="California", country="United States"),
        ]})
    install(monkeypatch, respond)
    kinds = [r["kind"] for r in TestClient(app).get("/api/destinations", params={"q": "San Diego State"}).json()]
    assert kinds == ["Place", "Address"]

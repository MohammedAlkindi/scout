import logging
import re

import httpx
import pytest
from fastapi.testclient import TestClient

from server import config, orchestration
from server.api import app
from server.cache import TTLCache
from server.observability import record_recommendation
from tests.test_weather import _open_meteo_payload


@pytest.mark.parametrize("photon_up", [True, False], ids=["live search", "demo fallback"])
def test_a_search_writes_no_precise_coordinate_to_the_log(monkeypatch, caplog, photon_up) -> None:
    asked: list[str] = []
    viewpoint = {
        "type": "Feature",
        "properties": {"name": "Harbour viewpoint", "osm_type": "N", "osm_id": 1,
                       "osm_key": "tourism", "osm_value": "viewpoint"},
        "geometry": {"type": "Point", "coordinates": [58.40, 23.59]},
    }

    def respond(request: httpx.Request) -> httpx.Response:
        asked.append(str(request.url))
        if request.url.host == "api.open-meteo.com":
            return httpx.Response(200, json=_open_meteo_payload([1796119200 + hour * 3600 for hour in range(30)]))
        if not photon_up:
            return httpx.Response(503)
        return httpx.Response(200, json={"features": [viewpoint]})

    client_class = httpx.AsyncClient
    monkeypatch.setattr(httpx, "AsyncClient",
                        lambda **kwargs: client_class(transport=httpx.MockTransport(respond), **kwargs))
    monkeypatch.setattr(config, "LOCATIONS_PROVIDER", "photon")
    monkeypatch.setattr(orchestration, "_locations_cache", TTLCache())
    monkeypatch.setattr(orchestration, "_conditions_cache", TTLCache())
    caplog.set_level(logging.INFO)

    response = TestClient(app).post("/api/recommendation", json={
        "latitude": 23.5880123, "longitude": 58.3829456, "intent": "sunset views", "radius_miles": 15})

    assert response.status_code == 200
    assert response.json()["demo_mode"] is not photon_up
    assert any("23.5880123" in url for url in asked)  # the providers were given them
    # A timestamp's seconds follow a colon, so they do not match.
    assert not re.search(r"(?<![\d:])(?:23\.58|58\.38)", caplog.text)


def test_diagnostics_is_closed_unless_switched_on() -> None:
    record_recommendation(37.7749, -122.4194, 10, "landscape", 3, False, 120, 90)

    response = TestClient(app).get("/api/diagnostics")

    assert response.status_code == 404
    assert "37.8,-122.4" not in response.text


def test_diagnostics_exposes_safe_process_metrics_when_switched_on(monkeypatch) -> None:
    monkeypatch.setattr(config, "DIAGNOSTICS_ENABLED", True)
    client = TestClient(app)

    client.get("/api/health")
    response = client.get("/api/diagnostics")

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert isinstance(body["counters"], dict)
    assert isinstance(body["recent_events"], list)
    assert "raw_intent" not in response.text
    assert "latitude" not in response.text
    assert "longitude" not in response.text

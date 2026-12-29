from fastapi.testclient import TestClient

from server import config
from server.api import app
from server.observability import record_recommendation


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

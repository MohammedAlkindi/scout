"""Unit tests for Open-Meteo response parsing in server.services.weather."""

import pytest

from server.errors import UpstreamServiceError
from server.services.weather import _parse_utc_offset


def test_utc_offset_comes_from_open_meteo_metadata() -> None:
    assert _parse_utc_offset({"timezone": "Asia/Muscat", "utc_offset_seconds": 14400}) == 14400
    assert _parse_utc_offset({"timezone": "Asia/Kolkata", "utc_offset_seconds": 19800}) == 19800


@pytest.mark.parametrize("data", [{}, {"utc_offset_seconds": None}, {"utc_offset_seconds": "soon"}])
def test_missing_utc_offset_is_an_upstream_error(data: dict) -> None:
    with pytest.raises(UpstreamServiceError):
        _parse_utc_offset(data)


def _open_meteo_payload(times: list, timezone_name: object = "Asia/Jakarta") -> dict:
    return {
        "timezone": timezone_name,
        "utc_offset_seconds": 25200,
        "current": {"time": times[0] + 900 if isinstance(times[0], int) else times[0], "temperature_2m": 82.0, "cloud_cover": 30.0, "wind_speed_10m": 5.0},
        "hourly": {
            "time": times,
            "temperature_2m": [80.0] * len(times),
            "cloud_cover": [30.0] * len(times),
            "wind_speed_10m": [5.0] * len(times),
            "visibility": [16093.44] * len(times),
            "precipitation_probability": [10.0] * len(times),
        },
    }


def test_unix_times_parse_as_utc_and_keep_the_destination_time_zone() -> None:
    from datetime import datetime, timezone

    from server.services.weather import _parse_conditions

    start = int(datetime(2026, 12, 1, 10, 0, tzinfo=timezone.utc).timestamp())
    result = _parse_conditions(_open_meteo_payload([start + hour * 3600 for hour in range(30)]))
    assert result.timezone == "Asia/Jakarta"
    assert result.forecast_24h[0].time == datetime(2026, 12, 1, 10, 0, tzinfo=timezone.utc)
    assert len(result.forecast_24h) == 24
    assert result.current.visibility_miles == pytest.approx(10.0)


def test_iso_times_without_offset_still_read_as_utc() -> None:
    from datetime import datetime, timezone

    from server.services.weather import _parse_conditions

    result = _parse_conditions(_open_meteo_payload(["2026-12-01T10:00", "2026-12-01T11:00"]))
    assert result.forecast_24h[0].time == datetime(2026, 12, 1, 10, 0, tzinfo=timezone.utc)


@pytest.mark.parametrize("name", [None, "", 7, "Not a zone name", "x" * 65])
def test_unusable_time_zone_names_are_dropped(name: object) -> None:
    from server.services.weather import _parse_conditions

    assert _parse_conditions(_open_meteo_payload([1796119200, 1796122800], name)).timezone is None


def test_conditions_request_asks_for_local_zone_and_unix_times(monkeypatch: pytest.MonkeyPatch) -> None:
    import asyncio

    import httpx

    from server.services import weather

    seen: list[httpx.Request] = []

    def respond(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json=_open_meteo_payload([1796119200 + hour * 3600 for hour in range(30)]))

    original = httpx.AsyncClient
    monkeypatch.setattr(weather.httpx, "AsyncClient", lambda **kwargs: original(transport=httpx.MockTransport(respond), **kwargs))
    result = asyncio.run(weather.fetch_conditions(-6.2, 106.8))
    assert result.timezone == "Asia/Jakarta"
    assert seen[0].url.params["timezone"] == "auto"
    assert seen[0].url.params["timeformat"] == "unixtime"

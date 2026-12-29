"""Night-sky searches are planned and scored for when it is dark."""
import asyncio
from datetime import date, datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from server import orchestration
from server.api import app
from server.services import golden_hour
from server.services.locations import LocationCandidate
from server.services.scorer import (
    CrowdLevel,
    LightPhase,
    LocationConditions,
    ShotType,
    WeatherSnapshot,
    WindowLightContext,
    score_window,
)
from server.services.weather import ConditionsResult

MUSCAT = (23.5880, 58.3829)
CLEAR = WeatherSnapshot(cloud_cover_pct=2, wind_speed_mph=4, visibility_miles=12,
                        precipitation_probability_pct=0, temperature_f=70)


def _recommend_night_sky(monkeypatch, intent="night sky astro photography viewpoint away from bright city lights",
                         shot_type="astro"):
    peak = LocationCandidate(
        name="Jebel Viewpoint", latitude=23.57, longitude=58.39, distance_miles=1.3, terrain_type="mountain summit",
        accessibility_notes="accessibility unknown -- verify locally", accessibility_difficulty=0.6,
        permit_required=False, permit_notes=None, crowd_level=CrowdLevel.LOW, osm_id=0,
        image_url=None, image_attribution=None,
    )

    async def places(*args):
        return [peak]

    async def conditions(*args):
        return ConditionsResult(current=CLEAR, forecast_24h=[])

    monkeypatch.setattr(orchestration, "_find_locations_cached", places)
    monkeypatch.setattr(orchestration, "_fetch_conditions_cached", conditions)
    response = TestClient(app).post("/api/recommendation", json={
        "latitude": MUSCAT[0], "longitude": MUSCAT[1],
        "intent": intent,
        **({"shot_type": shot_type} if shot_type else {}),
    })
    assert response.status_code == 200
    return response.json()["recommendations"][0]


def _sun_altitude(place, instant):
    return golden_hour.get_solar_position(*place, instant).altitude_deg


def test_night_sky_search_offers_the_dark_hours(monkeypatch):
    best = _recommend_night_sky(monkeypatch)

    assert best["light_phase"] == "night"
    start = datetime.fromisoformat(best["best_window"]["start_utc"])
    end = datetime.fromisoformat(best["best_window"]["end_utc"])
    # Astronomical darkness: the sun at least 18 degrees below the horizon.
    assert _sun_altitude(MUSCAT, start) == pytest.approx(-18, abs=0.5)
    assert _sun_altitude(MUSCAT, end) == pytest.approx(-18, abs=0.5)
    assert end > start


def test_a_plain_night_search_offers_the_dark_hours_too(monkeypatch):
    # It searches dark places, so golden hour would contradict the search.
    best = _recommend_night_sky(monkeypatch, "night photography away from town", shot_type=None)

    assert best["light_phase"] == "night"


def test_night_sky_window_says_when_it_never_gets_dark(monkeypatch):
    # High latitudes in summer: no darkness to offer, so say so.
    monkeypatch.setattr(golden_hour, "dark_window", lambda *args: None, raising=False)

    best = _recommend_night_sky(monkeypatch)

    assert any("does not get dark" in caveat for caveat in best["caveats"])


@pytest.mark.parametrize(
    "intent,night_sky",
    [
        ("portraits before the kids start school", False),
        ("a good starting point for a hike", False),
        ("gastronomy and street food", False),
        ("photograph the stars", True),
        ("astrophotography under the milky way", True),
        ("a stargazing spot", True),
        ("stargaze away from town", True),
        ("an astronomy evening", True),
        ("an astrophoto session", True),
        ("startrails over the fort", True),
        ("star trails over the fort", True),
        ("night photography in a dark sky park", True),
        ("moody seascape with dark skies", False),
        ("Meteor Crater at sunset", False),
        ("photograph a meteor shower", True),
        ("night photography away from town", True),
        ("night market food stalls", False),
        ("night street photography", False),
        ("Star Ferry waterfront", False),
        ("5 star hotel rooftop skyline", False),
        ("5 stars hotel rooftop skyline", False),
        ("star gazing away from town", True),
        ("star photography in the desert", True),
        ("shooting star over the dunes", True),
    ],
)
def test_only_night_sky_words_ask_for_the_dark_hours(intent, night_sky):
    assert (orchestration._infer_shot_type(intent) == ShotType.ASTRO) is night_sky


def test_night_is_the_best_light_for_a_night_sky():
    location = LocationConditions(name="Peak", crowd_level=CrowdLevel.LOW, permit_required=False,
                                  accessibility_difficulty=0.1)
    night = score_window(location, WindowLightContext(phase=LightPhase.NIGHT), CLEAR, ShotType.ASTRO)
    golden = score_window(location, WindowLightContext(phase=LightPhase.GOLDEN_HOUR), CLEAR, ShotType.ASTRO)

    assert night.breakdown.light == 100
    assert night.score > golden.score


@pytest.mark.parametrize("latitude,longitude,on_date,altitude", [
    (23.5880, 58.3829, date(2026, 12, 29), -18),
    # London at midsummer never reaches astronomical darkness.
    (51.5074, -0.1278, date(2026, 6, 21), -12),
])
def test_dark_window_runs_from_dusk_to_the_next_dawn(latitude, longitude, on_date, altitude):
    window = golden_hour.dark_window(latitude, longitude, on_date)

    assert window.end > window.start
    assert window.end.date() >= on_date
    assert _sun_altitude((latitude, longitude), window.start) == pytest.approx(altitude, abs=0.5)
    assert _sun_altitude((latitude, longitude), window.end) == pytest.approx(altitude, abs=0.5)


def test_no_dark_window_where_the_sun_stays_high():
    assert golden_hour.dark_window(64.15, -21.94, date(2026, 6, 21)) is None


@pytest.mark.parametrize(
    "place,start,phase",
    [
        # 2 PM on December 29 in Honolulu is already December 30 in UTC.
        ((21.3069, -157.8583), "2026-12-30T00:00:00+00:00", LightPhase.DAYLIGHT),
        # 6:10 AM on December 30 in Auckland is still December 29 in UTC.
        ((-36.8485, 174.7633), "2026-12-29T17:10:00+00:00", LightPhase.GOLDEN_HOUR),
    ],
    ids=["west of UTC", "east of UTC"],
)
def test_a_window_is_dated_where_the_place_is_not_in_utc(monkeypatch, place, start, phase):
    async def conditions(*args):
        return ConditionsResult(current=CLEAR, forecast_24h=[])

    monkeypatch.setattr(orchestration, "_fetch_conditions_cached", conditions)
    begin = datetime.fromisoformat(start)
    scored = asyncio.run(
        orchestration.score_window(*place, begin, begin + timedelta(minutes=30), shot_type=ShotType.ASTRO))
    assert scored.light_phase == phase

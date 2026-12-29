"""Unit tests for server.services.scorer."""

from datetime import datetime, timedelta, timezone

import pytest

from server.services.golden_hour import TimeWindow
from server.services.locations import LocationCandidate
from server.services.ranking import WindowContext, rank_places
from server.services.scorer import (
    DEFAULT_WEIGHTS,
    CrowdLevel,
    LightPhase,
    LocationConditions,
    ScoreWeights,
    ShotType,
    WeatherSnapshot,
    WindowLightContext,
    score_window,
)


def make_location(
    name: str = "Test Overlook",
    crowd_level: CrowdLevel = CrowdLevel.LOW,
    permit_required: bool = False,
    accessibility_difficulty: float = 0.1,
    distance_miles: float = 0.0,
) -> LocationConditions:
    return LocationConditions(
        name=name,
        crowd_level=crowd_level,
        permit_required=permit_required,
        accessibility_difficulty=accessibility_difficulty,
        distance_miles=distance_miles,
    )


def make_weather(
    cloud_cover_pct: float = 30.0,
    wind_speed_mph: float = 5.0,
    visibility_miles: float = 10.0,
    precipitation_probability_pct: float = 5.0,
    temperature_f: float = 65.0,
) -> WeatherSnapshot:
    return WeatherSnapshot(
        cloud_cover_pct=cloud_cover_pct,
        wind_speed_mph=wind_speed_mph,
        visibility_miles=visibility_miles,
        precipitation_probability_pct=precipitation_probability_pct,
        temperature_f=temperature_f,
    )


def test_score_within_bounds() -> None:
    result = score_window(
        make_location(),
        WindowLightContext(phase=LightPhase.GOLDEN_HOUR, centrality=1.0),
        make_weather(),
        ShotType.LANDSCAPE,
    )
    assert 0 <= result.score <= 100


def test_golden_hour_scores_higher_than_midday_daylight() -> None:
    location = make_location()
    weather = make_weather()

    golden = score_window(
        location, WindowLightContext(phase=LightPhase.GOLDEN_HOUR, centrality=1.0), weather, ShotType.LANDSCAPE
    )
    midday = score_window(
        location, WindowLightContext(phase=LightPhase.DAYLIGHT, centrality=1.0), weather, ShotType.LANDSCAPE
    )
    assert golden.score > midday.score


def test_golden_hour_scores_higher_than_night() -> None:
    location = make_location()
    weather = make_weather()

    golden = score_window(
        location, WindowLightContext(phase=LightPhase.GOLDEN_HOUR, centrality=1.0), weather, ShotType.LANDSCAPE
    )
    night = score_window(
        location, WindowLightContext(phase=LightPhase.NIGHT, centrality=1.0), weather, ShotType.LANDSCAPE
    )
    assert golden.score > night.score


def test_phase_centrality_affects_score_monotonically() -> None:
    location = make_location()
    weather = make_weather()

    center = score_window(
        location, WindowLightContext(phase=LightPhase.GOLDEN_HOUR, centrality=1.0), weather, ShotType.LANDSCAPE
    )
    edge = score_window(
        location, WindowLightContext(phase=LightPhase.GOLDEN_HOUR, centrality=0.0), weather, ShotType.LANDSCAPE
    )
    assert center.score >= edge.score


def test_high_wind_reduces_score() -> None:
    location = make_location()
    light = WindowLightContext(phase=LightPhase.GOLDEN_HOUR, centrality=1.0)

    calm = score_window(location, light, make_weather(wind_speed_mph=3.0), ShotType.LANDSCAPE)
    windy = score_window(location, light, make_weather(wind_speed_mph=35.0), ShotType.LANDSCAPE)
    assert calm.score > windy.score


def test_high_precipitation_probability_reduces_score() -> None:
    location = make_location()
    light = WindowLightContext(phase=LightPhase.GOLDEN_HOUR, centrality=1.0)

    dry = score_window(location, light, make_weather(precipitation_probability_pct=0.0), ShotType.LANDSCAPE)
    rainy = score_window(location, light, make_weather(precipitation_probability_pct=90.0), ShotType.LANDSCAPE)
    assert dry.score > rainy.score


@pytest.mark.parametrize(
    "bad_weather",
    [
        {"precipitation_probability_pct": 90.0},
        {"visibility_miles": 0.5},
        {"wind_speed_mph": 45.0},
    ],
    ids=["rain", "fog", "gale"],
)
def test_bad_weather_lowers_the_whole_score(bad_weather) -> None:
    location = make_location()
    light = WindowLightContext(phase=LightPhase.GOLDEN_HOUR, centrality=1.0)

    fair = score_window(location, light, make_weather(), ShotType.LANDSCAPE)
    bad = score_window(location, light, make_weather(**bad_weather), ShotType.LANDSCAPE)

    # Perfect light, no crowd and easy access must not hide it.
    assert fair.score - bad.score >= 18


def test_a_storm_scores_low() -> None:
    storm = make_weather(cloud_cover_pct=100.0, wind_speed_mph=40.0, visibility_miles=1.0,
                         precipitation_probability_pct=95.0)
    result = score_window(make_location(), WindowLightContext(phase=LightPhase.GOLDEN_HOUR), storm)

    assert result.score < 40
    assert "visibility is poor" in result.explanation
    assert "bad weather lowers the score" in result.explanation


@pytest.mark.parametrize(
    "shot_type,phase,at_most",
    [(ShotType.ASTRO, LightPhase.NIGHT, 45), (ShotType.LANDSCAPE, LightPhase.GOLDEN_HOUR, 75)],
    ids=["night-sky", "sunset"],
)
def test_full_cloud_cannot_score_high_when_the_sky_is_the_shot(shot_type, phase, at_most) -> None:
    result = score_window(make_location(), WindowLightContext(phase=phase),
                          make_weather(cloud_cover_pct=100.0), shot_type)

    assert result.score <= at_most


@pytest.mark.parametrize("terrain", ["waterfall", "forest"])
def test_overcast_costs_a_waterfall_or_a_forest_less_than_a_beach(terrain) -> None:
    # Flat light suits falls and woodland; only the sky-facing place is marked down.
    def place(terrain_type):
        return LocationCandidate(
            name=terrain_type, latitude=23.6, longitude=58.4, distance_miles=1.0, terrain_type=terrain_type,
            accessibility_notes="", accessibility_difficulty=0.1, permit_required=False, permit_notes=None,
            crowd_level=CrowdLevel.LOW, osm_id=1, image_url=None, image_attribution=None,
        )

    start = datetime(2026, 1, 1, 13, tzinfo=timezone.utc)
    context = WindowContext(
        window=TimeWindow(start=start, end=start + timedelta(minutes=40)),
        light=WindowLightContext(phase=LightPhase.GOLDEN_HOUR),
        weather=make_weather(cloud_cover_pct=100.0),
    )
    ranked = rank_places([place("beach"), place(terrain)], [context], ShotType.LANDSCAPE)
    scores = {item.candidate.terrain_type: item.result.score for item in ranked}

    assert scores[terrain] > scores["beach"]


@pytest.mark.parametrize("terrain", ["waterfall", "forest"])
def test_cloud_still_hides_the_stars_over_a_waterfall_or_a_forest(terrain) -> None:
    place = LocationCandidate(
        name=terrain, latitude=23.6, longitude=58.4, distance_miles=1.0, terrain_type=terrain,
        accessibility_notes="", accessibility_difficulty=0.1, permit_required=False, permit_notes=None,
        crowd_level=CrowdLevel.LOW, osm_id=1, image_url=None, image_attribution=None,
    )
    start = datetime(2026, 1, 1, 17, tzinfo=timezone.utc)
    context = WindowContext(
        window=TimeWindow(start=start, end=start + timedelta(hours=10)),
        light=WindowLightContext(phase=LightPhase.NIGHT),
        weather=make_weather(cloud_cover_pct=100.0),
    )

    assert rank_places([place], [context], ShotType.ASTRO)[0].result.score <= 45


def test_overcast_does_not_lower_a_portrait() -> None:
    location = make_location()
    light = WindowLightContext(phase=LightPhase.GOLDEN_HOUR)

    broken = score_window(location, light, make_weather(cloud_cover_pct=60.0), ShotType.PORTRAIT)
    overcast = score_window(location, light, make_weather(cloud_cover_pct=100.0), ShotType.PORTRAIT)

    assert broken.score - overcast.score <= 3


def test_fair_weather_keeps_the_weighted_blend() -> None:
    result = score_window(make_location(), WindowLightContext(phase=LightPhase.GOLDEN_HOUR),
                          make_weather(precipitation_probability_pct=30.0, wind_speed_mph=25.0, visibility_miles=5.0))
    parts = result.breakdown

    assert result.score == round(parts.light * 0.35 + parts.weather * 0.30 + parts.crowd * 0.20 + parts.access * 0.15)


def test_high_crowd_level_reduces_score() -> None:
    weather = make_weather()
    light = WindowLightContext(phase=LightPhase.GOLDEN_HOUR, centrality=1.0)

    quiet = score_window(make_location(crowd_level=CrowdLevel.LOW), light, weather, ShotType.LANDSCAPE)
    packed = score_window(make_location(crowd_level=CrowdLevel.HIGH), light, weather, ShotType.LANDSCAPE)
    assert quiet.score > packed.score


def test_permit_requirement_reduces_score() -> None:
    weather = make_weather()
    light = WindowLightContext(phase=LightPhase.GOLDEN_HOUR, centrality=1.0)

    no_permit = score_window(make_location(permit_required=False), light, weather, ShotType.LANDSCAPE)
    permit = score_window(make_location(permit_required=True), light, weather, ShotType.LANDSCAPE)
    assert no_permit.score > permit.score


def test_accessibility_difficulty_reduces_score() -> None:
    weather = make_weather()
    light = WindowLightContext(phase=LightPhase.GOLDEN_HOUR, centrality=1.0)

    easy = score_window(make_location(accessibility_difficulty=0.0), light, weather, ShotType.LANDSCAPE)
    hard = score_window(make_location(accessibility_difficulty=1.0), light, weather, ShotType.LANDSCAPE)
    assert easy.score > hard.score


def test_greater_distance_reduces_score() -> None:
    weather = make_weather()
    light = WindowLightContext(phase=LightPhase.GOLDEN_HOUR, centrality=1.0)

    near = score_window(make_location(distance_miles=0.5), light, weather, ShotType.LANDSCAPE)
    far = score_window(make_location(distance_miles=15.0), light, weather, ShotType.LANDSCAPE)
    assert near.score > far.score


def test_short_distance_is_free() -> None:
    weather = make_weather()
    light = WindowLightContext(phase=LightPhase.GOLDEN_HOUR, centrality=1.0)

    default = score_window(make_location(distance_miles=0.0), light, weather, ShotType.LANDSCAPE)
    short_walk = score_window(make_location(distance_miles=1.0), light, weather, ShotType.LANDSCAPE)
    assert default.score == short_walk.score


def test_astro_shot_type_prefers_clear_skies_over_landscape_band() -> None:
    location = make_location()
    light = WindowLightContext(phase=LightPhase.NIGHT, centrality=1.0)
    clear_weather = make_weather(cloud_cover_pct=2.0)

    astro = score_window(location, light, clear_weather, ShotType.ASTRO)
    landscape = score_window(location, light, clear_weather, ShotType.LANDSCAPE)
    assert astro.breakdown.weather >= landscape.breakdown.weather


def test_portrait_shot_type_prefers_overcast_over_clear() -> None:
    location = make_location()
    light = WindowLightContext(phase=LightPhase.DAYLIGHT, centrality=1.0)

    overcast = score_window(location, light, make_weather(cloud_cover_pct=70.0), ShotType.PORTRAIT)
    clear = score_window(location, light, make_weather(cloud_cover_pct=2.0), ShotType.PORTRAIT)
    assert overcast.breakdown.weather > clear.breakdown.weather


def test_explanation_mentions_location_name() -> None:
    location = make_location(name="Marshall's Beach")
    result = score_window(
        location, WindowLightContext(phase=LightPhase.GOLDEN_HOUR, centrality=1.0), make_weather(), ShotType.LANDSCAPE
    )
    assert "Marshall's Beach" in result.explanation


def test_score_is_deterministic() -> None:
    location = make_location()
    light = WindowLightContext(phase=LightPhase.GOLDEN_HOUR, centrality=0.7)
    weather = make_weather()

    first = score_window(location, light, weather, ShotType.LANDSCAPE)
    second = score_window(location, light, weather, ShotType.LANDSCAPE)
    assert first == second


def test_breakdown_components_within_bounds() -> None:
    result = score_window(
        make_location(),
        WindowLightContext(phase=LightPhase.GOLDEN_HOUR, centrality=1.0),
        make_weather(),
        ShotType.LANDSCAPE,
    )
    assert 0 <= result.breakdown.light <= 100
    assert 0 <= result.breakdown.weather <= 100
    assert 0 <= result.breakdown.crowd <= 100
    assert 0 <= result.breakdown.access <= 100


def test_default_weights_keep_the_documented_split() -> None:
    assert DEFAULT_WEIGHTS == ScoreWeights(light=0.35, weather=0.30, crowd=0.20, access=0.15)


def test_custom_weights_change_the_blend() -> None:
    location = make_location(crowd_level=CrowdLevel.HIGH)
    light = WindowLightContext(phase=LightPhase.GOLDEN_HOUR, centrality=1.0)
    light_only = ScoreWeights(light=1.0, weather=0.0, crowd=0.0, access=0.0)

    weighted = score_window(location, light, make_weather(), ShotType.LANDSCAPE, light_only)
    default = score_window(location, light, make_weather(), ShotType.LANDSCAPE)

    assert weighted.score == round(weighted.breakdown.light)
    assert weighted.breakdown == default.breakdown
    assert weighted.score > default.score

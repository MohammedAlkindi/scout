"""Deterministic scoring of a location + time window against live conditions.

Pure, network-free logic: every input is plain data already fetched by the
caller (weather service, golden-hour service, location service). This keeps
the scoring rules fully unit testable without mocking HTTP calls.

The score is a weighted blend of four components:
  - light quality   (35%): how well the window aligns with golden/blue hour,
                            and whether cloud cover suits the light that
                            window naturally produces
  - weather comfort  (30%): wind, visibility, precipitation risk
  - crowd            (20%): lower expected crowding scores higher
  - access friction   (15%): permit requirements, difficult accessibility,
                            and distance from the searcher's origin all
                            reduce the score

Likely rain, poor visibility, a gale, or cloud over a sunset or night sky then
shrink the whole blend (`_bad_weather_factor`), so the other three cannot hide
them.

The percentages above are DEFAULT_WEIGHTS. Callers can pass another
ScoreWeights without touching the scoring algorithm itself.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Optional


class ShotType(str, Enum):
    LANDSCAPE = "landscape"
    PORTRAIT = "portrait"
    ASTRO = "astro"
    WILDLIFE = "wildlife"
    URBAN = "urban"
    HIKING = "hiking"


class LightPhase(str, Enum):
    GOLDEN_HOUR = "golden_hour"
    BLUE_HOUR = "blue_hour"
    DAYLIGHT = "daylight"
    NIGHT = "night"


class CrowdLevel(str, Enum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"


@dataclass(frozen=True)
class ScoreWeights:
    """Relative weight of each score component. The four weights sum to 1."""

    light: float
    weather: float
    crowd: float
    access: float


DEFAULT_WEIGHTS = ScoreWeights(light=0.35, weather=0.30, crowd=0.20, access=0.15)

CROWD_SCORE = {
    CrowdLevel.LOW: 100.0,
    CrowdLevel.MEDIUM: 60.0,
    CrowdLevel.HIGH: 25.0,
}

# Preferred cloud-cover band (percent) per shot type: (ideal_low, ideal_high).
# Landscape/urban golden-hour shots benefit from some cloud (drama, color);
# astro needs a clear sky; portraits benefit from diffused overcast light.
PREFERRED_CLOUD_COVER_PCT = {
    ShotType.LANDSCAPE: (10, 50),
    ShotType.PORTRAIT: (40, 90),
    ShotType.ASTRO: (0, 10),
    ShotType.WILDLIFE: (0, 60),
    ShotType.URBAN: (0, 70),
    ShotType.HIKING: (0, 60),
}


@dataclass(frozen=True)
class WeatherSnapshot:
    cloud_cover_pct: float
    wind_speed_mph: float
    visibility_miles: float
    precipitation_probability_pct: float
    temperature_f: float


@dataclass(frozen=True)
class LocationConditions:
    name: str
    crowd_level: CrowdLevel
    permit_required: bool
    accessibility_difficulty: float  # 0 (easy, paved/short) .. 1 (very hard)
    # Distance from the searcher's origin, in miles. Defaults to 0 (no
    # penalty) for callers with no origin to measure from, e.g. score_window
    # scoring a bare lat/lng with no "searcher" in the picture.
    distance_miles: float = 0.0
    # False where flat light suits the subject (falls, woodland), so an
    # overcast sky costs nothing beyond the weather component. Stars still need
    # a clear sky.
    sky_is_the_shot: bool = True


@dataclass(frozen=True)
class WindowLightContext:
    phase: LightPhase
    # 0 at the exact start/end boundary of the phase, 1 at its temporal center.
    # Used as a tie-breaker so the very middle of golden hour outscores its edges.
    centrality: float = 1.0


@dataclass(frozen=True)
class ScoreBreakdown:
    light: float
    weather: float
    crowd: float
    access: float


@dataclass(frozen=True)
class ScoreResult:
    score: int
    explanation: str
    breakdown: ScoreBreakdown


_LIGHT_BASE = {
    LightPhase.GOLDEN_HOUR: 100.0,
    LightPhase.BLUE_HOUR: 80.0,
    LightPhase.DAYLIGHT: 45.0,
    LightPhase.NIGHT: 20.0,
}
# Stars need darkness, so the order reverses for night-sky shooting.
_ASTRO_LIGHT_BASE = {
    LightPhase.NIGHT: 100.0,
    LightPhase.BLUE_HOUR: 40.0,
    LightPhase.GOLDEN_HOUR: 20.0,
    LightPhase.DAYLIGHT: 0.0,
}


def _light_score(light: WindowLightContext, shot_type: ShotType) -> float:
    base = (_ASTRO_LIGHT_BASE if shot_type == ShotType.ASTRO else _LIGHT_BASE)[light.phase]
    centrality = max(0.0, min(1.0, light.centrality))
    # Edges of a phase are worth 85% of its center value, not a cliff to 0.
    return base * (0.85 + 0.15 * centrality)


def _cloud_cover_score(cloud_cover_pct: float, shot_type: ShotType) -> float:
    low, high = PREFERRED_CLOUD_COVER_PCT[shot_type]
    if low <= cloud_cover_pct <= high:
        return 100.0
    distance = low - cloud_cover_pct if cloud_cover_pct < low else cloud_cover_pct - high
    # Linear falloff: fully off the preferred band by 50 points away.
    return max(0.0, 100.0 - (distance / 50.0) * 100.0)


def _weather_score(weather: WeatherSnapshot, shot_type: ShotType) -> float:
    cloud = _cloud_cover_score(weather.cloud_cover_pct, shot_type)

    if weather.wind_speed_mph <= 10:
        wind = 100.0
    elif weather.wind_speed_mph <= 20:
        wind = 100.0 - (weather.wind_speed_mph - 10) * 4.0
    else:
        wind = max(0.0, 60.0 - (weather.wind_speed_mph - 20) * 3.0)

    visibility = max(0.0, min(100.0, (weather.visibility_miles / 10.0) * 100.0))

    precip = max(0.0, 100.0 - weather.precipitation_probability_pct)

    return cloud * 0.4 + wind * 0.2 + visibility * 0.15 + precip * 0.25


def _cloud_factor(cloud_cover_pct: float, phase: LightPhase, shot_type: ShotType) -> float:
    """What a covered sky leaves of the match when the sky is the shot."""
    if shot_type == ShotType.ASTRO:
        return 1.0 - 0.6 * max(0.0, min(1.0, (cloud_cover_pct - 30.0) / 70.0))  # stars hidden
    if shot_type in (ShotType.LANDSCAPE, ShotType.URBAN) and phase in (LightPhase.GOLDEN_HOUR, LightPhase.BLUE_HOUR):
        return 1.0 - 0.2 * max(0.0, min(1.0, (cloud_cover_pct - 70.0) / 30.0))  # no colour at sunset
    return 1.0


def _bad_weather_factor(
    weather: WeatherSnapshot, phase: LightPhase, shot_type: ShotType, sky_is_the_shot: bool
) -> float:
    """What rain, fog, a gale or cloud leave of the whole match; 1 in fair weather.

    The weather component is only 30% of the blend, so on its own a storm over
    a quiet, easy spot at golden hour still scored about 70.
    """
    rain = max(0.0, min(1.0, (weather.precipitation_probability_pct - 30.0) / 70.0))  # from 30% to 100%
    fog = max(0.0, min(1.0, (5.0 - weather.visibility_miles) / 5.0))  # from 5 miles down to 0
    gale = max(0.0, min(1.0, (weather.wind_speed_mph - 25.0) / 20.0))  # from 25 to 45 mph
    sky_counts = sky_is_the_shot or shot_type == ShotType.ASTRO
    cloud = _cloud_factor(weather.cloud_cover_pct, phase, shot_type) if sky_counts else 1.0
    return (1.0 - 0.4 * rain) * (1.0 - 0.3 * fog) * (1.0 - 0.2 * gale) * cloud


# A short walk or drive costs nothing extra; beyond that, farther candidates
# eat into a tight golden/blue-hour window with travel time that pure
# terrain difficulty doesn't capture. Capped at the default search radius
# so merely being "far" within the requested radius never dominates the
# score the way an actual access barrier (permit, difficult terrain) does.
_DISTANCE_FREE_MILES = 1.0
_DISTANCE_MAX_PENALTY_MILES = 15.0
_DISTANCE_MAX_PENALTY = 20.0


def _distance_penalty(distance_miles: float) -> float:
    distance = max(0.0, distance_miles)
    if distance <= _DISTANCE_FREE_MILES:
        return 0.0
    span = _DISTANCE_MAX_PENALTY_MILES - _DISTANCE_FREE_MILES
    fraction = min(1.0, (distance - _DISTANCE_FREE_MILES) / span)
    return fraction * _DISTANCE_MAX_PENALTY


def _access_score(location: LocationConditions) -> float:
    permit_penalty = 20.0 if location.permit_required else 0.0
    difficulty = max(0.0, min(1.0, location.accessibility_difficulty))
    difficulty_penalty = difficulty * 40.0
    distance_penalty = _distance_penalty(location.distance_miles)
    return max(0.0, 100.0 - permit_penalty - difficulty_penalty - distance_penalty)


def _explain(
    light: WindowLightContext,
    weather: WeatherSnapshot,
    location: LocationConditions,
    shot_type: ShotType,
    breakdown: ScoreBreakdown,
) -> str:
    parts: list[str] = []

    if light.phase == LightPhase.GOLDEN_HOUR:
        parts.append("falls within golden hour")
    elif light.phase == LightPhase.BLUE_HOUR:
        parts.append("falls within blue hour")
    elif light.phase == LightPhase.NIGHT:
        parts.append("is after dark")
    else:
        parts.append("is in flat midday light")

    low, high = PREFERRED_CLOUD_COVER_PCT[shot_type]
    if low <= weather.cloud_cover_pct <= high:
        parts.append(f"cloud cover ({weather.cloud_cover_pct:.0f}%) suits {shot_type.value}")
    elif weather.cloud_cover_pct < low:
        parts.append(f"skies are clearer ({weather.cloud_cover_pct:.0f}% cloud) than ideal for {shot_type.value}")
    else:
        parts.append(f"skies are cloudier ({weather.cloud_cover_pct:.0f}%) than ideal for {shot_type.value}")

    if weather.wind_speed_mph > 20:
        parts.append(f"wind is strong ({weather.wind_speed_mph:.0f} mph)")
    if weather.precipitation_probability_pct > 40:
        parts.append(f"{weather.precipitation_probability_pct:.0f}% chance of precipitation")
    if weather.visibility_miles < 5:
        parts.append(f"visibility is poor ({weather.visibility_miles:.0f} mi)")
    if _bad_weather_factor(weather, light.phase, shot_type, location.sky_is_the_shot) < 0.9:
        parts.append("bad weather lowers the score")

    if location.crowd_level != CrowdLevel.LOW:
        parts.append(f"{location.crowd_level.value} crowds expected")

    if location.permit_required:
        parts.append("a permit is required")

    return f"{location.name}: " + "; ".join(parts) + "."


def score_window(
    location: LocationConditions,
    light: WindowLightContext,
    weather: WeatherSnapshot,
    shot_type: ShotType = ShotType.LANDSCAPE,
    weights: ScoreWeights = DEFAULT_WEIGHTS,
) -> ScoreResult:
    """Score a location + time window from 0-100 with a plain-English explanation."""
    light_score = _light_score(light, shot_type)
    weather_score = _weather_score(weather, shot_type)
    crowd_score = CROWD_SCORE[location.crowd_level]
    access_score = _access_score(location)

    total = (
        light_score * weights.light
        + weather_score * weights.weather
        + crowd_score * weights.crowd
        + access_score * weights.access
    ) * _bad_weather_factor(weather, light.phase, shot_type, location.sky_is_the_shot)

    breakdown = ScoreBreakdown(
        light=round(light_score, 1),
        weather=round(weather_score, 1),
        crowd=round(crowd_score, 1),
        access=round(access_score, 1),
    )

    return ScoreResult(
        score=round(max(0.0, min(100.0, total))),
        explanation=_explain(light, weather, location, shot_type, breakdown),
        breakdown=breakdown,
    )

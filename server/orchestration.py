"""Core orchestration for Scout's five tools.

Both the MCP layer (server/mcp_server.py) and the HTTP layer (server/api.py)
call into these functions instead of duplicating caching, rate limiting, or
error handling in two places. Everything here accepts/returns the shared
Pydantic schemas in server/schemas.py so both layers expose identical typed
shapes; the translation between service-layer dataclasses and those schemas
happens only in this module.

ASSUMPTION: `build_recommendation` scores every candidate location against
the *origin's* weather conditions rather than fetching per-location
weather. Candidates are constrained to a caller-supplied radius (default 15
miles) around the origin, over which cloud cover/wind/visibility do not
vary enough to justify one Open-Meteo call per candidate.
"""

from __future__ import annotations

import logging
import math
import re
from datetime import date as date_type, datetime, timedelta, timezone
from typing import Callable, Optional

from server import config
from server.cache import TTLCache
from server.errors import InvalidRequestError, NoCandidatesFoundError, RateLimitedError, UpstreamServiceError
from server.observability import coordinate_bucket
from server.schemas import (
    ConditionsResponse,
    ForecastHourSchema,
    GoldenHourResponse,
    HardConstraintsSchema,
    LocationCandidateSchema,
    LocationsResponse,
    RankingBucketSchema,
    RecommendationItem,
    RecommendationResponse,
    RejectedPlaceSchema,
    ScoreBreakdownSchema,
    ScoreWeightsSchema,
    ScoreWindowResponse,
    SolarEventSchema,
    TimeWindowSchema,
    TravelPlanSchema,
    WeatherSnapshotSchema,
)
from server.services import golden_hour as golden_hour_service
from server.services import locations as locations_service
from server.services import place_media as place_media_service
from server.services import weather as weather_service
from server.services.golden_hour import GoldenHourResult, SolarEvent, TimeWindow as GHTimeWindow, classify_window
from server.services.locations import NIGHT_SKY_WORDS, LocationCandidate
from server.services.ranking import RankedPlace, WindowContext, rank_places
from server.services.scorer import (
    CrowdLevel,
    LightPhase,
    LocationConditions,
    ScoreResult,
    ShotType,
    WeatherSnapshot,
    WindowLightContext,
)
from server.services.scorer import score_window as compute_score
from server.services.travel_plan import TravelPlan, plan_travel
from server.services.travel_styles import TRAVEL_STYLE_PROFILES, TravelStyle
from server.services.weather import ConditionsResult, ForecastHour

logger = logging.getLogger("scout.orchestration")

_conditions_cache: TTLCache[ConditionsResult] = TTLCache()
_locations_cache: TTLCache[list[LocationCandidate]] = TTLCache()
_utc_offset_cache: TTLCache[int] = TTLCache()

MAX_RECOMMENDATIONS = 3
DEFAULT_RADIUS_MILES = 15.0
DEFAULT_LOCATION_LIMIT = 10
# Recommendations score a wider pool than the nearest ten, so a better place a
# little farther off can still win.
RANKING_CANDIDATE_LIMIT = 60
_CACHE_KEY_COORD_PRECISION = 3  # ~110m grouping: close enough to share a cache entry


def _validate_latlng(latitude: float, longitude: float) -> None:
    if not (-90.0 <= latitude <= 90.0):
        raise InvalidRequestError(f"latitude must be between -90 and 90, got {latitude}")
    if not (-180.0 <= longitude <= 180.0):
        raise InvalidRequestError(f"longitude must be between -180 and 180, got {longitude}")


def _round_coord(value: float) -> float:
    return round(value, _CACHE_KEY_COORD_PRECISION)


# ---------------------------------------------------------------------------
# get_golden_hour
# ---------------------------------------------------------------------------


def _solar_event_to_schema(event: SolarEvent) -> SolarEventSchema:
    return SolarEventSchema(time_utc=event.time, azimuth_deg=round(event.azimuth_deg, 1))


def _time_window_to_schema(window: Optional[GHTimeWindow]) -> Optional[TimeWindowSchema]:
    if window is None:
        return None
    return TimeWindowSchema(start_utc=window.start, end_utc=window.end)


def get_golden_hour(latitude: float, longitude: float, on_date: date_type) -> GoldenHourResponse:
    """Sunrise, sunset, golden hour, blue hour, and solar noon for a location and date."""
    _validate_latlng(latitude, longitude)
    result = golden_hour_service.compute_golden_hour(latitude, longitude, on_date)
    return GoldenHourResponse(
        latitude=result.latitude,
        longitude=result.longitude,
        date=result.date,
        sunrise=_solar_event_to_schema(result.sunrise),
        sunset=_solar_event_to_schema(result.sunset),
        solar_noon=_solar_event_to_schema(result.solar_noon),
        golden_hour_morning=_time_window_to_schema(result.golden_hour_morning),
        golden_hour_evening=_time_window_to_schema(result.golden_hour_evening),
        blue_hour_morning=_time_window_to_schema(result.blue_hour_morning),
        blue_hour_evening=_time_window_to_schema(result.blue_hour_evening),
        day_length_hours=result.day_length_hours,
        polar_day=result.polar_day,
        polar_night=result.polar_night,
    )


# ---------------------------------------------------------------------------
# get_conditions
# ---------------------------------------------------------------------------


def _weather_snapshot_to_schema(snapshot: WeatherSnapshot) -> WeatherSnapshotSchema:
    return WeatherSnapshotSchema(
        cloud_cover_pct=snapshot.cloud_cover_pct,
        wind_speed_mph=snapshot.wind_speed_mph,
        visibility_miles=round(snapshot.visibility_miles, 1),
        precipitation_probability_pct=snapshot.precipitation_probability_pct,
        temperature_f=snapshot.temperature_f,
    )


def _forecast_hour_to_schema(hour: ForecastHour) -> ForecastHourSchema:
    return ForecastHourSchema(
        time_utc=hour.time,
        cloud_cover_pct=hour.cloud_cover_pct,
        wind_speed_mph=hour.wind_speed_mph,
        visibility_miles=round(hour.visibility_miles, 1),
        precipitation_probability_pct=hour.precipitation_probability_pct,
        temperature_f=hour.temperature_f,
    )


async def _fetch_conditions_cached(latitude: float, longitude: float) -> ConditionsResult:
    key = f"conditions:{_round_coord(latitude)}:{_round_coord(longitude)}"
    return await _conditions_cache.get_or_fetch(
        key,
        config.WEATHER_CACHE_TTL_SECONDS,
        lambda: weather_service.fetch_conditions(latitude, longitude),
    )


async def get_conditions(latitude: float, longitude: float) -> ConditionsResponse:
    """Current weather and a 24-hour hourly forecast for a location."""
    _validate_latlng(latitude, longitude)
    result = await _fetch_conditions_cached(latitude, longitude)
    return ConditionsResponse(
        latitude=latitude,
        longitude=longitude,
        current=_weather_snapshot_to_schema(result.current),
        forecast_24h=[_forecast_hour_to_schema(h) for h in result.forecast_24h],
    )


# ---------------------------------------------------------------------------
# get_locations
# ---------------------------------------------------------------------------


def _candidate_to_schema(candidate: LocationCandidate) -> LocationCandidateSchema:
    return LocationCandidateSchema(
        name=candidate.name,
        latitude=candidate.latitude,
        longitude=candidate.longitude,
        distance_miles=candidate.distance_miles,
        terrain_type=candidate.terrain_type,
        accessibility_notes=candidate.accessibility_notes,
        permit_required=candidate.permit_required,
        permit_notes=candidate.permit_notes,
        crowd_level=candidate.crowd_level,
        image_url=candidate.image_url,
        image_attribution=candidate.image_attribution,
    )


async def _find_locations_cached(
    latitude: float, longitude: float, radius_miles: float, intent: str, limit: int
) -> list[LocationCandidate]:
    key = (
        f"locations:{_round_coord(latitude)}:{_round_coord(longitude)}:"
        f"{radius_miles}:{intent.strip().lower()}:{limit}"
    )
    return await _locations_cache.get_or_fetch(
        key,
        config.LOCATIONS_CACHE_TTL_SECONDS,
        lambda: locations_service.find_locations(latitude, longitude, radius_miles, intent, limit),
        # A search that ran out of time is shown once and asked again next time.
        keep=lambda places: not isinstance(places, locations_service.PartialPlaces),
    )


async def get_locations(
    latitude: float, longitude: float, radius_miles: float, intent: str, limit: int = DEFAULT_LOCATION_LIMIT
) -> LocationsResponse:
    """Candidate locations near (latitude, longitude) matching a shot/activity description."""
    _validate_latlng(latitude, longitude)
    if radius_miles <= 0:
        raise InvalidRequestError("radius_miles must be positive")
    if not intent or not intent.strip():
        raise InvalidRequestError("intent must describe what you want to shoot or do")

    candidates = await _find_locations_cached(latitude, longitude, radius_miles, intent, limit)
    return LocationsResponse(
        latitude=latitude,
        longitude=longitude,
        radius_miles=radius_miles,
        intent=intent,
        candidates=[_candidate_to_schema(c) for c in candidates],
    )


# ---------------------------------------------------------------------------
# score_window
# ---------------------------------------------------------------------------


def _weather_snapshot_from_conditions(conditions: ConditionsResult, at: datetime) -> WeatherSnapshot:
    """Use the live snapshot for windows starting soon; otherwise the nearest forecast hour."""
    now = datetime.now(timezone.utc)
    if abs((at - now).total_seconds()) <= 1800 or not conditions.forecast_24h:
        return conditions.current
    nearest = min(conditions.forecast_24h, key=lambda h: abs((h.time - at).total_seconds()))
    return WeatherSnapshot(
        cloud_cover_pct=nearest.cloud_cover_pct,
        wind_speed_mph=nearest.wind_speed_mph,
        visibility_miles=nearest.visibility_miles,
        precipitation_probability_pct=nearest.precipitation_probability_pct,
        temperature_f=nearest.temperature_f,
    )


async def score_window(
    latitude: float,
    longitude: float,
    window_start: datetime,
    window_end: datetime,
    location_name: str = "This location",
    shot_type: ShotType = ShotType.LANDSCAPE,
    crowd_level: CrowdLevel = CrowdLevel.MEDIUM,
    permit_required: bool = False,
    accessibility_difficulty: float = 0.3,
) -> ScoreWindowResponse:
    """Score a location + time window against live conditions, 0-100 with a plain-English explanation.

    `crowd_level`, `permit_required`, and `accessibility_difficulty` default
    to moderate assumptions since a caller working from bare coordinates
    (rather than a candidate from `get_locations`) may not know them.
    """
    _validate_latlng(latitude, longitude)
    if window_end <= window_start:
        raise InvalidRequestError("window_end must be after window_start")

    midpoint = window_start + (window_end - window_start) / 2
    on_date = golden_hour_service.solar_date(longitude, midpoint)
    golden = golden_hour_service.compute_golden_hour(latitude, longitude, on_date)
    light = classify_window(golden, window_start, window_end)

    conditions = await _fetch_conditions_cached(latitude, longitude)
    weather = _weather_snapshot_from_conditions(conditions, midpoint)

    location = LocationConditions(
        name=location_name,
        crowd_level=crowd_level,
        permit_required=permit_required,
        accessibility_difficulty=accessibility_difficulty,
    )
    result = compute_score(location, light, weather, shot_type)

    return ScoreWindowResponse(
        score=result.score,
        explanation=result.explanation,
        light_phase=light.phase,
        breakdown=ScoreBreakdownSchema(
            light=result.breakdown.light,
            weather=result.breakdown.weather,
            crowd=result.breakdown.crowd,
            access=result.breakdown.access,
        ),
    )


# ---------------------------------------------------------------------------
# build_recommendation
# ---------------------------------------------------------------------------

# A night-sky shot moves the search to the dark hours, so these match as whole
# words: "before the kids start school" must not read as "star".
_NIGHT_SKY_WORDS = re.compile(rf"\b(?:{NIGHT_SKY_WORDS})\b")
_SHOT_TYPE_KEYWORDS: dict[ShotType, list[str]] = {
    ShotType.PORTRAIT: ["portrait", "headshot"],
    ShotType.WILDLIFE: ["wildlife", "bird", "animal"],
    ShotType.URBAN: ["urban", "street", "architecture", "skyline", "building"],
    ShotType.HIKING: ["hike", "hiking", "backpack", "trail run"],
}

_DEMO_LATITUDE = 23.5793
_DEMO_LONGITUDE = 58.4025
_DEMO_RADIUS_DEGREES = 0.25
_DEMO_TRIGGER_WORDS = ("sunset", "coast", "coastal", "landscape", "scenic", "waterfront")
_DEMO_SOURCE_NOTE = (
    "Live providers were unavailable, so Scout loaded its bundled Muscat demo plan with static places and "
    "freshly calculated light windows."
)
_DEMO_CAVEATS = (
    "Demo fallback used bundled Muscat place data because live providers were unavailable.",
    "Crowd and access signals are estimates; verify locally before leaving.",
    "No verified place photo was found in OSM or Wikimedia metadata.",
)


def _distance_miles(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    earth_radius_miles = 3958.8
    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    delta_phi = math.radians(lat2 - lat1)
    delta_lambda = math.radians(lng2 - lng1)
    a = math.sin(delta_phi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(delta_lambda / 2) ** 2
    return earth_radius_miles * 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))


def _is_muscat_demo_request(latitude: float, longitude: float, intent: str, shot_type: Optional[ShotType]) -> bool:
    if abs(latitude - _DEMO_LATITUDE) > _DEMO_RADIUS_DEGREES or abs(longitude - _DEMO_LONGITUDE) > _DEMO_RADIUS_DEGREES:
        return False
    if shot_type not in (None, ShotType.LANDSCAPE):
        return False
    text = intent.lower()
    return any(word in text for word in _DEMO_TRIGGER_WORDS)


def _infer_shot_type(intent: str) -> ShotType:
    text = intent.lower()
    if _NIGHT_SKY_WORDS.search(text) or locations_service.searches_for_night_sky(intent):
        return ShotType.ASTRO
    for shot_type, keywords in _SHOT_TYPE_KEYWORDS.items():
        if any(keyword in text for keyword in keywords):
            return shot_type
    return ShotType.LANDSCAPE


def _upcoming_dark_window(latitude: float, longitude: float, now: datetime) -> Optional[GHTimeWindow]:
    """Tonight's dark hours, or the ones still running; None where it never gets dark."""
    # Start two days back: east of UTC the night in progress began "yesterday".
    for offset in (-2, -1, 0, 1):
        window = golden_hour_service.dark_window(latitude, longitude, now.date() + timedelta(days=offset))
        if window is not None and window.end > now:
            return window
    return None


def _upcoming_light_windows(
    latitude: float, longitude: float, now: datetime, shot_type: Optional[ShotType] = None
) -> list[tuple[GHTimeWindow, WindowLightContext]]:
    """The dark hours for a night sky, otherwise the next golden and blue hours.

    The light windows are those of the first solar day that still has one
    ahead. Solar days are local: east of UTC, a place's next morning can begin
    before the UTC date changes, and west of UTC its evening can run past
    UTC midnight. So days around the UTC date are checked in order, and only
    windows that have not ended are returned. (Checking just the UTC date and
    then tomorrow's mornings returned windows that had already ended, e.g.
    Jakarta between sunrise and 00:00 UTC.)
    """
    if shot_type == ShotType.ASTRO:
        dark = _upcoming_dark_window(latitude, longitude, now)
        if dark is not None:
            return [(dark, WindowLightContext(phase=LightPhase.NIGHT))]
    for offset in (-1, 0, 1, 2):
        day = golden_hour_service.compute_golden_hour(latitude, longitude, now.date() + timedelta(days=offset))
        named = [day.blue_hour_morning, day.golden_hour_morning, day.golden_hour_evening, day.blue_hour_evening]
        upcoming = [window for window in named if window is not None and window.end > now]
        if upcoming:
            return [(window, classify_window(day, window.start, window.end)) for window in upcoming]
    return []


def _conditions_summary(weather: WeatherSnapshot) -> str:
    return (
        f"{weather.cloud_cover_pct:.0f}% cloud cover, {weather.wind_speed_mph:.0f} mph wind, "
        f"{weather.visibility_miles:.0f} mi visibility, "
        f"{weather.precipitation_probability_pct:.0f}% chance of precipitation"
    )


def _recommendation_confidence(candidate: LocationCandidate, weather: WeatherSnapshot, result: ScoreResult) -> str:
    has_access_detail = "unknown" not in candidate.accessibility_notes.lower()
    weather_is_stable = weather.precipitation_probability_pct <= 25 and weather.wind_speed_mph <= 15
    if result.score >= 85 and has_access_detail and weather_is_stable and not candidate.permit_required:
        return "high"
    if result.score >= 60 and weather.precipitation_probability_pct <= 45:
        return "medium"
    return "low"


def _reason_tags(
    candidate: LocationCandidate,
    light: WindowLightContext,
    weather: WeatherSnapshot,
    result: ScoreResult,
) -> list[str]:
    tags: list[str] = []
    if light.phase == LightPhase.GOLDEN_HOUR:
        tags.append("Golden-hour timing")
    elif light.phase == LightPhase.BLUE_HOUR:
        tags.append("Blue-hour timing")
    elif light.phase == LightPhase.NIGHT:
        tags.append("Dark-sky hours")
    if weather.visibility_miles >= 8:
        tags.append("Clear visibility")
    if weather.precipitation_probability_pct <= 20:
        tags.append("Low rain risk")
    if weather.wind_speed_mph <= 10:
        tags.append("Low wind")
    if candidate.distance_miles <= 5:
        tags.append("Close to origin")
    if candidate.crowd_level == CrowdLevel.LOW:
        tags.append("Lower crowd signal")
    if not candidate.permit_required:
        tags.append("No permit flag")
    if result.breakdown.access >= 80:
        tags.append("Low access friction")
    return tags[:6]


def _recommendation_caveats(candidate: LocationCandidate, weather: WeatherSnapshot) -> list[str]:
    caveats: list[str] = ["Crowd and access signals are inferred from public map tags; verify locally."]
    if "unknown" in candidate.accessibility_notes.lower():
        caveats.append("OpenStreetMap has limited accessibility detail for this place.")
    if candidate.image_url is None:
        caveats.append(_NO_PHOTO_CAVEAT)
    if candidate.permit_required:
        caveats.append(candidate.permit_notes or "Permit or fee requirements may apply.")
    if weather.precipitation_probability_pct > 30:
        caveats.append("Rain risk is material for this window.")
    if weather.wind_speed_mph > 18:
        caveats.append("Wind may affect tripods, long lenses, or exposed viewpoints.")
    return caveats[:4]


def _recommendation_item(rank: int, place: RankedPlace, caveats: list[str]) -> RecommendationItem:
    return RecommendationItem(
        rank=rank,
        location_name=place.candidate.name,
        latitude=place.candidate.latitude,
        longitude=place.candidate.longitude,
        distance_miles=place.candidate.distance_miles,
        terrain_type=place.candidate.terrain_type,
        best_window=TimeWindowSchema(start_utc=place.window.start, end_utc=place.window.end),
        light_phase=place.light.phase,
        score=place.result.score,
        score_breakdown=ScoreBreakdownSchema(
            light=place.result.breakdown.light,
            weather=place.result.breakdown.weather,
            crowd=place.result.breakdown.crowd,
            access=place.result.breakdown.access,
        ),
        confidence=_recommendation_confidence(place.candidate, place.weather, place.result),
        reason_tags=_reason_tags(place.candidate, place.light, place.weather, place.result),
        caveats=caveats,
        conditions_summary=_conditions_summary(place.weather),
        advice=place.result.explanation,
        permit_required=place.candidate.permit_required,
        permit_notes=place.candidate.permit_notes,
        image_url=place.candidate.image_url,
        image_attribution=place.candidate.image_attribution,
        opening_hours=place.candidate.opening_hours,
    )


CaveatsFor = Callable[[RankedPlace], list[str]]

_NO_PHOTO_CAVEAT = "No verified place photo was found in OSM or Wikimedia metadata."
# Keyed by (name, latitude, longitude): two map records can share a point.
MediaByPlace = dict[tuple[str, float, float], "place_media_service.PlaceMedia"]


async def _shortlist_media(shortlist: list[RankedPlace]) -> MediaByPlace:
    """Linked photos and opening hours for the shortlisted places.

    Only the few places shown are looked up, after ranking, so ranking stays
    deterministic and independent of these lookups.
    """
    if not config.PLACE_MEDIA_ENABLED:
        return {}
    refs = {
        (place.candidate.osm_type, place.candidate.osm_id): (
            place.candidate.name,
            place.candidate.latitude,
            place.candidate.longitude,
        )
        for place in shortlist
        if place.candidate.osm_type is not None and place.candidate.osm_id > 0
    }
    found = await place_media_service.lookup(list(refs))
    return {refs[ref]: media for ref, media in found.items() if ref in refs}


def _with_media(item: RecommendationItem, media: MediaByPlace) -> RecommendationItem:
    found = media.get((item.location_name, item.latitude, item.longitude))
    if found is None:
        return item
    update: dict[str, object] = {}
    if item.image_url is None and found.image_url is not None:
        update.update(
            image_url=found.image_url,
            image_attribution=found.image_attribution,
            image_source_url=found.image_source_url,
            caveats=[caveat for caveat in item.caveats if caveat != _NO_PHOTO_CAVEAT],
        )
    if item.opening_hours is None and found.opening_hours is not None:
        update["opening_hours"] = found.opening_hours
    return item.model_copy(update=update) if update else item


def _live_caveats(place: RankedPlace) -> list[str]:
    return _recommendation_caveats(place.candidate, place.weather)


_NO_DARK_CAVEAT = "It does not get dark here on this date; the time shown is twilight."


def _twilight_only_caveats(place: RankedPlace) -> list[str]:
    return [_NO_DARK_CAVEAT, *_live_caveats(place)][:4]


def _demo_caveats(place: RankedPlace) -> list[str]:
    return list(_DEMO_CAVEATS)


async def _local_time(latitude: float, longitude: float, now: datetime) -> Optional[datetime]:
    """Wall-clock time at the origin, or None when the time zone lookup fails."""
    key = f"utc_offset:{_round_coord(latitude)}:{_round_coord(longitude)}"
    try:
        offset_seconds = await _utc_offset_cache.get_or_fetch(
            key,
            config.WEATHER_CACHE_TTL_SECONDS,
            lambda: weather_service.fetch_utc_offset_seconds(latitude, longitude),
        )
    except (RateLimitedError, UpstreamServiceError) as exc:
        logger.warning("travel_plan_local_time_unavailable reason=%s", type(exc).__name__)
        return None
    return (now + timedelta(seconds=offset_seconds)).replace(tzinfo=None)


def _travel_plan_schema(plan: TravelPlan, local_time: Optional[datetime], caveats_for: CaveatsFor) -> TravelPlanSchema:
    weights = plan.profile.weights
    constraints = plan.profile.constraints
    return TravelPlanSchema(
        travel_style=plan.style,
        weights=ScoreWeightsSchema(
            light=weights.light, weather=weights.weather, crowd=weights.crowd, access=weights.access
        ),
        constraints=HardConstraintsSchema(
            free_only=constraints.free_only,
            open_now=constraints.open_now,
            wheelchair_required=constraints.wheelchair_required,
            max_walk_miles=constraints.max_walk_miles,
        ),
        local_time=local_time,
        buckets=[
            RankingBucketSchema(
                bucket=bucket,
                recommendation=_recommendation_item(plan.ranked.index(place) + 1, place, caveats_for(place)),
            )
            for bucket, place in plan.buckets.items()
        ],
        rejected=[
            RejectedPlaceSchema(
                location_name=rejected.candidate.name,
                distance_miles=rejected.candidate.distance_miles,
                reasons=list(rejected.reasons),
            )
            for rejected in plan.rejected
        ],
        explanation=plan.explanation,
    )


def _rank_for_style(
    candidates: list[LocationCandidate],
    contexts: list[WindowContext],
    shot_type: ShotType,
    travel_style: Optional[TravelStyle],
    local_time: Optional[datetime],
    caveats_for: CaveatsFor,
) -> tuple[list[RankedPlace], Optional[TravelPlanSchema]]:
    """The default ranking without a travel style, otherwise the style's plan."""
    if travel_style is None:
        return rank_places(candidates, contexts, shot_type), None
    plan = plan_travel(candidates, contexts, shot_type, travel_style, local_time)
    return plan.ranked, _travel_plan_schema(plan, local_time, caveats_for)


def _demo_candidates(origin_latitude: float, origin_longitude: float) -> list[LocationCandidate]:
    demo_places: list[tuple[str, float, float, str, CrowdLevel, float]] = [
        ("Azaiba Beach Park", 23.6019, 58.3912, "urban park", CrowdLevel.LOW, 0.15),
        ("Qurum Natural Park", 23.6146, 58.4892, "urban park", CrowdLevel.MEDIUM, 0.2),
        ("Mutrah Corniche", 23.6217, 58.5651, "waterfront", CrowdLevel.MEDIUM, 0.18),
    ]
    return [
        LocationCandidate(
            name=name,
            latitude=latitude,
            longitude=longitude,
            distance_miles=round(_distance_miles(origin_latitude, origin_longitude, latitude, longitude), 2),
            terrain_type=terrain_type,
            accessibility_notes="demo fallback; verify current local access",
            accessibility_difficulty=accessibility_difficulty,
            permit_required=False,
            permit_notes=None,
            crowd_level=crowd_level,
            osm_id=0,
            image_url=None,
            image_attribution=None,
        )
        for name, latitude, longitude, terrain_type, crowd_level, accessibility_difficulty in demo_places
    ]


def _demo_window_context(latitude: float, longitude: float, now: datetime) -> tuple[GHTimeWindow, WindowLightContext]:
    upcoming = _upcoming_light_windows(latitude, longitude, now)
    preferred = next((pair for pair in upcoming if pair[1].phase == LightPhase.GOLDEN_HOUR), None)
    if preferred is not None:
        return preferred

    fallback_start = now + timedelta(hours=1)
    fallback_end = fallback_start + timedelta(minutes=35)
    return GHTimeWindow(start=fallback_start, end=fallback_end), WindowLightContext(phase=LightPhase.GOLDEN_HOUR)


def _build_demo_recommendation(
    latitude: float,
    longitude: float,
    intent: str,
    resolved_shot_type: ShotType,
    now: datetime,
    travel_style: Optional[TravelStyle],
) -> RecommendationResponse:
    window, light = _demo_window_context(latitude, longitude, now)
    weather = WeatherSnapshot(
        cloud_cover_pct=22.0,
        wind_speed_mph=6.0,
        visibility_miles=14.0,
        precipitation_probability_pct=0.0,
        temperature_f=84.0,
    )

    # The bundled places carry no opening hours, so no local time is needed.
    ranked, travel_plan = _rank_for_style(
        _demo_candidates(latitude, longitude),
        [WindowContext(window=window, light=light, weather=weather)],
        resolved_shot_type,
        travel_style,
        None,
        _demo_caveats,
    )
    items = [
        _recommendation_item(rank, place, _demo_caveats(place))
        for rank, place in enumerate(ranked[:MAX_RECOMMENDATIONS], start=1)
    ]

    return RecommendationResponse(
        latitude=latitude,
        longitude=longitude,
        intent=intent,
        shot_type=resolved_shot_type,
        generated_at=now,
        recommendations=items,
        demo_mode=True,
        source_note=_DEMO_SOURCE_NOTE,
        travel_plan=travel_plan,
        # The bundled demo is only served for Muscat requests.
        timezone="Asia/Muscat",
    )


async def build_recommendation(
    latitude: float,
    longitude: float,
    intent: str,
    radius_miles: float = DEFAULT_RADIUS_MILES,
    shot_type: Optional[ShotType] = None,
    travel_style: Optional[TravelStyle] = None,
) -> RecommendationResponse:
    """Orchestrate golden hour + conditions + locations + scoring into top-3 recommendations.

    Without `travel_style` the ranking and response are the photographer
    default. With it, the style's hard constraints and weights apply and the
    response carries a `travel_plan`.
    """
    _validate_latlng(latitude, longitude)
    if not intent or not intent.strip():
        raise InvalidRequestError("intent must describe what you want to shoot or do")
    if radius_miles <= 0:
        raise InvalidRequestError("radius_miles must be positive")

    resolved_shot_type = shot_type or _infer_shot_type(intent)
    now = datetime.now(timezone.utc)

    try:
        candidates = await _find_locations_cached(latitude, longitude, radius_miles, intent, RANKING_CANDIDATE_LIMIT)
        conditions = await _fetch_conditions_cached(latitude, longitude)
    except (RateLimitedError, UpstreamServiceError) as exc:
        # Only a provider that failed: "nothing in this radius" is an answer,
        # and goes to the caller as one.
        if _is_muscat_demo_request(latitude, longitude, intent, resolved_shot_type):
            logger.warning(
                "recommendation_demo_fallback coordinate_bucket=%s reason=%s",
                coordinate_bucket(latitude, longitude),
                type(exc).__name__,
            )
            return _build_demo_recommendation(latitude, longitude, intent, resolved_shot_type, now, travel_style)
        raise

    window_light_pairs = _upcoming_light_windows(latitude, longitude, now, resolved_shot_type)

    caveats_for: CaveatsFor = _live_caveats
    if resolved_shot_type == ShotType.ASTRO and all(light.phase != LightPhase.NIGHT for _, light in window_light_pairs):
        caveats_for = _twilight_only_caveats

    if not window_light_pairs:
        raise UpstreamServiceError("Could not determine an upcoming shoot window for this location.")

    window_contexts = [
        WindowContext(
            window=window,
            light=light,
            weather=_weather_snapshot_from_conditions(conditions, window.start + (window.end - window.start) / 2),
        )
        for window, light in window_light_pairs
    ]

    local_time: Optional[datetime] = None
    if travel_style is not None and TRAVEL_STYLE_PROFILES[travel_style].constraints.open_now:
        local_time = await _local_time(latitude, longitude, now)
    ranked, travel_plan = _rank_for_style(
        candidates, window_contexts, resolved_shot_type, travel_style, local_time, caveats_for
    )
    shortlist = ranked[:MAX_RECOMMENDATIONS]
    items = [
        _recommendation_item(rank, place, caveats_for(place))
        for rank, place in enumerate(shortlist, start=1)
    ]
    media = await _shortlist_media(shortlist)
    items = [_with_media(item, media) for item in items]
    if travel_plan is not None:
        travel_plan = travel_plan.model_copy(
            update={
                "buckets": [
                    bucket.model_copy(update={"recommendation": _with_media(bucket.recommendation, media)})
                    for bucket in travel_plan.buckets
                ]
            }
        )

    return RecommendationResponse(
        latitude=latitude,
        longitude=longitude,
        intent=intent,
        shot_type=resolved_shot_type,
        generated_at=now,
        recommendations=items,
        source_note=(
            "Places: OpenStreetMap contributors via Photon (Komoot). Weather: Open-Meteo. "
            "Map coverage and updates vary; access, fees and opening hours may be missing. Verify locally."
            if any(candidate.data_source == "photon" for candidate in candidates) else None
        ),
        travel_plan=travel_plan,
        timezone=conditions.timezone,
    )

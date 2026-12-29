"""Named OpenStreetMap places via Photon, with an optional Overpass backend.

Photon provides free, keyless nearby category search suitable for modest
project usage. Both providers have incomplete and region-dependent tags;
access, fee and crowd signals are best-effort metadata or heuristics, never
proof that a location is currently open, accessible or safe to visit.
"""

from __future__ import annotations

import asyncio
import logging
import math
import re
from dataclasses import dataclass, replace
from time import monotonic, perf_counter
from typing import Optional

import httpx

from server import config
from server.cache import TTLCache
from server.errors import BUSY_MESSAGE, NoCandidatesFoundError, RateLimitedError, UpstreamServiceError
from server.observability import record_upstream_call
from server.rate_limiter import TokenBucket
from server.services.scorer import CrowdLevel

logger = logging.getLogger("scout.locations")

_rate_limiter = TokenBucket(config.LOCATIONS_RATE_LIMIT_MAX_CALLS, config.LOCATIONS_RATE_LIMIT_PER_SECONDS)
# Lookups made while someone types a destination queue apart from searches.
_destination_rate_limiter = TokenBucket(config.LOCATIONS_RATE_LIMIT_MAX_CALLS, config.LOCATIONS_RATE_LIMIT_PER_SECONDS)
_endpoint_cooldowns: dict[str, float] = {}

_EARTH_RADIUS_MILES = 3958.8
_MAX_RAW_RESULTS = 30
# Overpass sends one union query, so it searches only a profile's first tags.
_MAX_TAGS_PER_QUERY = 2
_PHOTON_RESULTS_PER_TAG = 50
# How close to a beach a viewpoint or cliff must be to count as coastal.
_ON_THE_COAST_MILES = 0.35
_FIRST_PASS_RADIUS_MILES = 1.0
_SECOND_PASS_RADIUS_MILES = 3.0
_THIRD_PASS_RADIUS_MILES = 8.0

_LOCATION_RATE_LIMIT_MESSAGE = (
    "Location provider is rate-limited. Try a more specific intent or smaller search radius."
)
_LOCATION_UNAVAILABLE_MESSAGE = (
    "Location search is temporarily unavailable. Try a more specific intent or smaller search radius."
)

Tag = tuple[str, str]


@dataclass(frozen=True)
class _SearchProfile:
    """What to search OpenStreetMap for when an intent names an activity."""

    words: re.Pattern[str]
    tags: tuple[Tag, ...]
    # Only places that show the coast, and viewpoints or cliffs beside one.
    coast_only: bool = False
    # A lounge with a view is a real skyline spot; elsewhere it is just a bar.
    venues_ok: bool = False
    # Searches dark places, so the light to offer is the dark hours.
    night_sky: bool = False
    # The kinds of place that show where the coast is.
    coast_marks: frozenset[str] = frozenset({"beach"})


def _profile(
    words: str, *tags: Tag, coast_only: bool = False, venues_ok: bool = False, night_sky: bool = False
) -> _SearchProfile:
    return _SearchProfile(re.compile(rf"\b(?:{words})\b"), tags, coast_only, venues_ok, night_sky)


_VIEWPOINT: Tag = ("tourism", "viewpoint")
_ATTRACTION: Tag = ("tourism", "attraction")
_PARK: Tag = ("leisure", "park")
_GARDEN: Tag = ("leisure", "garden")
_RESERVE: Tag = ("leisure", "nature_reserve")
_PEAK: Tag = ("natural", "peak")
_BEACH: Tag = ("natural", "beach")
_CLIFF: Tag = ("natural", "cliff")
_WATER: Tag = ("natural", "water")
_WOOD: Tag = ("natural", "wood")
_STARGAZING: tuple[Tag, ...] = (_PEAK, _VIEWPOINT, _RESERVE)

# The words that mean a night sky. Shot-type inference uses them too, so a
# search and its light windows always agree. "Dark skies" alone is weather and
# "Meteor Crater" is a place, so those need the word that settles it.
# "star" alone is more often a name or a rating (Star Ferry, a 5 star hotel).
NIGHT_SKY_WORDS = (
    r"astro\w*|(?<!\d[ -])stars|starry|star[ -]?(?:gaz\w*|trails?|watch\w*)"
    r"|star[ -](?:photo\w*|shots?|viewing|reflections?)|(?:shooting|falling) star"
    r"|milky way|night[ -]sky|dark[ -]sky (?:park|reserve|preserve|site|area)s?|meteor showers?|meteors"
)

# Checked in order and the first match wins, so specific activities come before
# general words. Triggers match whole words ("sea" is not in "search").
_SEARCH_PROFILES: tuple[_SearchProfile, ...] = (
    _profile(r"waterfalls?", ("natural", "waterfall")),
    _profile(NIGHT_SKY_WORDS, *_STARGAZING, night_sky=True),
    _profile(r"bird\w*", _RESERVE, ("natural", "wetland"), _WATER),
    _profile(r"wildlife|animals?", _RESERVE, _WOOD, _PARK),
    _profile(
        r"coast\w*|beach\w*|sea|seaside|seascapes?|ocean\w*|shore(?:line)?s?|surf(?:ing|ers?)?",
        _BEACH, _CLIFF, _VIEWPOINT, coast_only=True,
    ),
    _profile(r"cliffs?", _CLIFF, _VIEWPOINT),
    _profile(r"waterfront|lake(?:s|side)?|water|river(?:s|side)?|harbou?r|ponds?", _WATER, _BEACH),
    _profile(r"skylines?|blue hour|city lights|cityscapes?", _VIEWPOINT, venues_ok=True),
    _profile(r"architectur\w*|buildings?|historic\w*", _ATTRACTION, ("historic", "building"), ("historic", "monument")),
    _profile(r"streets?|markets?", ("highway", "pedestrian"), ("amenity", "marketplace"), ("place", "square")),
    _profile(r"hik(?:e|es|er|ers|ing)|trails?|trek\w*|backpack\w*", _PEAK, _VIEWPOINT, _RESERVE),
    _profile(r"mountains?|peaks?|summits?", _PEAK, _VIEWPOINT),
    _profile(r"forests?|woods?|woodland", _WOOD, _RESERVE),
    _profile(r"romantic|couples?|engagement|proposals?|weddings?", _PARK, _GARDEN, _VIEWPOINT),
    _profile(r"portraits?|headshots?|family|families|gardens?", _PARK, _GARDEN),
    _profile(r"parks?", _PARK),
    _profile(r"city|urban|downtown", _VIEWPOINT, _ATTRACTION),
    # "night" alone: after the named activities, so a night market is a market.
    _profile(r"night", *_STARGAZING, night_sky=True),
    _profile(r"landscapes?|scenic|viewpoints?|views?|sunsets?|sunrises?|panoram\w*", _VIEWPOINT, _PEAK),
)
_DEFAULT_PROFILE = _profile("", _VIEWPOINT, _PARK)

# Map points that are not places to shoot: companies and homes tagged as
# viewpoints or beaches (seen live in Muscat and San Francisco), private
# property, and nude beaches.
_NOT_A_PLACE_NAME = re.compile(
    r"\b(?:l\.?l\.?c|ltd|inc|trading|private|nudist|naturist|clothing[ -]optional|شركة|مؤسسة)\b",
    re.IGNORECASE,
)
# A home, when a word for one is the whole name; "Cliff House" is a landmark.
_HOME_NAME = re.compile(r"(?:(?:my|our|the) )?(?:home|house)|(?:ال)?(?:بيت|منزل)(?:ي|نا)?", re.IGNORECASE)
# Not listed, but still shoreline: these show where the coast is.
_NUDE_BEACH_NAME = re.compile(r"\b(?:nudist|naturist|clothing[ -]optional)\b", re.IGNORECASE)
# Bars and members' clubs.
_VENUE_NAME = re.compile(r"\b(?:lounge|club)\b", re.IGNORECASE)
_BARE_POINT_KINDS = frozenset({"scenic viewpoint", "beach", "coastal cliff"})

_CATEGORY_BY_TAG: dict[Tag, str] = {
    ("natural", "peak"): "mountain summit",
    ("natural", "waterfall"): "waterfall",
    ("natural", "beach"): "beach",
    ("natural", "water"): "waterfront",
    ("natural", "wood"): "forest",
    ("natural", "cliff"): "coastal cliff",
    ("tourism", "viewpoint"): "scenic viewpoint",
    ("tourism", "attraction"): "landmark",
    ("leisure", "nature_reserve"): "nature reserve",
    ("leisure", "park"): "urban park",
    ("historic", "building"): "historic architecture",
    ("natural", "wetland"): "wetland",
    ("leisure", "garden"): "garden",
    ("historic", "monument"): "monument",
    ("highway", "pedestrian"): "pedestrian street",
    ("amenity", "marketplace"): "market",
    ("place", "square"): "public square",
}


@dataclass(frozen=True)
class LocationCandidate:
    name: str
    latitude: float
    longitude: float
    distance_miles: float
    terrain_type: str
    accessibility_notes: str
    accessibility_difficulty: float
    permit_required: bool
    permit_notes: Optional[str]
    crowd_level: CrowdLevel
    osm_id: int
    image_url: Optional[str]
    image_attribution: Optional[str]
    # Raw OSM facts for travel-style hard constraints. None means untagged.
    fee: Optional[bool] = None
    opening_hours: Optional[str] = None
    wheelchair: Optional[str] = None
    # indoor=yes or covered=yes: an option when it rains.
    indoor: bool = False
    data_source: str = "overpass"
    # OSM element type: "N" (node), "W" (way) or "R" (relation). With osm_id it
    # names the place's own map record, used to look up its linked photo.
    osm_type: Optional[str] = None


class PartialPlaces(list[LocationCandidate]):
    """Places from a search that ran out of time: shown, but not to be cached."""


_CLIFF_WORD = re.compile(r"\bcliffs?\b")
# A coast word inside a name or a figure of speech ("Lake Shore Drive", "the
# North Shore mountains", "a sea of clouds") does not ask for the coast, and the
# shore of a lake is a lake. These are left out before the profiles are matched.
_NOT_THE_COAST = re.compile(
    r"\b(?:(?:\w+ )?shore (?:drive|road|street|avenue|boulevard|parkway)"
    r"|(?:north|south|east|west) shores?"
    r"|(?<=lake )shores?"
    r"|sea of (?:clouds?|fog|mist|lights|flowers|sand|dunes|trees|green)"
    r"|cloud sea)\b"
)


def _profile_for_intent(intent: str) -> _SearchProfile:
    text = _NOT_THE_COAST.sub(" ", intent.lower())
    profile = next((profile for profile in _SEARCH_PROFILES if profile.words.search(text)), _DEFAULT_PROFILE)
    # "Sea cliffs": the cliff asked for shows the coast itself, with or without a beach.
    if profile.coast_only and _CLIFF_WORD.search(text):
        return replace(profile, coast_marks=profile.coast_marks | {"coastal cliff"})
    return profile


def searches_for_night_sky(intent: str) -> bool:
    return _profile_for_intent(intent).night_sky


def _tags_for_intent(intent: str) -> list[Tag]:
    return list(_profile_for_intent(intent).tags)


def _no_candidates_message(profile: _SearchProfile) -> str:
    if profile.coast_only:
        return "No named beach or coast viewpoint found within this radius. Try a larger radius or another activity."
    return "No named locations found matching this description in the given radius."


def _haversine_miles(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlambda = math.radians(lng2 - lng1)
    a = math.sin(dphi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(dlambda / 2) ** 2
    return _EARTH_RADIUS_MILES * 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))


def _build_overpass_query(lat: float, lng: float, radius_meters: float, tags: list[tuple[str, str]]) -> str:
    clauses = []
    for key, value in tags:
        clauses.append(f'node["{key}"="{value}"]["name"](around:{radius_meters},{lat},{lng});')
        clauses.append(f'way["{key}"="{value}"]["name"](around:{radius_meters},{lat},{lng});')
    body = "\n  ".join(clauses)
    return f"[out:json][timeout:{config.OVERPASS_QUERY_TIMEOUT_SECONDS}];\n(\n  {body}\n);\nout center {_MAX_RAW_RESULTS};"


def _search_radii(radius_miles: float) -> list[float]:
    """Search nearby first, expanding only when no named candidates are found."""
    radii: list[float] = []
    for checkpoint in (_FIRST_PASS_RADIUS_MILES, _SECOND_PASS_RADIUS_MILES, _THIRD_PASS_RADIUS_MILES, radius_miles):
        radius = min(radius_miles, checkpoint)
        if radius <= 0:
            continue
        if not radii or abs(radii[-1] - radius) > 0.01:
            radii.append(radius)
    return radii


def _tag_groups(tags: list[tuple[str, str]]) -> list[list[tuple[str, str]]]:
    """Try focused single-tag queries instead of one expensive union query."""
    return [[tag] for tag in tags]


def _endpoint_is_cooling_down(endpoint: str) -> bool:
    return monotonic() < _endpoint_cooldowns.get(endpoint, 0.0)


def _start_endpoint_cooldown(endpoint: str) -> None:
    _endpoint_cooldowns[endpoint] = monotonic() + config.OVERPASS_RATE_LIMIT_COOLDOWN_SECONDS


def _element_coords(element: dict) -> Optional[tuple[float, float]]:
    if "lat" in element and "lon" in element:
        return element["lat"], element["lon"]
    center = element.get("center")
    if center:
        return center["lat"], center["lon"]
    return None


def _infer_terrain(tags: dict) -> str:
    for (key, value), label in _CATEGORY_BY_TAG.items():
        if tags.get(key) == value:
            return label
    return "point of interest"


def _accessibility_notes(tags: dict) -> str:
    notes: list[str] = []
    wheelchair = tags.get("wheelchair")
    if wheelchair == "yes":
        notes.append("wheelchair accessible")
    elif wheelchair == "limited":
        notes.append("limited wheelchair accessibility")
    elif wheelchair == "no":
        notes.append("not wheelchair accessible")

    surface = tags.get("surface")
    if surface:
        notes.append(f"surface: {surface}")

    if tags.get("access") == "private":
        notes.append("access may be private or restricted")

    return "; ".join(notes) if notes else "accessibility unknown -- verify locally"


_TERRAIN_BASE_DIFFICULTY: dict[str, float] = {
    "waterfall": 0.5,
    "nature reserve": 0.4,
    "forest": 0.4,
    "beach": 0.25,
    "scenic viewpoint": 0.25,
    "waterfront": 0.25,
    "urban park": 0.15,
    "landmark": 0.2,
    "historic architecture": 0.15,
    "wetland": 0.4,
    "garden": 0.15,
    "monument": 0.15,
    "pedestrian street": 0.1,
    "market": 0.15,
    "public square": 0.1,
}
# natural=peak/cliff is handled by the explicit override at the bottom of
# _accessibility_difficulty instead of this table, since it must win even
# over a low wheelchair-tagged baseline.
_DEFAULT_TERRAIN_DIFFICULTY = 0.3  # unrecognized tag combination ("point of interest")


def _accessibility_difficulty(tags: dict) -> float:
    """Heuristic 0 (easy) - 1 (very hard) difficulty estimate from OSM tags.

    Starts from a per-terrain baseline -- a waterfall or nature-reserve
    trail starts harder than a roadside viewpoint or urban park -- since
    most OSM features carry no explicit accessibility metadata at all.
    Wheelchair/surface tags, when present, then override or raise it.
    """
    difficulty = _TERRAIN_BASE_DIFFICULTY.get(_infer_terrain(tags), _DEFAULT_TERRAIN_DIFFICULTY)
    wheelchair = tags.get("wheelchair")
    if wheelchair == "yes":
        difficulty = 0.05
    elif wheelchair == "limited":
        difficulty = 0.4
    elif wheelchair == "no":
        difficulty = 0.7

    if tags.get("surface") in ("unpaved", "gravel", "dirt", "ground", "sand"):
        difficulty = max(difficulty, 0.5)
    if tags.get("natural") in ("peak", "cliff"):
        difficulty = max(difficulty, 0.6)

    return min(1.0, difficulty)


def _permit_info(tags: dict) -> tuple[bool, Optional[str]]:
    access = tags.get("access")
    if access in ("permit", "private", "customers"):
        return True, f"OSM tags indicate restricted access ({access}); verify permit requirements before visiting"
    if tags.get("fee") == "yes":
        return True, "a fee is charged at this location per OSM data"
    if "protect_class" in tags or tags.get("boundary") == "protected_area":
        return True, "location is within a protected area; check local permit rules"
    return False, None


def _fee(tags: dict) -> Optional[bool]:
    """True for fee=yes or an amount, False for fee=no, None when untagged or conditional."""
    value = tags.get("fee")
    if not isinstance(value, str):
        return None
    normalized = value.strip().lower()
    if normalized == "no":
        return False
    if normalized == "yes" or any(character.isdigit() for character in normalized):
        return True
    return None


def _opening_hours(tags: dict) -> Optional[str]:
    value = tags.get("opening_hours")
    if isinstance(value, str) and value.strip():
        return value.strip()
    return None


def _wheelchair(tags: dict) -> Optional[str]:
    value = tags.get("wheelchair")
    return value if value in ("yes", "limited", "no") else None


def _indoor(tags: dict) -> bool:
    return tags.get("indoor") == "yes" or tags.get("covered") == "yes"


def _crowd_level(tags: dict) -> CrowdLevel:
    """Best-effort popularity heuristic from OSM notability tags.

    Not a real crowd-sourced signal (Overpass has no foot-traffic data) --
    used only as a reasonable default until a dedicated crowd-data source
    is integrated. A bare `tourism=viewpoint` tag is *not* treated as a
    popularity signal on its own: it's one of the tags Scout searches by
    default, so most candidates carry it -- counting it here would flatten
    nearly every result into the same MEDIUM bucket. Only an actual
    notability tag, or the more deliberate `tourism=attraction` tag, escalates
    a location above LOW.
    """
    notable = any(key in tags for key in ("wikipedia", "wikidata", "wikimedia_commons"))
    is_attraction = tags.get("tourism") == "attraction"
    if notable and is_attraction:
        return CrowdLevel.HIGH
    if notable or is_attraction:
        return CrowdLevel.MEDIUM
    return CrowdLevel.LOW


def _image_info(tags: dict) -> tuple[Optional[str], Optional[str]]:
    """Best-effort real image URL from OSM/Wikimedia tags.

    OSM commonly stores either a direct `image=https://...` value or a
    `wikimedia_commons=File:...` value. We deliberately avoid adding a
    photo API dependency here: when public map metadata has a real image,
    expose it; otherwise the frontend keeps its generated scouting preview.
    """
    image = tags.get("image")
    if isinstance(image, str) and image.startswith(("https://", "http://")):
        return image, "Image from OpenStreetMap metadata"

    commons = tags.get("wikimedia_commons")
    if isinstance(commons, str) and commons.startswith("File:"):
        filename = commons.removeprefix("File:").replace(" ", "_")
        return f"https://commons.wikimedia.org/wiki/Special:FilePath/{filename}", "Image from Wikimedia Commons"

    return None, None


async def _fetch_overpass_json(client: httpx.AsyncClient, endpoint: str, query: str) -> dict:
    started = perf_counter()
    try:
        response = await client.post(
            endpoint,
            data={"data": query},
            headers={"User-Agent": config.HTTP_USER_AGENT},
        )
        response.raise_for_status()
        data = response.json()
        record_upstream_call("overpass", "success", round((perf_counter() - started) * 1000), response.status_code)
    except httpx.HTTPStatusError as exc:
        status_code = exc.response.status_code
        if status_code == 429:
            _start_endpoint_cooldown(endpoint)
            record_upstream_call("overpass", "rate_limited", round((perf_counter() - started) * 1000), status_code)
            raise RateLimitedError(_LOCATION_RATE_LIMIT_MESSAGE) from exc
        record_upstream_call("overpass", "http_error", round((perf_counter() - started) * 1000), status_code)
        raise UpstreamServiceError(_LOCATION_UNAVAILABLE_MESSAGE) from exc
    except httpx.TimeoutException as exc:
        record_upstream_call("overpass", "timeout", round((perf_counter() - started) * 1000), error_type=type(exc).__name__)
        raise UpstreamServiceError(_LOCATION_UNAVAILABLE_MESSAGE) from exc
    except (httpx.HTTPError, ValueError) as exc:
        record_upstream_call("overpass", "error", round((perf_counter() - started) * 1000), error_type=type(exc).__name__)
        raise UpstreamServiceError(_LOCATION_UNAVAILABLE_MESSAGE) from exc

    if not isinstance(data, dict):
        raise UpstreamServiceError(_LOCATION_UNAVAILABLE_MESSAGE)
    remark = data.get("remark")
    if isinstance(remark, str) and "runtime error" in remark.lower():
        raise UpstreamServiceError(_LOCATION_UNAVAILABLE_MESSAGE)
    return data


def _candidate_from_element(origin_lat: float, origin_lng: float, element: dict) -> Optional[LocationCandidate]:
    coords = _element_coords(element)
    if coords is None:
        return None

    tags_dict = element.get("tags", {})
    if not isinstance(tags_dict, dict):
        return None

    name = tags_dict.get("name")
    if not name:
        return None

    elat, elng = coords
    permit_required, permit_notes = _permit_info(tags_dict)
    image_url, image_attribution = _image_info(tags_dict)
    return LocationCandidate(
        name=name,
        latitude=elat,
        longitude=elng,
        distance_miles=round(_haversine_miles(origin_lat, origin_lng, elat, elng), 2),
        terrain_type=_infer_terrain(tags_dict),
        accessibility_notes=_accessibility_notes(tags_dict),
        accessibility_difficulty=_accessibility_difficulty(tags_dict),
        permit_required=permit_required,
        permit_notes=permit_notes,
        crowd_level=_crowd_level(tags_dict),
        osm_id=element.get("id", 0),
        osm_type={"node": "N", "way": "W", "relation": "R"}.get(element.get("type", ""), element.get("osm_type")),
        image_url=image_url,
        image_attribution=image_attribution,
        fee=_fee(tags_dict),
        opening_hours=_opening_hours(tags_dict),
        wheelchair=_wheelchair(tags_dict),
        indoor=_indoor(tags_dict),
    )


def _candidates_from_elements(origin_lat: float, origin_lng: float, elements: object) -> list[LocationCandidate]:
    if not isinstance(elements, list):
        return []

    candidates: list[LocationCandidate] = []
    for element in elements:
        if not isinstance(element, dict):
            continue
        candidate = _candidate_from_element(origin_lat, origin_lng, element)
        if candidate is not None:
            candidates.append(candidate)

    candidates.sort(key=lambda c: c.distance_miles)
    return candidates


async def _find_overpass_locations(
    lat: float, lng: float, radius_miles: float, intent: str, limit: int = 10
) -> list[LocationCandidate]:
    """Find named candidate locations near (lat, lng) matching a shot/activity intent.

    Raises UpstreamServiceError on network failure and NoCandidatesFoundError
    when the search succeeds but nothing named matches within the radius.
    """
    profile = _profile_for_intent(intent)
    tags = list(profile.tags[:_MAX_TAGS_PER_QUERY])

    last_upstream_error: Optional[UpstreamServiceError] = None
    last_rate_limit_error: Optional[RateLimitedError] = None
    successful_queries = 0

    attempt_count = 0
    failed_endpoints: set[str] = set()
    exhausted_attempts = False
    deadline = monotonic() + config.OVERPASS_SEARCH_TIMEOUT_SECONDS

    async with httpx.AsyncClient(timeout=config.OVERPASS_HTTP_TIMEOUT_SECONDS) as client:
        for search_radius_miles in _search_radii(radius_miles):
            # Query all narrow intent tags together so empty tag groups cannot
            # consume the request budget before the radius expands.
            tag_group = tags
            radius_meters = search_radius_miles * 1609.344
            query = _build_overpass_query(lat, lng, radius_meters, tag_group)
            for endpoint_index, endpoint in enumerate(config.OVERPASS_BASE_URLS):
                if endpoint in failed_endpoints:
                    continue
                if _endpoint_is_cooling_down(endpoint):
                    last_rate_limit_error = RateLimitedError(_LOCATION_RATE_LIMIT_MESSAGE)
                    continue

                remaining = deadline - monotonic()
                if attempt_count >= config.OVERPASS_MAX_ATTEMPTS or remaining <= 0:
                    if successful_queries == 0 and last_upstream_error is None:
                        last_upstream_error = UpstreamServiceError(_LOCATION_UNAVAILABLE_MESSAGE)
                    exhausted_attempts = True
                    break

                attempt_count += 1
                client.timeout = httpx.Timeout(min(config.OVERPASS_HTTP_TIMEOUT_SECONDS, remaining))
                try:
                    async with asyncio.timeout(remaining):
                        data = await _fetch_overpass_json(client, endpoint, query)
                except TimeoutError:
                    record_upstream_call("overpass", "timeout", round(remaining * 1000), error_type="TimeoutError")
                    last_upstream_error = UpstreamServiceError(_LOCATION_UNAVAILABLE_MESSAGE)
                    exhausted_attempts = True
                    break
                except RateLimitedError as exc:
                    last_rate_limit_error = exc
                    logger.warning(
                        "OSM candidate query rate-limited radius_miles=%.1f tag_count=%s endpoint_index=%s",
                        search_radius_miles,
                        len(tag_group),
                        endpoint_index,
                    )
                    continue
                except UpstreamServiceError as exc:
                    failed_endpoints.add(endpoint)
                    last_upstream_error = exc
                    logger.warning(
                        "OSM candidate query failed radius_miles=%.1f tag_count=%s endpoint_index=%s",
                        search_radius_miles,
                        len(tag_group),
                        endpoint_index,
                    )
                    continue

                successful_queries += 1
                candidates = _suitable(_candidates_from_elements(lat, lng, data.get("elements", [])), profile)
                if candidates:
                    logger.info(
                        "Found %s OSM candidates radius_miles=%.1f tag_count=%s",
                        len(candidates),
                        search_radius_miles,
                        len(tag_group),
                    )
                    return candidates[:limit]

                break

            if exhausted_attempts:
                break

    if successful_queries == 0 and last_rate_limit_error is not None:
        raise last_rate_limit_error
    if successful_queries == 0 and last_upstream_error is not None:
        raise last_upstream_error

    raise NoCandidatesFoundError(_no_candidates_message(profile))


def _is_not_a_place(candidate: LocationCandidate, profile: _SearchProfile) -> bool:
    if candidate.terrain_type not in _BARE_POINT_KINDS:
        return False
    if _NOT_A_PLACE_NAME.search(candidate.name) or _HOME_NAME.fullmatch(candidate.name.strip()):
        return True
    return not profile.venues_ok and _VENUE_NAME.search(candidate.name) is not None


def _suitable(candidates: list[LocationCandidate], profile: _SearchProfile) -> list[LocationCandidate]:
    """Drop points that are not places, and keep a coastal search on the coast."""
    places = [candidate for candidate in candidates if not _is_not_a_place(candidate, profile)]
    if not profile.coast_only:
        return places
    marks = [
        candidate for candidate in candidates
        if candidate.terrain_type in profile.coast_marks
        and (candidate in places or _NUDE_BEACH_NAME.search(candidate.name))
    ]
    return [
        candidate for candidate in places
        if candidate.terrain_type in profile.coast_marks
        or any(
            _haversine_miles(mark.latitude, mark.longitude, candidate.latitude, candidate.longitude)
            <= _ON_THE_COAST_MILES
            for mark in marks
        )
    ]


def _photon_candidates(
    lat: float, lng: float, radius_miles: float, tags: list[Tag], data: dict, profile: Optional[_SearchProfile] = None
) -> list[LocationCandidate]:
    """Normalize verified GeoJSON facts; never fill missing access tags."""
    features = data.get("features")
    if not isinstance(features, list):
        raise UpstreamServiceError(_LOCATION_UNAVAILABLE_MESSAGE)
    candidates: list[LocationCandidate] = []
    seen: set[tuple[str, int]] = set()
    for feature in features:
        if not isinstance(feature, dict):
            continue
        props = feature.get("properties")
        geometry = feature.get("geometry")
        if not isinstance(props, dict) or not isinstance(geometry, dict) or geometry.get("type") != "Point":
            continue
        coords = geometry.get("coordinates")
        if not isinstance(coords, list) or len(coords) != 2:
            continue
        if any(isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) for v in coords):
            continue
        plng, plat = coords
        if not (-90 <= plat <= 90 and -180 <= plng <= 180):
            continue
        key, value = props.get("osm_key"), props.get("osm_value")
        name, osm_id, osm_type = props.get("name"), props.get("osm_id"), props.get("osm_type")
        if (key, value) not in tags or not isinstance(name, str) or not name.strip():
            continue
        # A "viewpoint" on an industrial estate is a business tagged by mistake
        # (seen live: a generator-hire depot in Muscat).
        area = f"{props.get('locality')} {props.get('district')}".casefold()
        if (key, value) == _VIEWPOINT and "industrial" in area:
            continue
        if isinstance(osm_id, bool) or not isinstance(osm_id, int) or osm_id <= 0 or osm_type not in ("N", "W", "R"):
            continue
        identity = (osm_type, osm_id)
        if identity in seen or _haversine_miles(lat, lng, plat, plng) > radius_miles:
            continue
        raw_tags = {"name": name.strip(), key: value}
        extra = props.get("extra", {})
        if isinstance(extra, dict):
            for tag in ("access", "wheelchair", "surface", "fee", "opening_hours", "indoor", "covered", "image", "wikimedia_commons", "wikipedia", "wikidata"):
                if isinstance(extra.get(tag), str):
                    raw_tags[tag] = extra[tag]
        candidate = _candidate_from_element(lat, lng, {"id": osm_id, "osm_type": osm_type, "lat": plat, "lon": plng, "tags": raw_tags})
        if candidate is not None:
            candidates.append(replace(candidate, data_source="photon"))
            seen.add(identity)
    candidates.sort(key=lambda candidate: candidate.distance_miles)
    if profile is not None:
        candidates = _suitable(candidates, profile)
    return _drop_same_place_duplicates(candidates)


# One place is often mapped twice (a node and an area) under the same name,
# and some names are tagged on several nearby points. Within a mile a viewer
# cannot tell such entries apart, so only the nearest is kept. One stretch of
# sand or cliff also carries several names, so two of a kind closer than half
# a mile are one place too.
_SAME_PLACE_MILES = 1.0
_SAME_STRETCH_MILES = 0.5
_STRETCH_KINDS = frozenset({"beach", "coastal cliff"})


def _is_same_place(candidate: LocationCandidate, other: LocationCandidate) -> bool:
    apart = _haversine_miles(other.latitude, other.longitude, candidate.latitude, candidate.longitude)
    if other.name.strip().casefold() == candidate.name.strip().casefold():
        return apart <= _SAME_PLACE_MILES
    return (
        candidate.terrain_type in _STRETCH_KINDS
        and other.terrain_type == candidate.terrain_type
        and apart <= _SAME_STRETCH_MILES
    )


def _drop_same_place_duplicates(candidates: list[LocationCandidate]) -> list[LocationCandidate]:
    kept: list[LocationCandidate] = []
    for candidate in candidates:
        if not any(_is_same_place(candidate, other) for other in kept):
            kept.append(candidate)
    return kept


# A refused or dropped connection brings no answer and usually clears at once,
# so the request is sent again after each of these pauses (seconds).
_PHOTON_RETRY_PAUSES = (0.5, 1.0)


async def _ask_photon(
    client: httpx.AsyncClient, url: str, params: list[tuple[str, object]], started: float, provider: str
) -> httpx.Response:
    """One Photon request, sent again only if the connection itself fails.

    An error status is an answer, and a timeout has already used the time, so
    neither is retried.
    """
    for pause in (*_PHOTON_RETRY_PAUSES, None):
        try:
            return await client.get(url, params=params, headers={"User-Agent": config.HTTP_USER_AGENT})
        except (httpx.NetworkError, httpx.RemoteProtocolError) as exc:
            if pause is None:
                raise
            record_upstream_call(provider, "retry", round((perf_counter() - started) * 1000), error_type=type(exc).__name__)
            await asyncio.sleep(pause)


async def _find_photon_locations(lat: float, lng: float, radius_miles: float, intent: str, limit: int) -> list[LocationCandidate]:
    profile = _profile_for_intent(intent)
    # Photon reverse searches nearby POIs by principal OSM tags. Unlike text
    # search this does not depend on the place name containing an English word.
    # One request per tag, so a common tag (fifty downtown viewpoints) cannot
    # push a rarer, farther one (a beach) out of the results.
    params: list[tuple[str, object]] = [
        ("lat", lat), ("lon", lng), ("radius", min(radius_miles * 1.609344, 5000)),
        ("limit", _PHOTON_RESULTS_PER_TAG), ("lang", "en"),
    ]
    started = perf_counter()
    features: list = []
    cut_short: Optional[Exception] = None
    try:
        async with httpx.AsyncClient(timeout=config.PHOTON_TIMEOUT_SECONDS) as client:
            try:
                async with asyncio.timeout(config.PHOTON_PLACES_TIMEOUT_SECONDS):
                    # One at a time on one kept connection: the public server
                    # answers one address about once a second, so sending them
                    # together saves no time and opens a connection for each.
                    for key, value in profile.tags:
                        response = await _ask_photon(
                            client, config.PHOTON_BASE_URL, [*params, ("osm_tag", f"{key}:{value}")], started, "photon")
                        response.raise_for_status()
                        data = response.json()
                        if not isinstance(data, dict) or not isinstance(data.get("features"), list):
                            raise ValueError("expected feature collection")
                        features.extend(data["features"])
            except (httpx.TimeoutException, TimeoutError) as exc:
                cut_short = exc
        candidates = _photon_candidates(lat, lng, radius_miles, list(profile.tags), {"features": features}, profile)
        # Out of time with nothing to show is a failure, not "nothing here".
        if cut_short is not None and not candidates:
            raise cut_short
    except httpx.HTTPStatusError as exc:
        outcome = "rate_limited" if exc.response.status_code == 429 else "http_error"
        record_upstream_call("photon", outcome, round((perf_counter() - started) * 1000), exc.response.status_code)
        if exc.response.status_code == 429:
            raise RateLimitedError(_LOCATION_RATE_LIMIT_MESSAGE) from exc
        raise UpstreamServiceError(_LOCATION_UNAVAILABLE_MESSAGE) from exc
    except (httpx.TimeoutException, TimeoutError) as exc:
        record_upstream_call("photon", "timeout", round((perf_counter() - started) * 1000), error_type=type(exc).__name__)
        raise UpstreamServiceError(_LOCATION_UNAVAILABLE_MESSAGE) from exc
    except (httpx.HTTPError, ValueError, UpstreamServiceError) as exc:
        record_upstream_call("photon", "error", round((perf_counter() - started) * 1000), error_type=type(exc).__name__)
        raise UpstreamServiceError(_LOCATION_UNAVAILABLE_MESSAGE) from exc
    if cut_short is not None:
        record_upstream_call("photon", "partial", round((perf_counter() - started) * 1000), error_type=type(cut_short).__name__)
        return PartialPlaces(candidates[:limit])
    record_upstream_call("photon", "success", round((perf_counter() - started) * 1000), response.status_code)
    if not candidates:
        raise NoCandidatesFoundError(_no_candidates_message(profile))
    return candidates[:limit]


async def _take_provider_slot(limiter: TokenBucket) -> None:
    """Queue briefly for an outbound limiter, or say Scout is busy."""
    if not await limiter.acquire(max_wait=config.RATE_LIMIT_MAX_WAIT_SECONDS):
        raise RateLimitedError(BUSY_MESSAGE)


async def find_locations(lat: float, lng: float, radius_miles: float, intent: str, limit: int = 10) -> list[LocationCandidate]:
    """Fetch named OSM places through the configured free provider."""
    await _take_provider_slot(_rate_limiter)
    if config.LOCATIONS_PROVIDER == "photon":
        return await _find_photon_locations(lat, lng, radius_miles, intent, limit)
    if config.LOCATIONS_PROVIDER == "overpass":
        return await _find_overpass_locations(lat, lng, radius_miles, intent, limit)
    raise UpstreamServiceError("Location provider configuration is invalid.")


_destination_cache: TTLCache[list[dict]] = TTLCache()

# Transit platforms and stops share their city's name ("Jakarta LRT" appears
# once per platform), so they crowd real destinations out of the list.
_DESTINATION_SKIPPED_OSM_KEYS = frozenset({"railway", "public_transport"})
_SETTLEMENT_VALUES = frozenset({"city", "town", "village", "hamlet", "municipality"})
_AREA_TYPES = frozenset({"district", "locality"})
_DESTINATION_LIMIT = 6


def _destination_kind(props: dict) -> str:
    """A short, user-facing label that tells same-named results apart."""
    place_type = props.get("type")
    osm_value = props.get("osm_value")
    if place_type == "country":
        return "Country"
    if place_type == "state":
        return "Region"
    if place_type == "county":
        return "County"
    if osm_value in _SETTLEMENT_VALUES or place_type == "city":
        return "City"
    if place_type in _AREA_TYPES:
        return "Area"
    if place_type == "street":
        return "Street"
    # Only a bare building or house point is an address; a university or
    # museum with a street number is still a place.
    if place_type == "house" and props.get("osm_key") in ("building", "place"):
        return "Address"
    return "Place"


def _destination_priority(kind: str) -> int:
    """Settlements and administrative areas before landmarks and addresses."""
    return 0 if kind in ("City", "Country", "Region", "County", "Area") else 1


async def search_destinations(query: str) -> list[dict]:
    """Resolve a named origin with Photon; cache and rate-limit public lookups."""
    query = query.strip()
    if len(query) < 2 or len(query) > 120:
        from server.errors import InvalidRequestError
        raise InvalidRequestError("Enter between 2 and 120 characters for a destination.")

    async def fetch() -> list[dict]:
        await _take_provider_slot(_destination_rate_limiter)
        started = perf_counter()
        try:
            async with asyncio.timeout(config.PHOTON_TIMEOUT_SECONDS):
                async with httpx.AsyncClient(timeout=config.PHOTON_TIMEOUT_SECONDS) as client:
                    response = await _ask_photon(client, config.PHOTON_SEARCH_BASE_URL,
                        [("q", query), ("limit", 12), ("lang", "en")], started, "photon_search")
                    response.raise_for_status()
                    data = response.json()
            if not isinstance(data, dict) or not isinstance(data.get("features"), list):
                raise ValueError("expected feature collection")
            results = []
            seen: set[tuple[str, str, str]] = set()
            for feature in data["features"]:
                if not isinstance(feature, dict):
                    continue
                props, geometry = feature.get("properties", {}), feature.get("geometry", {})
                if not isinstance(props, dict) or not isinstance(geometry, dict) or geometry.get("type") != "Point":
                    continue
                coords = geometry.get("coordinates")
                name = props.get("name")
                if not isinstance(name, str) or not name.strip() or not isinstance(coords, list) or len(coords) != 2:
                    continue
                if any(isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) for v in coords):
                    continue
                lng, lat = coords
                if not (-90 <= lat <= 90 and -180 <= lng <= 180):
                    continue
                if props.get("osm_key") in _DESTINATION_SKIPPED_OSM_KEYS:
                    continue
                region = ", ".join(dict.fromkeys(v for v in [props.get("city"), props.get("state"), props.get("country")] if isinstance(v, str) and v != name))
                kind = _destination_kind(props)
                key = (name.strip().casefold(), region.casefold(), kind)
                if key in seen:
                    continue
                seen.add(key)
                results.append({"name": name, "region": region, "latitude": lat, "longitude": lng,
                    "kind": kind, "description": "OpenStreetMap search result", "tags": [], "featured": False})
            # Stable sort: keeps Photon's relevance order within each group.
            results.sort(key=lambda result: _destination_priority(result["kind"]))
            record_upstream_call("photon_search", "success", round((perf_counter() - started) * 1000), response.status_code)
            return results[:_DESTINATION_LIMIT]
        except httpx.HTTPStatusError as exc:
            record_upstream_call("photon_search", "http_error", round((perf_counter() - started) * 1000), exc.response.status_code)
            if exc.response.status_code == 429:
                raise RateLimitedError(_LOCATION_RATE_LIMIT_MESSAGE) from exc
            raise UpstreamServiceError("Destination search is unavailable. Use exact coordinates or try again.") from exc
        except (httpx.HTTPError, TimeoutError, ValueError) as exc:
            record_upstream_call("photon_search", "error", round((perf_counter() - started) * 1000), error_type=type(exc).__name__)
            raise UpstreamServiceError("Destination search is unavailable. Use exact coordinates or try again.") from exc
    return await _destination_cache.get_or_fetch(query.casefold(), config.LOCATIONS_CACHE_TTL_SECONDS, fetch)

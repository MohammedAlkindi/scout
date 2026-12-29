"""Centralized environment-variable configuration.

All external service endpoints and tunables are read here once so no other
module reaches into ``os.environ`` directly.

ASSUMPTION: Scout deliberately uses free, keyless APIs -- Open-Meteo for
weather and OpenStreetMap via Photon for locations -- so the project runs
with zero API keys and zero signup friction. The environment variables
below only override hosting endpoints, timeouts, and rate limits; there is
nothing secret to configure.
"""

from __future__ import annotations

import os


def _env_float(name: str, default: float) -> float:
    raw = os.environ.get(name)
    return float(raw) if raw else default


def _env_int(name: str, default: int) -> int:
    raw = os.environ.get(name)
    return int(raw) if raw else default


def _env_csv(name: str, default: tuple[str, ...]) -> tuple[str, ...]:
    raw = os.environ.get(name)
    if not raw:
        return default
    values = tuple(value.strip() for value in raw.split(",") if value.strip())
    return values or default


OPEN_METEO_BASE_URL = os.environ.get("OPEN_METEO_BASE_URL", "https://api.open-meteo.com/v1/forecast")
LOCATIONS_PROVIDER = os.environ.get("SCOUT_LOCATIONS_PROVIDER", "photon")
PHOTON_BASE_URL = os.environ.get("PHOTON_BASE_URL", "https://photon.komoot.io/reverse")
PHOTON_SEARCH_BASE_URL = os.environ.get("PHOTON_SEARCH_BASE_URL", "https://photon.komoot.io/api/")
PHOTON_TIMEOUT_SECONDS = _env_float("SCOUT_PHOTON_TIMEOUT_SECONDS", 10.0)
# A place search sends one request per kind of place, so it has longer in all.
PHOTON_PLACES_TIMEOUT_SECONDS = _env_float("SCOUT_PHOTON_PLACES_TIMEOUT_SECONDS", 20.0)

OVERPASS_BASE_URL = os.environ.get("OVERPASS_BASE_URL", "https://overpass.private.coffee/api/interpreter")
OVERPASS_BASE_URLS = _env_csv(
    "OVERPASS_BASE_URLS",
    (
        OVERPASS_BASE_URL,
        "https://maps.mail.ru/osm/tools/overpass/api/interpreter",
    ),
)

# Overpass blocks requests without a descriptive User-Agent.
HTTP_USER_AGENT = os.environ.get("SCOUT_HTTP_USER_AGENT", "Scout/1.0 (https://github.com/MohammedAlkindi/scout)")

HTTP_TIMEOUT_SECONDS = _env_float("SCOUT_HTTP_TIMEOUT_SECONDS", 12.0)
OVERPASS_HTTP_TIMEOUT_SECONDS = _env_float("SCOUT_OVERPASS_HTTP_TIMEOUT_SECONDS", 20.0)
OVERPASS_QUERY_TIMEOUT_SECONDS = _env_int("SCOUT_OVERPASS_QUERY_TIMEOUT_SECONDS", 15)
OVERPASS_MAX_ATTEMPTS = _env_int("SCOUT_OVERPASS_MAX_ATTEMPTS", 8)
OVERPASS_SEARCH_TIMEOUT_SECONDS = _env_float("SCOUT_OVERPASS_SEARCH_TIMEOUT_SECONDS", 45.0)
OVERPASS_RATE_LIMIT_COOLDOWN_SECONDS = _env_float("SCOUT_OVERPASS_RATE_LIMIT_COOLDOWN_SECONDS", 60.0)

# Current conditions drift within minutes; geography does not.
WEATHER_CACHE_TTL_SECONDS = _env_int("SCOUT_WEATHER_CACHE_TTL_SECONDS", 600)
LOCATIONS_CACHE_TTL_SECONDS = _env_int("SCOUT_LOCATIONS_CACHE_TTL_SECONDS", 86400)

WEATHER_RATE_LIMIT_MAX_CALLS = _env_int("SCOUT_WEATHER_RATE_LIMIT_MAX_CALLS", 20)
WEATHER_RATE_LIMIT_PER_SECONDS = _env_float("SCOUT_WEATHER_RATE_LIMIT_PER_SECONDS", 60.0)

LOCATIONS_RATE_LIMIT_MAX_CALLS = _env_int("SCOUT_LOCATIONS_RATE_LIMIT_MAX_CALLS", 10)
LOCATIONS_RATE_LIMIT_PER_SECONDS = _env_float("SCOUT_LOCATIONS_RATE_LIMIT_PER_SECONDS", 60.0)

# How long a request queues for one of those outbound slots before it is told
# Scout is busy.
RATE_LIMIT_MAX_WAIT_SECONDS = _env_float("SCOUT_RATE_LIMIT_MAX_WAIT_SECONDS", 8.0)

# Photos and opening hours for shortlisted places: their OSM tags via
# Nominatim lookup, then Wikidata and Wikimedia Commons. Keyless; see
# place_media.py.
PLACE_MEDIA_ENABLED = os.environ.get("SCOUT_PLACE_MEDIA", "on").lower() not in ("0", "off", "false", "no")
NOMINATIM_LOOKUP_URL = os.environ.get("NOMINATIM_LOOKUP_URL", "https://nominatim.openstreetmap.org/lookup")
WIKIDATA_API_URL = os.environ.get("WIKIDATA_API_URL", "https://www.wikidata.org/w/api.php")
COMMONS_API_URL = os.environ.get("COMMONS_API_URL", "https://commons.wikimedia.org/w/api.php")
PLACE_MEDIA_TIMEOUT_SECONDS = _env_float("SCOUT_PLACE_MEDIA_TIMEOUT_SECONDS", 4.0)
PLACE_MEDIA_DEADLINE_SECONDS = _env_float("SCOUT_PLACE_MEDIA_DEADLINE_SECONDS", 6.0)
PLACE_MEDIA_RATE_LIMIT_MAX_CALLS = _env_int("SCOUT_PLACE_MEDIA_RATE_LIMIT_MAX_CALLS", 30)
PLACE_MEDIA_RATE_LIMIT_PER_SECONDS = _env_float("SCOUT_PLACE_MEDIA_RATE_LIMIT_PER_SECONDS", 60.0)

# GET /api/diagnostics lists recent requests, including rough search
# locations, so it answers 404 unless switched on.
DIAGNOSTICS_ENABLED = os.environ.get("SCOUT_DIAGNOSTICS", "off").lower() in ("1", "on", "true", "yes")

# Applied per client IP in the HTTP API layer, protecting both our backend
# and the free upstream providers from being hammered through it.
API_CLIENT_RATE_LIMIT_MAX_CALLS = _env_int("SCOUT_API_CLIENT_RATE_LIMIT_MAX_CALLS", 30)
API_CLIENT_RATE_LIMIT_PER_SECONDS = _env_float("SCOUT_API_CLIENT_RATE_LIMIT_PER_SECONDS", 60.0)

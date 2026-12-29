"""Photos and opening hours for shortlisted places, from their own map records.

Photon does not return OpenStreetMap's `wikimedia_commons`, `image`,
`wikidata` or `opening_hours` tags, so recommendations from the default
provider arrive without photos or hours. This module looks up the few
places that make the shortlist by OSM element ID and follows only links the
place itself carries:

1. Nominatim's lookup endpoint returns the element's tags (`extratags`).
2. A `wikimedia_commons=File:...` tag, or an `image` tag that points at
   Wikimedia Commons, names the photo directly.
3. Otherwise a `wikidata=Q...` tag is followed to the item's image (P18).
4. Wikimedia Commons supplies a sized thumbnail, the author and the licence.

There is no search by name or distance, so a photo is never of a different
place. Images hosted outside Wikimedia Commons are skipped because their
licence is unknown. Every step is keyless, cached, rate-limited and bounded
by one deadline; on any failure the place simply keeps no photo.
"""

from __future__ import annotations

import asyncio
import html
import logging
import re
from dataclasses import dataclass
from time import perf_counter
from typing import Iterable, Optional
from urllib.parse import unquote, urlparse

import httpx

from server import config
from server.cache import TTLCache
from server.observability import record_upstream_call
from server.rate_limiter import TokenBucket

logger = logging.getLogger("scout.place_media")

_THUMB_WIDTH = 960
_ELEMENT_TYPES = ("N", "W", "R")
_QID = re.compile(r"^Q[1-9][0-9]{0,11}$")
_TAG = re.compile(r"<[^>]+>")

_rate_limiter = TokenBucket(config.PLACE_MEDIA_RATE_LIMIT_MAX_CALLS, config.PLACE_MEDIA_RATE_LIMIT_PER_SECONDS)
# Nominatim's public service allows at most one request per second.
_nominatim_limiter = TokenBucket(1, 1.1)
_cache: TTLCache["PlaceMedia"] = TTLCache()


@dataclass(frozen=True)
class PlaceMedia:
    image_url: Optional[str] = None
    image_attribution: Optional[str] = None
    image_source_url: Optional[str] = None
    opening_hours: Optional[str] = None


_EMPTY = PlaceMedia()

ElementRef = tuple[str, int]


def _ref_key(ref: ElementRef) -> str:
    return f"{ref[0]}{ref[1]}"


def commons_file_from_tags(tags: dict) -> Optional[str]:
    """The Commons file name a place's tags link to, without the File: prefix."""
    commons = tags.get("wikimedia_commons")
    if isinstance(commons, str) and commons.startswith("File:") and len(commons) > 5:
        return commons.removeprefix("File:").replace("_", " ").strip()
    image = tags.get("image")
    if isinstance(image, str):
        try:
            parsed = urlparse(image.strip())
        except ValueError:
            return None
        if parsed.scheme in ("http", "https") and parsed.hostname in ("commons.wikimedia.org", "upload.wikimedia.org"):
            path = unquote(parsed.path)
            if "/File:" in path:
                return path.rsplit("/File:", 1)[1].replace("_", " ").strip() or None
            if "Special:FilePath/" in path:
                return path.rsplit("Special:FilePath/", 1)[1].replace("_", " ").strip() or None
            if parsed.hostname == "upload.wikimedia.org" and "/thumb/" not in path:
                return path.rsplit("/", 1)[-1].replace("_", " ").strip() or None
        if image.startswith("File:"):
            return image.removeprefix("File:").replace("_", " ").strip() or None
    return None


def wikidata_id_from_tags(tags: dict) -> Optional[str]:
    value = tags.get("wikidata")
    if isinstance(value, str) and _QID.match(value.strip()):
        return value.strip()
    return None


def opening_hours_from_tags(tags: dict) -> Optional[str]:
    value = tags.get("opening_hours")
    if isinstance(value, str) and 0 < len(value.strip()) <= 255:
        return value.strip()
    return None


def _plain(text: object, limit: int = 80) -> Optional[str]:
    if not isinstance(text, str):
        return None
    cleaned = " ".join(html.unescape(_TAG.sub(" ", text)).split()).replace(" ,", ",")
    if not cleaned:
        return None
    return cleaned if len(cleaned) <= limit else cleaned[: limit - 1].rstrip() + "…"


_IMAGE_HOSTS = ("upload.wikimedia.org", "thumb.wikimedia.org")


def _wikimedia_image_url(value: object) -> Optional[str]:
    """An https Wikimedia image URL without tracking parameters, else None."""
    if not isinstance(value, str):
        return None
    try:
        parsed = urlparse(value)
    except ValueError:
        return None
    if parsed.scheme != "https" or parsed.hostname not in _IMAGE_HOSTS:
        return None
    return parsed._replace(query="", fragment="").geturl()


def credit_line(author: Optional[str], licence: Optional[str]) -> str:
    """"Jane Doe, CC BY-SA 4.0, Wikimedia Commons" with whatever is known."""
    return ", ".join(part for part in (author, licence, "Wikimedia Commons") if part)


async def _get_json(
    client: httpx.AsyncClient, provider: str, method: str, url: str, wrap_list: bool = False, **kwargs
) -> dict:
    await _rate_limiter.acquire()
    started = perf_counter()
    try:
        response = await client.request(method, url, **kwargs)
        response.raise_for_status()
        data = response.json()
    except httpx.HTTPStatusError as exc:
        record_upstream_call(provider, "http_error", round((perf_counter() - started) * 1000), exc.response.status_code)
        raise
    except (httpx.HTTPError, ValueError) as exc:
        record_upstream_call(provider, "error", round((perf_counter() - started) * 1000), error_type=type(exc).__name__)
        raise
    record_upstream_call(provider, "success", round((perf_counter() - started) * 1000), response.status_code)
    if wrap_list and isinstance(data, list):
        return {"items": data}
    if not isinstance(data, dict):
        raise ValueError("expected a JSON object")
    return data


async def _element_tags(client: httpx.AsyncClient, refs: list[ElementRef]) -> dict[ElementRef, dict]:
    """Tags for OSM elements from Nominatim's lookup endpoint (one request).

    Nominatim's usage policy allows light use like this: at most one request
    a second (enforced by _nominatim_limiter), an identifying User-Agent, and
    cached results.
    """
    await _nominatim_limiter.acquire()
    data = await _get_json(
        client,
        "nominatim_lookup",
        "GET",
        config.NOMINATIM_LOOKUP_URL,
        params={
            "osm_ids": ",".join(f"{kind}{osm_id}" for kind, osm_id in refs),
            "format": "jsonv2",
            "extratags": "1",
        },
        wrap_list=True,
    )
    found: dict[ElementRef, dict] = {}
    for item in data.get("items", []):
        if not isinstance(item, dict):
            continue
        kind = {"node": "N", "way": "W", "relation": "R"}.get(item.get("osm_type", ""))
        osm_id = item.get("osm_id")
        tags = item.get("extratags") or {}
        if kind is not None and isinstance(osm_id, int) and isinstance(tags, dict):
            found[(kind, osm_id)] = tags
    return found


async def _wikidata_images(client: httpx.AsyncClient, qids: list[str]) -> dict[str, str]:
    data = await _get_json(
        client,
        "wikidata",
        "GET",
        config.WIKIDATA_API_URL,
        params={"action": "wbgetentities", "ids": "|".join(qids), "props": "claims", "format": "json"},
    )
    images: dict[str, str] = {}
    for qid, entity in (data.get("entities") or {}).items():
        claims = entity.get("claims") if isinstance(entity, dict) else None
        statements = claims.get("P18") if isinstance(claims, dict) else None
        if not isinstance(statements, list):
            continue
        for statement in statements:
            value = (((statement or {}).get("mainsnak") or {}).get("datavalue") or {}).get("value")
            if isinstance(value, str) and value.strip():
                images[qid] = value.strip()
                break
    return images


async def _commons_details(client: httpx.AsyncClient, files: list[str]) -> dict[str, PlaceMedia]:
    data = await _get_json(
        client,
        "wikimedia_commons",
        "GET",
        config.COMMONS_API_URL,
        params={
            "action": "query",
            "titles": "|".join(f"File:{name}" for name in files),
            "prop": "imageinfo",
            "iiprop": "url|extmetadata",
            "iiurlwidth": str(_THUMB_WIDTH),
            "iiextmetadatafilter": "Artist|LicenseShortName",
            "format": "json",
        },
    )
    query = data.get("query") or {}
    # Commons normalises titles ("File:a_b.jpg" -> "File:A b.jpg"); map them back.
    renamed = {item.get("to"): item.get("from") for item in query.get("normalized", []) if isinstance(item, dict)}
    details: dict[str, PlaceMedia] = {}
    for page in (query.get("pages") or {}).values():
        if not isinstance(page, dict) or "missing" in page:
            continue
        info = (page.get("imageinfo") or [None])[0]
        if not isinstance(info, dict):
            continue
        thumb = _wikimedia_image_url(info.get("thumburl") or info.get("url"))
        if thumb is None:
            continue
        meta = info.get("extmetadata") or {}
        author = _plain((meta.get("Artist") or {}).get("value"))
        licence = _plain((meta.get("LicenseShortName") or {}).get("value"), 40)
        title = page.get("title")
        requested = renamed.get(title, title)
        name = str(requested).removeprefix("File:").replace("_", " ")
        details[name] = PlaceMedia(
            image_url=thumb,
            image_attribution=credit_line(author, licence),
            image_source_url=info.get("descriptionurl") if isinstance(info.get("descriptionurl"), str) else None,
        )
    return details


async def _fetch(refs: list[ElementRef]) -> dict[ElementRef, PlaceMedia]:
    headers = {"User-Agent": config.HTTP_USER_AGENT}
    async with httpx.AsyncClient(timeout=config.PLACE_MEDIA_TIMEOUT_SECONDS, headers=headers) as client:
        tags_by_ref = await _element_tags(client, refs)
        files: dict[ElementRef, str] = {}
        hours: dict[ElementRef, Optional[str]] = {}
        wikidata: dict[ElementRef, str] = {}
        for ref, tags in tags_by_ref.items():
            hours[ref] = opening_hours_from_tags(tags)
            file = commons_file_from_tags(tags)
            if file is not None:
                files[ref] = file
            elif (qid := wikidata_id_from_tags(tags)) is not None:
                wikidata[ref] = qid
        if wikidata:
            try:
                p18 = await _wikidata_images(client, sorted(set(wikidata.values())))
            except (httpx.HTTPError, ValueError) as exc:
                logger.warning("place_media_wikidata_failed reason=%s", type(exc).__name__)
                p18 = {}
            for ref, qid in wikidata.items():
                if qid in p18:
                    files[ref] = p18[qid].replace("_", " ")
        commons: dict[str, PlaceMedia] = {}
        if files:
            try:
                commons = await _commons_details(client, sorted(set(files.values())))
            except (httpx.HTTPError, ValueError) as exc:
                logger.warning("place_media_commons_failed reason=%s", type(exc).__name__)
        results: dict[ElementRef, PlaceMedia] = {}
        for ref in refs:
            photo = commons.get(files.get(ref, ""), _EMPTY)
            results[ref] = PlaceMedia(
                image_url=photo.image_url,
                image_attribution=photo.image_attribution,
                image_source_url=photo.image_source_url,
                opening_hours=hours.get(ref),
            )
        return results


async def lookup(refs: Iterable[ElementRef]) -> dict[ElementRef, PlaceMedia]:
    """Media for the given OSM elements. Never raises; unknown places map to no media."""
    wanted = [ref for ref in dict.fromkeys(refs) if ref[0] in _ELEMENT_TYPES and isinstance(ref[1], int) and ref[1] > 0]
    if not wanted:
        return {}
    results: dict[ElementRef, PlaceMedia] = {}
    missing: list[ElementRef] = []
    for ref in wanted:
        cached = _cache.peek(_ref_key(ref))
        if cached is None:
            missing.append(ref)
        else:
            results[ref] = cached
    if missing:
        try:
            fetched = await asyncio.wait_for(_fetch(missing), timeout=config.PLACE_MEDIA_DEADLINE_SECONDS)
        except (asyncio.TimeoutError, httpx.HTTPError, ValueError) as exc:
            logger.warning("place_media_unavailable reason=%s count=%d", type(exc).__name__, len(missing))
            return results
        for ref, media in fetched.items():
            _cache.put(_ref_key(ref), media, config.LOCATIONS_CACHE_TTL_SECONDS)
            results[ref] = media
    return results

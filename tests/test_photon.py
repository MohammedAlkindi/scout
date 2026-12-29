"""Photon integration contracts: real GeoJSON shape, radius and failure semantics."""
import asyncio
from copy import deepcopy

import httpx
import pytest
from fastapi.testclient import TestClient

from server import config, observability, orchestration
from server.api import app
from server.cache import TTLCache
from server.errors import NoCandidatesFoundError, RateLimitedError, UpstreamServiceError
from server.services import locations
from server.services.scorer import WeatherSnapshot
from server.services.weather import ConditionsResult

FEATURE = {
    "type": "Feature", "properties": {"name": "Ghubrah Beach Park", "osm_type": "W", "osm_id": 566691932,
                                      "osm_key": "leisure", "osm_value": "park"},
    "geometry": {"type": "Point", "coordinates": [58.4048825, 23.603328]},
}


def transport(monkeypatch, respond):
    client_class = httpx.AsyncClient
    monkeypatch.setattr(locations.httpx, "AsyncClient", lambda **kwargs: client_class(transport=httpx.MockTransport(respond), **kwargs))
    monkeypatch.setattr(config, "LOCATIONS_PROVIDER", "photon")


def test_photon_uses_category_filter_and_preserves_unknown_access(monkeypatch):
    requests = []

    def respond(request):
        requests.append(request)
        return httpx.Response(200, json={"features": [FEATURE]})

    transport(monkeypatch, respond)
    result = asyncio.run(locations.find_locations(23.5793, 58.4025, 15, "park walk"))
    assert result[0].name == "Ghubrah Beach Park"
    assert result[0].data_source == "photon"
    assert result[0].fee is None and result[0].opening_hours is None and result[0].wheelchair is None
    assert "unknown" in result[0].accessibility_notes
    assert requests[0].method == "GET"
    assert requests[0].url.params.get_list("osm_tag") == ["leisure:park"]
    assert float(requests[0].url.params["radius"]) == pytest.approx(24.14016)


def test_photon_rejects_wrong_category_out_of_radius_and_invalid_coordinates():
    variants = [deepcopy(FEATURE) for _ in range(5)]
    variants[0]["properties"]["osm_value"] = "restaurant"
    variants[1]["geometry"]["coordinates"] = [55.27, 25.20]
    variants[2]["geometry"]["coordinates"] = [float("nan"), 23.60]
    variants[3]["properties"]["name"] = ""
    variants[4]["properties"]["osm_id"] = None
    result = locations._photon_candidates(23.5793, 58.4025, 15, [("leisure", "park")],
                                          {"features": variants + [FEATURE, FEATURE]})
    assert len(result) == 1
    assert result[0].osm_id == 566691932


@pytest.mark.parametrize("status,error", [(429, RateLimitedError), (503, UpstreamServiceError)])
def test_photon_http_errors_remain_structured(monkeypatch, status, error):
    calls = []
    transport(monkeypatch, lambda request: calls.append(request) or httpx.Response(status))
    with pytest.raises(error):
        asyncio.run(locations.find_locations(23.5793, 58.4025, 15, "park"))
    assert len(calls) == 1  # an answered request is not asked again


@pytest.mark.parametrize("body,error", [({"features": []}, NoCandidatesFoundError), ({"features": None}, UpstreamServiceError), ([], UpstreamServiceError)])
def test_photon_empty_and_malformed_responses_are_distinct(monkeypatch, body, error):
    transport(monkeypatch, lambda request: httpx.Response(200, json=body))
    with pytest.raises(error):
        asyncio.run(locations.find_locations(23.5793, 58.4025, 15, "park"))


def test_photon_timeout_is_an_upstream_error(monkeypatch):
    calls = []

    def respond(request):
        calls.append(request)
        raise httpx.ReadTimeout("upstream slow", request=request)

    transport(monkeypatch, respond)
    with pytest.raises(UpstreamServiceError):
        asyncio.run(locations.find_locations(23.5793, 58.4025, 15, "park"))
    assert len(calls) == 1  # a slow server is not asked again


@pytest.fixture
def upstream_events(monkeypatch):
    """The upstream_call records of one test alone."""
    fresh = observability.Telemetry()
    monkeypatch.setattr(observability, "telemetry", fresh)
    return lambda: [event for event in fresh.snapshot()["recent_events"] if event["event"] == "upstream_call"]


@pytest.mark.parametrize("failure", [httpx.ConnectError, httpx.ReadError, httpx.RemoteProtocolError])
def test_a_dropped_connection_is_asked_again(monkeypatch, upstream_events, failure):
    calls = []

    def respond(request):
        calls.append(request)
        if len(calls) < 3:
            raise failure("connection lost", request=request)
        return httpx.Response(200, json={"features": [FEATURE]})

    transport(monkeypatch, respond)
    monkeypatch.setattr(locations, "_PHOTON_RETRY_PAUSES", (0, 0), raising=False)
    result = asyncio.run(locations.find_locations(23.5793, 58.4025, 15, "park"))
    assert result[0].name == "Ghubrah Beach Park"
    assert [(event["outcome"], event.get("error_type")) for event in upstream_events()] == [
        ("retry", failure.__name__), ("retry", failure.__name__), ("success", None)]


def test_a_connection_that_stays_down_names_the_failure(monkeypatch, upstream_events):
    def respond(request):
        raise httpx.ConnectError("refused", request=request)

    transport(monkeypatch, respond)
    monkeypatch.setattr(locations, "_PHOTON_RETRY_PAUSES", (0, 0), raising=False)
    with pytest.raises(UpstreamServiceError):
        asyncio.run(locations.find_locations(23.5793, 58.4025, 15, "park"))
    assert upstream_events()[-1]["outcome"] == "error"
    assert upstream_events()[-1].get("error_type") == "ConnectError"


def test_a_dropped_connection_is_asked_again_for_a_destination(monkeypatch, upstream_events):
    calls = []

    def respond(request):
        calls.append(request)
        if len(calls) == 1:
            raise httpx.ConnectError("refused", request=request)
        return httpx.Response(200, json={"features": []})

    transport(monkeypatch, respond)
    monkeypatch.setattr(locations, "_PHOTON_RETRY_PAUSES", (0, 0))
    monkeypatch.setattr(locations, "_destination_cache", TTLCache())
    assert asyncio.run(locations.search_destinations("Muscat")) == []
    assert [(event["provider"], event["outcome"]) for event in upstream_events()] == [
        ("photon_search", "retry"), ("photon_search", "success")]


def test_tag_requests_are_sent_one_at_a_time(monkeypatch):
    sent = open_now = most_open = 0

    async def respond(request):
        nonlocal sent, open_now, most_open
        sent += 1
        open_now += 1
        most_open = max(most_open, open_now)
        await asyncio.sleep(0.01)
        open_now -= 1
        return httpx.Response(200, json={"features": []})

    transport(monkeypatch, respond)
    with pytest.raises(NoCandidatesFoundError):
        asyncio.run(locations.find_locations(23.5793, 58.4025, 15, "beach"))
    assert (sent, most_open) == (3, 1)


def test_photon_recommendation_reaches_api_with_live_source_not_demo(monkeypatch):
    transport(monkeypatch, lambda request: httpx.Response(200, json={"features": [FEATURE]}))
    monkeypatch.setattr(orchestration, "_locations_cache", TTLCache())

    async def conditions(*args):
        return ConditionsResult(current=WeatherSnapshot(cloud_cover_pct=25, wind_speed_mph=5,
                                visibility_miles=10, precipitation_probability_pct=0, temperature_f=80), forecast_24h=[])

    monkeypatch.setattr(orchestration, "_fetch_conditions_cached", conditions)
    response = TestClient(app).post("/api/recommendation", json={"latitude": 23.5793, "longitude": 58.4025,
                                    "intent": "park walk", "radius_miles": 15, "shot_type": "landscape"})
    assert response.status_code == 200
    data = response.json()
    assert data["demo_mode"] is False
    assert data["recommendations"][0]["location_name"] == "Ghubrah Beach Park"
    assert "Photon (Komoot)" in data["source_note"]
    assert "may be missing" in data["source_note"]


def _point(name, osm_type, osm_id, lng, lat):
    return {
        "properties": {"name": name, "osm_key": "tourism", "osm_value": "viewpoint", "osm_id": osm_id, "osm_type": osm_type},
        "geometry": {"type": "Point", "coordinates": [lng, lat]},
    }


COASTAL_SUNSET = "sunset landscape near the coast with foreground texture"


def _feature(name, key, value, osm_id, lat, lng, extra=None):
    properties = {"name": name, "osm_key": key, "osm_value": value, "osm_id": osm_id, "osm_type": "N"}
    if extra:
        properties["extra"] = extra
    return {"properties": properties, "geometry": {"type": "Point", "coordinates": [lng, lat]}}


def _answer_by_tag(features):
    """Return only the features whose tag the request asked for, as Photon does."""
    def respond(request):
        wanted = set(request.url.params.get_list("osm_tag"))
        matched = [f for f in features if f"{f['properties']['osm_key']}:{f['properties']['osm_value']}" in wanted]
        return httpx.Response(200, json={"features": matched})
    return respond


def test_coastal_search_returns_only_places_on_the_coast(monkeypatch):
    # San Francisco: lounges, a company and a house downtown; a beach and an overlook beside it.
    transport(monkeypatch, _answer_by_tag([
        _feature("The View Lounge", "tourism", "viewpoint", 1, 37.7853, -122.4047),
        _feature("Top of the Mark", "tourism", "viewpoint", 2, 37.7917, -122.4101),
        _feature("Mirrors L.L.C", "tourism", "viewpoint", 3, 37.7880, -122.4070),
        _feature("بيت", "tourism", "viewpoint", 4, 37.7881, -122.4071),
        _feature("Baker Beach", "natural", "beach", 5, 37.7936, -122.4837),
        _feature("Baker Beach Overlook", "tourism", "viewpoint", 6, 37.7945, -122.4830),
        _feature("Private Beach", "natural", "beach", 7, 37.8060, -122.4500),
        # A members' club (seen live in Muscat) and a nude beach are not places to shoot.
        _feature("Ras Al Hamra Club Beach", "natural", "beach", 8, 37.8000, -122.4700),
        _feature("Baker Beach (Clothing-Optional Area)", "natural", "beach", 9, 37.7970, -122.4830),
    ]))
    result = asyncio.run(locations.find_locations(37.7879, -122.4075, 15, COASTAL_SUNSET))
    assert sorted(place.name for place in result) == ["Baker Beach", "Baker Beach Overlook"]


def test_a_beach_that_is_not_a_place_does_not_make_a_coast(monkeypatch):
    transport(monkeypatch, _answer_by_tag([
        _feature("Private Beach", "natural", "beach", 1, 37.8060, -122.4500),
        _feature("Hillside Overlook", "tourism", "viewpoint", 2, 37.8065, -122.4500),
    ]))
    with pytest.raises(NoCandidatesFoundError, match="coast"):
        asyncio.run(locations.find_locations(37.7879, -122.4075, 15, COASTAL_SUNSET))


@pytest.mark.parametrize("intent", ["coastal cliffs", "sea cliffs", "cliffs by the ocean"])
def test_sea_cliffs_need_no_mapped_beach(monkeypatch, intent):
    transport(monkeypatch, _answer_by_tag([
        _feature("Cliffs of Moher", "natural", "cliff", 1, 52.9715, -9.4309),
        _feature("O'Brien's Tower Viewpoint", "tourism", "viewpoint", 2, 52.9719, -9.4305),
        _feature("Inland Viewpoint", "tourism", "viewpoint", 3, 52.9715, -9.3000),
    ]))
    result = asyncio.run(locations.find_locations(52.9715, -9.4309, 15, intent))
    assert sorted(place.name for place in result) == ["Cliffs of Moher", "O'Brien's Tower Viewpoint"]


def test_only_a_name_that_is_just_a_home_is_dropped(monkeypatch):
    # "بيت" (house) was seen live in Muscat; Cliff House is a San Francisco landmark.
    transport(monkeypatch, _answer_by_tag([
        _feature("Cliff House", "tourism", "viewpoint", 1, 37.7785, -122.5137),
        _feature("بيت", "tourism", "viewpoint", 2, 37.7781, -122.5130),
        _feature("My Home", "tourism", "viewpoint", 3, 37.7782, -122.5131),
    ]))
    result = asyncio.run(locations.find_locations(37.7749, -122.4194, 15, "scenic viewpoint"))
    assert [place.name for place in result] == ["Cliff House"]


def test_a_nude_beach_is_not_listed_but_still_marks_the_coast(monkeypatch):
    # San Francisco: the only beach within 0.35 miles of Immigrant Point Overlook
    # is the clothing-optional end of Baker Beach.
    transport(monkeypatch, _answer_by_tag([
        _feature("Baker Beach (Clothing-Optional Area)", "natural", "beach", 1, 37.7970, -122.4830),
        _feature("Immigrant Point Overlook", "tourism", "viewpoint", 2, 37.7962, -122.4779),
    ]))
    result = asyncio.run(locations.find_locations(37.7879, -122.4075, 15, COASTAL_SUNSET))
    assert [place.name for place in result] == ["Immigrant Point Overlook"]


def test_coastal_search_with_no_coast_nearby_says_so(monkeypatch):
    transport(monkeypatch, _answer_by_tag([_feature("City Viewpoint", "tourism", "viewpoint", 1, 37.79, -122.41)]))
    with pytest.raises(NoCandidatesFoundError, match="coast"):
        asyncio.run(locations.find_locations(37.7879, -122.4075, 15, COASTAL_SUNSET))


@pytest.mark.parametrize("name", ["The View Lounge", "Mirrors L.L.C", "Al Noor Trading", "بيت"])
def test_scenic_search_skips_points_that_are_not_places(monkeypatch, name):
    transport(monkeypatch, _answer_by_tag([
        _feature(name, "tourism", "viewpoint", 1, 23.5880, 58.3830),
        _feature("Lighthouse Point", "tourism", "viewpoint", 2, 23.5900, 58.3850),
    ]))
    result = asyncio.run(locations.find_locations(23.5880, 58.3829, 15, "scenic viewpoint for landscape photography"))
    assert [place.name for place in result] == ["Lighthouse Point"]


def test_a_viewpoint_inside_an_industrial_estate_is_not_a_place(monkeypatch):
    # Aggreko, a generator-hire company in Muscat, is mapped as a viewpoint.
    depot = _feature("Aggreko", "tourism", "viewpoint", 1, 23.5880, 58.3830)
    depot["properties"]["locality"] = "Ghala Industrial Area"
    transport(monkeypatch, _answer_by_tag([depot, _feature("Lighthouse Point", "tourism", "viewpoint", 2, 23.5900, 58.3850)]))
    result = asyncio.run(locations.find_locations(23.5880, 58.3829, 15, "scenic viewpoint for landscape photography"))
    assert [place.name for place in result] == ["Lighthouse Point"]


def test_one_stretch_of_sand_does_not_fill_the_results(monkeypatch):
    # Coronado: three names along one beach (seen live), and another beach miles away.
    transport(monkeypatch, _answer_by_tag([
        _feature("Central Beach", "natural", "beach", 1, 32.6842, -117.1870),
        _feature("Coronado Beach", "natural", "beach", 2, 32.6831, -117.1859),
        _feature("North Beach", "natural", "beach", 3, 32.6805, -117.1801),
        _feature("Ocean Beach", "natural", "beach", 4, 32.7500, -117.2520),
    ]))
    result = asyncio.run(locations.find_locations(32.7157, -117.1638, 15, COASTAL_SUNSET))
    assert [place.name for place in result] == ["Central Beach", "Ocean Beach"]


def test_a_failed_tag_request_fails_the_search_and_is_not_remembered(monkeypatch):
    # Half an answer must not stand for a day: with the summit request
    # refused, "scenic viewpoint" would be viewpoints only until the cache expired.
    features = [
        _feature("Lighthouse Point", "tourism", "viewpoint", 1, 23.5900, 58.3850),
        _feature("Jebel Peak", "natural", "peak", 2, 23.6000, 58.3900),
    ]
    refused = {"natural:peak"}
    asked = []

    def respond(request):
        tags = tuple(request.url.params.get_list("osm_tag"))
        asked.append(tags)
        if refused & set(tags):
            return httpx.Response(429)
        return _answer_by_tag(features)(request)

    transport(monkeypatch, respond)
    monkeypatch.setattr(orchestration, "_locations_cache", TTLCache())
    search = (23.5880, 58.3829, 15, "scenic viewpoint for landscape photography", 60)

    with pytest.raises(RateLimitedError):
        asyncio.run(orchestration._find_locations_cached(*search))
    # A request for each kind of place: the viewpoints came back, the summits did not.
    one_per_tag = [("tourism:viewpoint",), ("natural:peak",)]
    assert asked == one_per_tag
    refused.clear()
    asked.clear()
    places = asyncio.run(orchestration._find_locations_cached(*search))
    assert asked == one_per_tag  # both asked again: neither answer was kept
    assert sorted(place.name for place in places) == ["Jebel Peak", "Lighthouse Point"]


@pytest.mark.parametrize(
    "query",
    ["radius_miles=nan", "radius_miles=inf", "radius_miles=0", "radius_miles=101", "limit=-1", "limit=0", "limit=61"],
)
def test_the_locations_route_refuses_a_radius_or_limit_out_of_range(monkeypatch, query):
    asked = []

    def respond(request):
        asked.append(request)
        return httpx.Response(200, json={"features": []})

    transport(monkeypatch, respond)
    response = TestClient(app).get(f"/api/locations?lat=23.58&lng=58.40&intent=park&{query}")
    assert response.status_code == 422
    assert asked == []


def test_recommendation_ranks_places_beyond_the_ten_nearest(monkeypatch):
    # Fourteen nearer parks carry a notability tag (busier); the fifteenth is quiet.
    parks = [_feature(f"Park {i}", "leisure", "park", i, 23.5793 + i * 0.0005, 58.4025, {"wikidata": f"Q{i}"})
             for i in range(1, 15)]
    parks.append(_feature("Quiet Park", "leisure", "park", 99, 23.5793 + 15 * 0.0005, 58.4025))
    transport(monkeypatch, _answer_by_tag(parks))
    monkeypatch.setattr(orchestration, "_locations_cache", TTLCache())

    async def conditions(*args):
        return ConditionsResult(current=WeatherSnapshot(cloud_cover_pct=25, wind_speed_mph=5,
                                visibility_miles=10, precipitation_probability_pct=0, temperature_f=80), forecast_24h=[])

    monkeypatch.setattr(orchestration, "_fetch_conditions_cached", conditions)
    response = TestClient(app).post("/api/recommendation", json={"latitude": 23.5793, "longitude": 58.4025,
                                    "intent": "park walk", "radius_miles": 15, "shot_type": "landscape"})
    assert response.status_code == 200
    assert response.json()["recommendations"][0]["location_name"] == "Quiet Park"


def test_same_place_mapped_twice_is_listed_once():
    data = {"features": [
        # A node and an area for one viewpoint, 30 m apart.
        _point("De' Gosbaster", "N", 1, 106.8270, -6.1750),
        _point("De' Gosbaster", "W", 2, 106.8272, -6.1752),
        # The same name on another point half a mile away (seen live in Jakarta).
        _point("De' Gosbaster", "N", 5, 106.8326, -6.1790),
        # Same name far away is a different place and stays.
        _point("De' Gosbaster", "N", 3, 106.9000, -6.2500),
        _point("Monas Park", "W", 4, 106.8273, -6.1754),
    ]}
    candidates = locations._photon_candidates(-6.1754, 106.8272, 15, [("tourism", "viewpoint")], data)
    names = [(candidate.name, candidate.osm_type, candidate.osm_id) for candidate in candidates]
    nearby = [("De' Gosbaster", "N", 1), ("De' Gosbaster", "W", 2), ("De' Gosbaster", "N", 5)]
    assert sum(names.count(entry) for entry in nearby) == 1
    assert ("De' Gosbaster", "N", 3) in names
    assert ("Monas Park", "W", 4) in names
    assert all(candidate.osm_type in ("N", "W") for candidate in candidates)


def _beach_search_that_stalls(monkeypatch, stall):
    """Beaches answer at once; the next request, for cliffs, stalls while `stalls` holds it."""
    beaches = [_feature("Central Beach", "natural", "beach", 1, 32.6842, -117.1870)]
    stalls, asked = [stall], []

    async def respond(request):
        tag = request.url.params["osm_tag"]
        asked.append(tag)
        if tag != "natural:beach" and stalls:
            await stalls[0](request)
        return _answer_by_tag(beaches)(request)

    transport(monkeypatch, respond)
    monkeypatch.setattr(config, "PHOTON_TIMEOUT_SECONDS", 0.2)
    monkeypatch.setattr(config, "PHOTON_PLACES_TIMEOUT_SECONDS", 0.2, raising=False)
    return beaches, stalls, asked


async def _hang(request):
    await asyncio.sleep(60)


async def _read_timeout(request):
    raise httpx.ReadTimeout("upstream slow", request=request)


BEACH_SEARCH = (32.7157, -117.1638, 15, "beach")


@pytest.mark.parametrize("stall", [_hang, _read_timeout], ids=["search deadline", "request timeout"])
def test_a_search_out_of_time_shows_the_places_that_answered(monkeypatch, upstream_events, stall):
    _beach_search_that_stalls(monkeypatch, stall)
    places = asyncio.run(locations.find_locations(*BEACH_SEARCH))
    assert [place.name for place in places] == ["Central Beach"]
    assert upstream_events()[-1]["outcome"] == "partial"


def test_an_unfinished_search_is_not_remembered(monkeypatch):
    beaches, stalls, asked = _beach_search_that_stalls(monkeypatch, _hang)
    monkeypatch.setattr(orchestration, "_locations_cache", TTLCache())

    def search():
        return sorted(place.name for place in asyncio.run(orchestration._find_locations_cached(*BEACH_SEARCH, 60)))

    assert search() == ["Central Beach"]
    stalls.clear()
    beaches.append(_feature("Ocean Beach", "natural", "beach", 2, 32.7500, -117.2520))
    assert search() == ["Central Beach", "Ocean Beach"]
    asked.clear()
    assert search() == ["Central Beach", "Ocean Beach"]
    assert asked == []  # the finished search is remembered


def test_a_search_out_of_time_with_nothing_to_show_does_not_claim_there_is_nothing(monkeypatch):
    beaches, _, _ = _beach_search_that_stalls(monkeypatch, _hang)
    beaches.clear()
    with pytest.raises(UpstreamServiceError):
        asyncio.run(locations.find_locations(*BEACH_SEARCH))


def test_a_whole_search_may_take_longer_than_one_request(monkeypatch, upstream_events):
    answer = _answer_by_tag([_feature("Central Beach", "natural", "beach", 1, 32.6842, -117.1870)])

    async def respond(request):
        await asyncio.sleep(0.15)
        return answer(request)

    transport(monkeypatch, respond)
    monkeypatch.setattr(config, "PHOTON_TIMEOUT_SECONDS", 0.3)
    monkeypatch.setattr(config, "PHOTON_PLACES_TIMEOUT_SECONDS", 5.0, raising=False)
    places = asyncio.run(locations.find_locations(*BEACH_SEARCH))
    assert [place.name for place in places] == ["Central Beach"]
    assert upstream_events()[-1]["outcome"] == "success"

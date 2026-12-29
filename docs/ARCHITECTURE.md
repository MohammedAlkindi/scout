# Scout Architecture

Scout is built around one shared recommendation engine with two thin
transport layers:

- FastAPI for the browser application.
- MCP for agent/tool workflows.

The important rule is that recommendation logic does not live in either
transport layer. HTTP routes and MCP tools validate inputs, call
`server/orchestration.py`, and return typed responses.

## System Shape

```text
Browser UI
  src/*.ts
  public/index.html
  public/styles.css
        |
        v
FastAPI routes
  server/api.py
        |
        v
Shared orchestration
  server/orchestration.py
        |
        v
Service layer
  server/services/golden_hour.py
  server/services/weather.py
  server/services/locations.py
  server/services/scorer.py

MCP client
        |
        v
MCP tools
  server/mcp_server.py
        |
        v
Shared orchestration
```

## Backend Boundaries

`server/api.py`
: Defines the HTTP API, request models, rate limiting dependency, structured
error handlers, and static file mount. It should stay transport-focused.

`server/mcp_server.py`
: Registers MCP tools and returns the same typed schemas used by the HTTP API.
It should not duplicate recommendation logic.

`server/orchestration.py`
: Coordinates validation, caching, service calls, scoring, ranking, response
shaping, confidence labels, reason tags, caveats, and the narrow bundled demo
fallback for the Muscat sample flow.

`server/services/golden_hour.py`
: Pure solar-position math. No network calls, no cache, deterministic tests.

`server/services/weather.py`
: Open-Meteo integration. Handles provider response parsing and safe upstream
errors.

`server/services/locations.py`
: OpenStreetMap integration through Photon or Overpass. Converts tags into
terrain, access, permit, crowd, and image metadata signals. The activity
named in the intent picks what to search for (the first matching profile
wins; coast words in a road name, a compass shore or a "sea of clouds" are
ignored). Photon is asked once per tag, up to 50 places each, one request at a
time on one connection (the public server answers one address about once a
second); a refused or dropped connection is retried after 0.5 and 1 seconds, here
and in the destination lookup. One request has 10 seconds and a whole search 20;
when time runs out after some places have arrived, those are returned and not
cached. A coastal search
keeps beaches (and cliffs, when the search asks for them) and only those
viewpoints or cliffs within 0.35 mile of one (a nude beach is not listed but
still counts);
viewpoints and beaches named like a company, private property, nude beach,
lounge or club, or named only "house" or "home", are dropped (lounges and
clubs stay for skyline searches). Recommendations rank up to 60 of the
result; `/api/locations` returns the nearest `limit` (10 by default).

`server/services/scorer.py`
: Pure scoring model. This is intentionally network-free so the ranking logic
can be tested without mocks.

`server/observability.py`
: Process-local structured telemetry. It records API outcomes, upstream
latency, Scout errors, and recommendation summaries using coarse coordinate
buckets rather than raw user intent or precise location history.

## Frontend Boundaries

`src/main.ts`
: Application bootstrap, session lifecycle, navigation, and top-level render
flow.

`src/api.ts`
: Typed fetch wrapper for the Scout HTTP API.

`src/storage.ts`
: Local browser persistence for sessions and preferences.

`src/share.ts`
: Read-only share-link encoding/decoding for recommendation responses. Shared
links hydrate into local sessions without a database.

`src/settings.ts`
: Preferences panel behavior and theme handling.

`src/destinations.ts`, `src/activities.ts`
: Destination suggestions (a few curated anchors merged with live
`/api/destinations` results, deduplicated) and the activity catalogue sent to
the API as `intent` and `shot_type`.

`src/time.ts`, `src/units.ts`
: Light windows in the destination's IANA time zone (from the response's
`timezone`) with the device time alongside; radius and distance in the user's
units, converted to miles only at the API boundary.

`src/views/search.ts`, `src/views/combobox.ts`
: The search step: destination and activity comboboxes, Advanced options
(radius, priority, exact coordinates) and the recovery panel.

`src/views/results.ts`, `src/views/place.ts`, `src/views/fieldPlan.ts`
: The shortlist, shared place pieces (photo slot, score breakdown, report)
and the place detail with its field plan.

`src/types.ts`
: Shared TypeScript types mirroring backend response contracts.

`public/styles.css`
: Design tokens, layout, states, and responsive behavior.

`public/assets/`
: TypeScript output, committed because the Vercel build inventories public
files before the custom build runs. Rebuild it with `npm run build`; do not
edit it by hand. CI rejects stale output.

## Request Flow

1. The user picks a destination (search, device location or exact
   coordinates) and an activity.
2. The browser sends a location, intent, radius, and optional shot type to
   `POST /api/recommendation`.
3. FastAPI validates the request and applies client-IP rate limiting.
4. Orchestration fetches candidate places from Photon (default) or Overpass
   (optional) using an intent-derived tag query.
5. Orchestration fetches current and hourly weather from Open-Meteo, which
   also resolves the origin's IANA time zone.
6. Solar windows are computed locally using deterministic math.
7. Each candidate is scored against each upcoming light window.
8. The best window per candidate is ranked.
9. The response includes score breakdowns, confidence, reason tags, caveats,
   map coordinates, and image metadata when available.
10. The frontend renders a map-first overview and recommendation cards.
11. Users can copy a read-only share link for the result; opening that URL
    creates a local shared session and removes the share payload from the
    address bar to avoid duplicate imports on reload.

If the request matches the bundled Muscat sunset demo and a live provider fails,
orchestration returns a `demo_mode` response with static Muscat place candidates
and freshly calculated light windows. General user searches do not use this
fallback; they surface structured, recoverable errors.

## Caching And Rate Limiting

Scout uses in-process TTL caches:

- Weather: short TTL because conditions change quickly.
- Locations: longer TTL because geography changes slowly.

Scout also has token-bucket rate limiters:

- Inbound HTTP API rate limiting per client IP.
- Outbound weather rate limiting.
- Outbound location search rate limiting.

This is enough for a public prototype and small deployment. A multi-instance
production deployment would eventually move cache/rate-limit state to a shared
store.

## Data Sources

Scout deliberately uses keyless public data sources:

- Open-Meteo for weather.
- OpenStreetMap for places, through Photon by default or Overpass when
  configured.
- Place photos and opening hours for the shortlisted places only
  (`server/services/place_media.py`): the place's own OSM tags from
  Nominatim's lookup endpoint, then Wikidata's image (P18) when the place
  links a Wikidata item, then the thumbnail, author and licence from the
  Wikimedia Commons API. Only links the place carries are followed (no
  search by name), only Commons-hosted images are used, results are cached
  for a day, and the whole lookup has a 6-second deadline after which the
  places simply keep no photo. It runs after ranking, so it never changes
  the order. Coverage on 30 Nov 2026: 5 of 36 recommendations across six
  cities had a photo, 1 had hours.
- OpenStreetMap embeds and links for maps/directions.

This keeps local setup simple and avoids committed credentials. The tradeoff is
that place metadata quality varies by region.

## Error Handling

Raw provider errors should not reach the client. Service modules translate
network failures, malformed provider payloads, and empty result sets into
Scout-specific errors. The HTTP layer maps those to small JSON responses:

```json
{
  "error": "Location search is temporarily unavailable.",
  "code": "upstream_unavailable",
  "retryable": true,
  "recovery_hint": "Retry once. If it keeps failing, use the bundled Muscat demo scout for a guaranteed product walkthrough."
}
```

Unexpected exceptions are logged server-side and returned as a generic user-safe
message.

The API emits structured telemetry for HTTP requests, upstream calls, expected
Scout errors, and recommendations. Recommendation telemetry stores shot type,
result count, elapsed time, demo-mode usage, score, radius bucket, and coarse
coordinate bucket. Scout's own log lines hold no raw provider payloads, raw
intent text, precise coordinates, or credentials. The web server's access log
does keep the query string of `GET /api/locations` and `GET /api/conditions`;
the page sends its coordinates in a `POST` body instead. httpx's own request lines are kept out
(its logger is at `WARNING`), because provider URLs carry coordinates; a
failed upstream call records its exception class, never its message. `GET /api/diagnostics` exposes the
process-local counters and recent events only when `SCOUT_DIAGNOSTICS=on`; it
answers `404` otherwise, because those events name rough search locations.

## Extension Points

Good next places to extend the architecture:

- Add a provider interface for paid place imagery while keeping OSM as the
  default.
- Export telemetry to a hosted sink when Scout needs multi-instance or
  long-retention observability.
- Add account-backed saved scouts behind a storage layer without changing the
  scoring model.
- Add snapshot-style visual regression testing around the map-first result page.

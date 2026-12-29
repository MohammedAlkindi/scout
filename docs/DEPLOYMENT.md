# Deployment

Scout is configured for Vercel with a static TypeScript frontend and a Python
FastAPI backend.

## Current Target

Production URL:

```text
https://scoutphotography.vercel.app
```

## Files

| File | Purpose |
| --- | --- |
| `vercel.json` | Builds the frontend, uses the native FastAPI preset, and redirects `/` to `/index.html`. |
| `app.py` | Explicit native FastAPI entrypoint. API paths are preserved without internal rewrites. |
| `.vercelignore` | Excludes local secrets, virtualenvs, node modules, and test output. |
| `requirements.txt` | Python dependencies for the API runtime. |
| `package.json` | TypeScript build and browser test scripts. |

## Build

Vercel runs:

```bash
npm ci && npm run build
```

The TypeScript compiler writes browser JavaScript into `public/assets/`. These deployable modules are committed because the native backend builder inventories public files before running its custom build. Rebuild and include changed modules with any TypeScript change. The postbuild check verifies the entrypoint and its imports, and CI rejects differences between the shipped modules and compiler output.

## Routing

Expected public routing:

```text
/              -> /index.html
/index.html    -> static frontend
/assets/*      -> static frontend assets
/api/*         -> FastAPI through app.py, with the original URL path
```

The FastAPI application mounts `public/` locally. On Vercel, the platform serves that directory from its CDN; the application does not mount it again.

## Environment Variables

Scout does not require API keys for its default providers.

Optional environment variables:

| Variable | Purpose |
| --- | --- |
| `SCOUT_LOCATIONS_PROVIDER` | `photon` (default) or `overpass` (optional legacy backend). |
| `PHOTON_SEARCH_BASE_URL` | Origin search endpoint for `/api/destinations`; defaults to `https://photon.komoot.io/api/`. |
| `PHOTON_BASE_URL` | Photon reverse endpoint; defaults to `https://photon.komoot.io/reverse`. |
| `SCOUT_PHOTON_TIMEOUT_SECONDS` | HTTP timeout for each Photon request, and the deadline for a destination lookup; defaults to `10` seconds. |
| `SCOUT_PHOTON_PLACES_TIMEOUT_SECONDS` | Deadline for a whole place search (one request per kind of place); defaults to `20` seconds. |
| `SCOUT_PLACE_MEDIA` | `on` (default) or `off`. Looks up linked photos and opening hours for shortlisted places. |
| `NOMINATIM_LOOKUP_URL` | Defaults to `https://nominatim.openstreetmap.org/lookup`. Scout sends at most one request a second, as Nominatim's policy requires, and caches results for a day. |
| `WIKIDATA_API_URL`, `COMMONS_API_URL` | Defaults to the public Wikidata and Wikimedia Commons APIs. |
| `SCOUT_PLACE_MEDIA_TIMEOUT_SECONDS`, `SCOUT_PLACE_MEDIA_DEADLINE_SECONDS` | Per-request timeout (`4`) and overall deadline (`6`) for the photo lookup. |
| `OPEN_METEO_BASE_URL` | Override weather provider endpoint. |
| `OVERPASS_BASE_URL` | Override Overpass endpoint. |
| `OVERPASS_BASE_URLS` | Optional comma-separated Overpass-compatible endpoint list for failover. Defaults to the primary Overpass endpoint plus the VK Maps mirror (availability varies). |
| `SCOUT_OVERPASS_QUERY_TIMEOUT_SECONDS` | Overpass query timeout embedded in the Overpass query. Defaults to `15`. |
| `SCOUT_OVERPASS_HTTP_TIMEOUT_SECONDS` | HTTP timeout for each Overpass request. Defaults to `20`. |
| `SCOUT_OVERPASS_MAX_ATTEMPTS` | Maximum focused Overpass attempts per location search. Defaults to `8`. |
| `SCOUT_OVERPASS_SEARCH_TIMEOUT_SECONDS` | Overall location-search request budget; defaults to `45` seconds. |
| `SCOUT_OVERPASS_RATE_LIMIT_COOLDOWN_SECONDS` | In-process cooldown after an Overpass `429`. Defaults to `60`. |
| `SCOUT_HTTP_USER_AGENT` | Project-identifying User-Agent sent to map providers. |
| `SCOUT_HTTP_TIMEOUT_SECONDS` | Outbound HTTP timeout. |
| `SCOUT_WEATHER_CACHE_TTL_SECONDS` | Weather cache TTL. |
| `SCOUT_LOCATIONS_CACHE_TTL_SECONDS` | Location cache TTL. |
| `SCOUT_RATE_LIMIT_MAX_WAIT_SECONDS` | How long a request queues for an outbound map or weather slot before it gets a "Scout is busy" `429`. Destination typing and place searches queue separately. Defaults to `8`. |
| `SCOUT_API_CLIENT_RATE_LIMIT_MAX_CALLS` | Per-client API bucket size. |
| `SCOUT_API_CLIENT_RATE_LIMIT_PER_SECONDS` | Per-client API rate window. |
| `SCOUT_DIAGNOSTICS` | `off` (default). `on` opens `/api/diagnostics`, which shows rough locations of recent searches; leave it off on the public deployment. |

Do not commit `.env`, `.env.local`, provider credentials, or Vercel tokens.

## Deploy Commands

Link the project once:

```bash
npx vercel link --yes --project scout
```

Deploy production:

```bash
npx vercel deploy --prod --yes
```

Verify after deploy:

```bash
curl https://scoutphotography.vercel.app/api/health
curl -i https://scoutphotography.vercel.app/api/diagnostics   # expect 404
curl https://scoutphotography.vercel.app/index.html
```

Demo-day smoke check:

1. Open `https://scoutphotography.vercel.app`.
2. Confirm `Try Muscat sunset scout` appears in the sidebar.
3. Open the demo session and verify the map, ranked cards, trust badges, and
   report export buttons render.
4. Start a new scout from a city destination such as `Dubai` and verify the
   session uses that destination label before running an activity.
5. Copy or open the read-only share link and verify it recreates the scout
   result without signing in.
6. Start a live scout with manual coordinates near Muscat
   (`23.5793, 58.4025`) and activity `Coastal sunset`.
7. If a provider is slow, the Muscat demo-style request should return
   `demo_mode: true` instead of leaving the user with a dead end.

Check recent server errors:

```bash
npx vercel logs scoutphotography.vercel.app --since 10m --status-code 500 --limit 20 --expand
```

## Common Issues

Root returns 404
: Confirm `vercel.json` redirects `/` to `/index.html`.

`/api/health` returns HTML
: Confirm only `/api/:path*` is rewritten to `api/index.py`; do not add a
catch-all rewrite for every path.

Static frontend works but API fails
: Check Vercel function logs and confirm `requirements.txt` includes the Python
runtime dependencies.

Local app works but deployed app cannot load assets
: Run `npm run build` and confirm `public/assets/` is generated before deploy.

Location search returns `Location provider is rate-limited`
: OpenStreetMap Overpass returned `429 Too Many Requests`. This usually means a
broad intent or dense-city radius produced an expensive location query. Scout
mitigates this by searching named features only, using narrower tags for generic
photo intents, and expanding from a small radius before trying the full radius.
If it still happens, retry with a more specific intent such as `sunset
landscape`, `beach portraits`, or `urban architecture`, or reduce the search
radius.

Location search returns `Location search is temporarily unavailable`
: The location provider timed out, failed, or returned an unexpected response.
Check recent function logs with:

```bash
npx vercel logs scoutphotography.vercel.app --since 15m --limit 100 --expand
```

For the bundled Muscat sunset demo, Scout should fall back to a static demo
plan if the live provider fails. For all other searches, the frontend should
show a structured recovery panel with retry and demo actions.

Demo session is missing
: Clear local storage or use the New Scout flow once. The frontend now ensures
the bundled `Try Muscat sunset scout` session exists on app startup without
creating duplicates.

### Live-provider resilience

The default backend is [Photon by Komoot](https://github.com/komoot/photon), a keyless OpenStreetMap geocoder whose reverse endpoint supports nearby principal-tag filters. Scout queries only the activity categories, validates coordinates/OSM identities, rejects results beyond the requested straight-line radius, deduplicates, and ranks the candidates with live Open-Meteo weather and calculated light windows. Missing fee, access, opening-hour and image fields stay unknown; the response identifies Photon and explains the coverage limits.

Komoot allows reasonable project usage of the public endpoint, without an availability guarantee. Scout keeps the existing map cache (24 hours), outbound rate limits, a 10-second request timeout and a 20-second search deadline; one search sends at most three requests, one per searched tag. Do not use this public service for bulk extraction. OpenStreetMap contributors remain credited by the map and the response source note. Photon is an index of OSM, not an observation that a place is currently open.

`SCOUT_LOCATIONS_PROVIDER=overpass` retains the legacy Overpass backend for explicitly configured deployments. Its optional endpoints, retry settings and cooldowns above apply only to that backend. Genuine provider outages retain the explicitly labeled Muscat demo fallback; outside demo-eligible requests the API returns structured errors.


## Planning-release smoke checks

Search for a destination outside the built-in anchors (for example Jakarta), then run a live scout. Confirm `/api/destinations` returns real coordinates, recommendations identify Photon/Open-Meteo without demo fallback, the light windows are labelled in the destination's time zone and none has already ended. Change radius and priority under Advanced options and scout again. Choose a place, edit notes/checklist, reload, and check persistence. Download both field brief and calendar; the latter must use UTC timestamps and escaped/folded iCalendar text. Shared result links must exclude private notes. At phone width, verify dialogs close with Escape, focus returns, the step bar stays reachable, and page width fits the viewport. Also check location permission denied, an unknown place name, and a reload on the plan view.

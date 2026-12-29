# Changelog

User-visible changes to Scout. Dates are when the change reached `main`.

## Unreleased

### Security

- The diagnostics endpoint, which listed recent searches with their rough
  locations, is now closed. It answers 404 unless switched on for local
  debugging.
- Searching from the page no longer writes your exact coordinates to the server
  log.

### Fixed

- Night-sky searches offer the dark hours between dusk and dawn, not golden or
  blue hour.
- Likely rain, poor visibility, gales and heavy cloud now lower the whole
  score; a stormy evening no longer scores around 70, and an overcast night sky
  no longer scores in the 80s.
- A busy service now says so. A request that would queue more than eight
  seconds for a map or weather slot gets a "Scout is busy" message, and the
  page stops waiting after 45 seconds instead of spinning.
- Every screen now links the licences of the data it shows: OpenStreetMap
  places (ODbL) and Open-Meteo weather (CC BY 4.0).
- Each activity now searches for its own kind of place. A coastal search
  returns beaches, and viewpoints or cliffs beside one, instead of downtown
  viewpoints; night sky looks for peaks and reserves; portraits for parks and
  gardens.
- A search with nothing in its radius says so. Near Muscat it no longer shows
  the bundled demo and claims the live providers were down.
- Map points named like a company, private property, a nude beach, a lounge or
  a club, or just "house", are no longer offered as viewpoints or beaches, and
  neither are viewpoints pinned inside an industrial estate.
- One beach mapped under several names is listed once.
- A night market or architecture at night searches for that, not for dark-sky
  spots.
- Recommendations rank up to 60 nearby places instead of the 10 nearest.
- `/api/locations` refuses a radius above 100 miles, a limit above 60 and
  values such as `nan`.
- One dropped connection to the map service no longer fails a search or a
  destination lookup; the request is sent twice more before giving up.
- A search that runs long shows the places the map service has already
  returned, within 20 seconds, instead of failing.
- `score_window` (`/api/score-window` and MCP) takes a window's date from the
  place's longitude, so a Honolulu afternoon sent in UTC is no longer scored as
  after dark.

## 2026-11-30 (later)

### Added

- Real place photos. For shortlisted places whose map record links a
  Wikimedia Commons photo (directly or through Wikidata), cards and the
  place page show it with the author and licence. Opening hours come from
  the same record when the map lists them.

### Fixed

- A name mapped more than once within a mile (for example as a point and an
  area) no longer appears twice in a shortlist.

## 2026-11-30

### Changed

- New search-first layout. The first screen is one form: where you are
  shooting, what you are shooting, and "Find photography spots". City cards,
  the activity grid and coordinate fields are gone from the default view;
  radius, priority and exact coordinates are under Advanced options.
- Destination search now combines the built-in places with live
  OpenStreetMap results, labels each result (city, country, region, place),
  drops duplicates such as repeated transit stops, and warns when a whole
  country or region is picked.
- Shortlist cards lead with a photo slot, the Scout match score (labelled as
  a fit score, not a rating), the light window and a short reason. Report
  copy and download moved into a More menu.
- Place detail shows the photo, mapped opening hours (marked unverified) and
  what to verify, with Get directions as the main action.
- Settings are grouped into Appearance, Units and time, Search preferences,
  Saved data and privacy, and About and feedback.
- Black-and-white visual design. Light is the default; Dark and System are
  available in Settings.

### Fixed

- Light windows are shown in the destination's local time, with your
  device's time alongside when they differ. Previously they used the
  browser's time zone.
- Scout no longer recommends a light window that has already ended. This
  happened for places east of UTC between local sunrise and midnight UTC
  (for example Jakarta in the morning).
- Metric settings now show and accept the search radius in kilometres.
- The offline cache no longer stores live API responses.

### Added

- `timezone` on recommendation responses and `opening_hours` on each
  recommendation (both optional; existing clients are unaffected).
- Report a problem and Suggest an improvement links (GitHub issues).
- Contributor guide, security policy, issue and pull request templates.

# Scout

[![CI](https://github.com/MohammedAlkindi/scout/actions/workflows/ci.yml/badge.svg)](https://github.com/MohammedAlkindi/scout/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-111111.svg)](LICENSE)

Scout helps photographers find places to shoot and plan the best time to go,
using sunlight, weather and local map data. Pick a destination and what you
want to shoot; Scout ranks nearby places for that activity, shows when the
light is best in the destination's local time, and explains each score.

**[Try Scout](https://scoutphotography.vercel.app)** (free, no account)

![Scout's search screen: Find your next shot, with destination and activity fields](docs/assets/search-light.png)

![A Scout shortlist for architecture in Tokyo, with Scout match scores, light windows in Tokyo time and a map](docs/assets/shortlist-light.png)

## What it does

- **Search any destination.** City, country or landmark search backed by
  OpenStreetMap, plus your device location or exact coordinates.
- **Choose an activity.** Sunsets, portraits, skylines, street, architecture,
  wildlife, trails and night sky, each with its own scoring emphasis.
- **Compare a ranked shortlist.** Each place shows a Scout match score (a
  0 to 100 fit score, not a rating), the next golden or blue hour in the
  destination's time zone, current conditions, and what to verify.
- **Plan one place.** Directions, a calendar file for the light window, a
  downloadable field brief, a checklist and private notes.
- **Share or keep it.** Scouts are saved in your browser. Share links carry
  the results but never your notes.

It also runs as a [Model Context Protocol server](docs/MCP_SETUP.md), so AI
assistants can call the same tools.

## How recommendations work

1. Places come from OpenStreetMap through [Photon](https://photon.komoot.io)
   (default) or Overpass (optional), filtered by the activity and radius.
2. Golden and blue hour windows are computed locally from solar position.
   No network call is involved.
3. The [Open-Meteo](https://open-meteo.com) forecast for each window scores
   cloud cover, visibility, wind and rain risk.
4. For the few places that make the shortlist, Scout looks up each place's
   own map record ([Nominatim](https://nominatim.org)) for a linked photo and
   opening hours, then the photo's author and licence on
   [Wikimedia Commons](https://commons.wikimedia.org). This runs after
   ranking and never changes the order.
5. Each place and window is scored on light, weather, crowd and access, and
   the best window per place is ranked. The weights and formulas are in
   [docs/SCORING.md](docs/SCORING.md).

Every recommendation lists its reasons and caveats, and the score breakdown
is one click away.

### Limitations

- **Photos and opening hours are often missing.** Scout only shows a photo
  that the place's own OpenStreetMap record links to (directly, or through
  its Wikidata entry), with the author and licence from Wikimedia Commons,
  and only hours the map lists. Landmarks usually have them; small parks,
  viewpoints and streets usually do not. On 30 Nov 2026, 5 of 36 live
  recommendations across six cities had a photo and 1 had hours. Missing
  data is labelled, never filled in.
- **Crowd and access are estimates** from public map tags, not live counts.
- **Coverage follows OpenStreetMap.** Sparsely mapped areas return fewer or
  less relevant places.
- **Provider outages** return a structured error with a retry. Landscape
  and sunset requests near Muscat fall back to a clearly labelled bundled
  demo.
- **Weather text uses imperial units** (mph, miles of visibility) even when
  the app is set to metric; distances and radius follow the setting.

## Run it locally

Requirements: Python 3.12+ and Node.js 20+.

```bash
git clone https://github.com/MohammedAlkindi/scout.git
cd scout
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
npm ci
npm run build
uvicorn server.api:app --reload --port 8420
```

Open <http://127.0.0.1:8420>. No API keys are needed. Optional settings are
listed in [.env.example](.env.example) and [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md).

## Tests

```bash
python -m pytest -q     # scoring, providers, API and golden ranking fixtures
npm run typecheck
npm run build           # also verifies the committed browser modules
npm run test:e2e        # Playwright, with recommendation responses mocked
```

CI runs all four on every push. The browser tests use fixtures, so they do
not prove the live providers are up; see the smoke checks in
[docs/DEPLOYMENT.md](docs/DEPLOYMENT.md).

## Architecture

A TypeScript front end with no framework (`src/`, compiled to
`public/assets/`) talks to a FastAPI back end (`server/`). The HTTP API and
the MCP server share one orchestration layer, which calls the solar math,
weather, places and scoring services. Details are in
[docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

## Documentation

- [Architecture](docs/ARCHITECTURE.md)
- [HTTP API](docs/API.md)
- [Scoring](docs/SCORING.md)
- [MCP setup](docs/MCP_SETUP.md)
- [Deployment](docs/DEPLOYMENT.md)
- [Development](docs/DEVELOPMENT.md)
- [Roadmap](docs/ROADMAP.md)
- [Changelog](CHANGELOG.md)

## Contributing

Bug reports and focused pull requests are welcome. See
[CONTRIBUTING.md](CONTRIBUTING.md). Report security problems privately as
described in [SECURITY.md](SECURITY.md).

## License

MIT. See [LICENSE](LICENSE).

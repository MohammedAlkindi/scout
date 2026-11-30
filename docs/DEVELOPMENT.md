# Development Guide

This guide covers the local workflow for Scout.

## Setup

```bash
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt

npm install
npm run build
```

Run the app:

```bash
uvicorn server.api:app --reload --port 8420
```

Open:

```text
http://127.0.0.1:8420/
```

## Frontend Workflow

Compile TypeScript:

```bash
npm run build
```

Watch TypeScript:

```bash
npm run watch
```

Typecheck without emitting files:

```bash
npm run typecheck
```

Rules:

- Keep frontend source in `src/`.
- Do not edit `public/assets/` manually; rebuild it and commit the output.
- Do not use `any` in TypeScript.
- Keep response types in `src/types.ts` aligned with `server/schemas.py`.
- Use CSS variables from `:root` for design tokens.

## Backend Workflow

Run the FastAPI app:

```bash
uvicorn server.api:app --reload --port 8420
```

Run the MCP server:

```bash
python -m server.mcp_server
```

Rules:

- Keep HTTP concerns in `server/api.py`.
- Keep MCP registration in `server/mcp_server.py`.
- Put shared flow in `server/orchestration.py`.
- Put external API calls in `server/services/*`.
- Keep scoring pure and deterministic.
- Raise Scout-specific errors instead of exposing raw provider errors.

## Tests

Python tests:

```bash
python -m pytest -q
```

Browser regression tests:

```bash
npm run test:e2e
```

Full local verification (the same four steps CI runs):

```bash
python -m pytest -q
npm ci
npm run typecheck
npm run build
npm run test:e2e
```

On Windows the Playwright config finds `.venv\Scripts\python.exe`
automatically; use PowerShell or Git Bash for the commands above.

## Playwright

The Playwright config starts the FastAPI app on `127.0.0.1:8420`. Locally it
reuses an existing server if one is already running. Service workers are
blocked in tests so `page.route()` sees every request.

Recommendation and destination responses are mocked, so these tests cover the
interface, not provider uptime. They check, among other things:

- the first screen has one search form and no preset cards or coordinates
- destination search merges curated and live results without duplicates
- keyboard selection, validation messages and the recovery panel
- photo-first cards, the Scout match label, the More menu and share links
- light windows in destination time across date and DST changes
- metric radius round trip, theme default and settings persistence
- field plan persistence, exports and opening hours
- the 390px mobile layout and dialog focus handling

## Useful Manual QA

Before sharing a build publicly, check:

- first visit on desktop and phone, light and dark
- browser geolocation denial path
- a destination outside the curated list (for example Jakarta) and a city
  with same-named places (for example San Diego)
- shortlist cards, map pins, Directions and the More menu
- place detail, calendar and field brief downloads
- live-search failure recovery panel
- settings, including Delete saved scouts
- keyboard-only use of the search form

## Git Hygiene

Good commits are one logical change with a Conventional Commit subject:

```text
feat(ui): add photo-first recommendation cards
fix(light): never recommend a light window that has already ended
docs: document the destinations endpoint
```

Avoid committing:

- `.env`
- `.env.local`
- `.venv/`
- `node_modules/`
- `playwright-report/`
- `test-results/`

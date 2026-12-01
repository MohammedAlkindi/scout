# Roadmap

Scout is a free, open-source personal project. The goal for now is a
photography planning flow that a first-time visitor can complete without
help, then to learn from a small group of real photographers. Features are
added when real use shows a need, not in advance.

## Shipped (30 Nov 2026)

- Search-first flow: destination and activity search, Advanced options for
  radius, priority and coordinates.
- Destination-local light windows and a fix for windows that had already
  ended.
- Photo-led shortlist and place detail with honest missing-data states.
- Grouped settings with local data deletion; light default, dark optional.
- Contributor, security and agent documentation.

## Next

- **More place photos.** Linked Wikimedia photos raised coverage from 0 to
  5 of 36 sampled recommendations; landmarks have them, small parks and
  viewpoints rarely do. Next options, in order: better place candidates
  (Photon's reverse search often returns minor or odd features), then a
  paid photo provider only after measuring cost per scout and checking its
  terms. For Google Places that means a billing account, photo references
  that cannot be cached in saved or shared scouts, and Google attribution.
- **First testers.** Five to ten local photographers planning a real shoot,
  observed without coaching. Record completion, time to first results and
  points of confusion.
- **Feedback without GitHub.** Today feedback opens a GitHub issue. A route
  for people without GitHub accounts needs a privacy-minimal place to store
  it.
- **Metric weather text.** Conditions text still uses mph and miles.
- Production smoke checks after each deploy (see DEPLOYMENT.md).

## Later, only with evidence

- Accounts and cross-device sync, if testers need them.
- A separate Explore mode for non-photography places (food, cafés,
  landmarks, places of worship, shopping), kept apart from photography
  scoring, if testers ask for it. Google Maps Platform is the likely data
  source for it (see below).
- Paid place, photo or map providers, after measuring coverage and cost per
  successful scout.
- A custom domain, once a returning group of users exists.

### Google Maps Platform (evaluated 30 Nov 2026)

Considered for Explore mode and for photos of places that have no linked
Wikimedia photo. Not adopted yet.

- **Why:** far more photos, opening hours and businesses than
  OpenStreetMap, especially restaurants and cafés.
- **Cost (Places API New, from Google's pricing page):** Place Details
  Photos 1,000 free a month, then $7 per 1,000; Place Details Pro 5,000
  free, then $17 per 1,000; Place Details Enterprise 1,000 free, then $20
  per 1,000; Text Search Pro 5,000 free, then $32 per 1,000; Autocomplete
  10,000 free, then $2.83 per 1,000. Three photos per scout means roughly
  300 scouts a month inside the free photo allowance.
- **Rules that shape the design:** photo names cannot be cached, so saved
  and shared scouts would re-fetch photos each time they open; photos need
  the author's attribution, a link to the source on Google Maps, and the
  Google Maps logo; place IDs may be stored indefinitely.
- **Not yet confirmed:** whether the terms allow Google content beside an
  OpenStreetMap map (the terms pages did not load), and the billing-account
  requirement (widely reported, not seen on the pages read).
- **If adopted:** a server-side key with a daily quota cap, used only for
  the shortlisted places still missing a photo, or for Explore mode, after
  the terms are read and the maintainer approves the billing account.

## Principles

- Recommendations explain themselves; uncertainty stays visible.
- A score is a fit score, never a rating or probability.
- The default version runs without API keys.
- One obvious next action on every screen.

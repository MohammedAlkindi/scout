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
- A separate Explore mode for non-photography places (food, landmarks),
  kept apart from photography scoring, if testers ask for it.
- Paid place, photo or map providers, after measuring coverage and cost per
  successful scout.
- A custom domain, once a returning group of users exists.

## Principles

- Recommendations explain themselves; uncertainty stays visible.
- A score is a fit score, never a rating or probability.
- The default version runs without API keys.
- One obvious next action on every screen.

# Contributing to Scout

Thanks for taking a look. Scout is a small open-source project maintained by
one person, so replies may take a few days.

## Report a bug or suggest a change

Open an issue with the [bug report](https://github.com/MohammedAlkindi/scout/issues/new?template=bug_report.yml)
or [suggestion](https://github.com/MohammedAlkindi/scout/issues/new?template=feature_request.yml)
form. Steps to reproduce, the destination and activity you used, and what you
expected help most. Leave out your home address, exact private coordinates,
and anything personal.

Security problems go through [SECURITY.md](SECURITY.md), not public issues.

## Make a change

1. Set up the project as described in [docs/DEVELOPMENT.md](docs/DEVELOPMENT.md).
2. Keep the change focused on one problem. Open an issue first for anything
   large, such as a new data provider or a change to scoring.
3. Add or update tests with the change. Scoring changes need updated golden
   fixtures in `tests/golden/` and a note in [docs/SCORING.md](docs/SCORING.md).
4. Edit TypeScript in `src/`, then run `npm run build` and commit the
   regenerated `public/assets/`. Never edit `public/assets/` by hand.
5. Run the checks CI runs:

   ```bash
   python -m pytest -q
   npm run typecheck
   npm run build
   npm run test:e2e
   ```

6. Update the docs the change affects (README, `docs/`, CHANGELOG), or say in
   the pull request why none apply.
7. Open a pull request and fill in the template, with screenshots for any
   interface change.

## Ground rules

- Do not present scores as ratings or probabilities, and do not invent
  photos, opening hours or place details. Show unknowns as unknown.
- Keep the default setup keyless. New paid services, accounts or
  infrastructure need an issue and agreement first.
- No new frontend framework or ranking dependency without a concrete reason
  discussed in an issue.

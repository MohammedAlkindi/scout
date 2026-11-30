# Agent instructions for Scout

Shared, version-controlled instructions for coding agents (Claude Code,
Codex, Antigravity and others) working in this repository. Personal agent
settings (`CLAUDE.md`, `.claude/`) stay untracked.

## Read first

- `README.md`, `docs/ARCHITECTURE.md`, `docs/SCORING.md`, `docs/ROADMAP.md`
- The code and tests you are about to change, including
  `tests/e2e/scout.spec.ts` for interface work.

## Ground rules

- Correctness before polish. Never present the Scout match as a rating or a
  probability, and never invent photos, opening hours, place details or test
  results. Unknown data is shown as unknown.
- Do not rewrite the deterministic ranking engine, add an LLM to ranking,
  introduce a frontend framework, or change public API fields incompatibly
  without an issue that agrees to it. Additive optional fields are fine.
- No paid services, accounts, advertising, custom domain or new
  infrastructure without the maintainer's explicit approval.
- Keep the default setup keyless.
- Light windows are UTC instants. Show them in the destination's zone
  (`timezone` in the response) with the device time alongside.

## Workflow (definition of done)

1. State the user problem, scope and acceptance criteria.
2. Make the smallest coherent change. Delete code only after checking its
   references, entrypoints and tests.
3. Edit TypeScript in `src/`, run `npm run build`, and commit the
   regenerated `public/assets/` (Vercel serves the committed modules; CI
   rejects stale output). Keep `public/sw.js` precache in step with the
   modules; a test enforces it.
4. Run and report the real results of:

   ```bash
   python -m pytest -q
   npm ci            # when dependencies changed
   npm run typecheck
   npm run build
   npm run test:e2e
   ```

5. Review documentation impact (README, `docs/*`, CHANGELOG, screenshots in
   `docs/assets/`). Update what changed in the same commit series, or state
   "documentation impact: none" with the reason.
6. Check the diff for secrets, stray generated files and unsupported claims.
   Browser tests mock the providers; only a live smoke test
   (`docs/DEPLOYMENT.md`) shows a deployment works.
7. Hand off with: changed behaviour, files, actual test results, deployment
   status, known limitations and open decisions.

## Commits

Conventional Commit subjects (`fix(scope): ...`, `feat(ui): ...`,
`docs: ...`), one logical change each, with the tests that prove it.

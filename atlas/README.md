# mcp-arcade: how it works

Mapped at 2027-01-02 from commit 5e69c5f by Atlas 1.28.0.

## What this is

7 parts, mostly Python (43 files), Astro (3), CSS (2), TypeScript (2) and JavaScript (1). Work enters through 5 doors; the busiest is CI, which reaches 4 parts. It publishes to PyPI. It deploys a site to GitHub Pages. People run mcp-arcade.

## What changed since 2027-01-02 (97bafb9)

- CI's pull request trigger no longer names `.github/workflows/**`, `atlas/**`, `codecov.yml`, `fuzz/**`, `pyproject.toml`, `site/astro.config.mjs`, `site/package-lock.json`, `site/package.json`, `src/**`, `tests/**` and `uv.lock`.
- CI now also runs site/astro.config.mjs, site/src/ and src/mcp_arcade/__init__.py.
- pyproject.toml is now also read by .github/workflows/ci.yml.
- 3 files added and 13 changed content, across 4 parts.

## What comes in

1. **CI.** On a pull request to main; on a push to main touching 11 paths; or by hand. Runs src/mcp_arcade/__init__.py, tests/, site/astro.config.mjs and 2 more; checks fuzz/ and src/.
2. **Release.** When a tag matching `v*` is pushed; or by hand. Runs tests/; checks fuzz/ and src/.
3. **Deploy site to GitHub Pages.** On a push to main touching 2 paths; or by hand. Runs site/astro.config.mjs and site/src/.
4. **OpenSSF Scorecard.** On a `branch_protection_rule` event; on a schedule (`37 14 * * 0`), Sunday at 14:37 UTC; or by hand. Runs no file this map can see.
5. **mcp-arcade** (a command people run). Runs src/mcp_arcade/cli.py.

## What happens through CI

1. The workflow runs site/astro.config.mjs and site/src/ in the site, src/mcp_arcade/__init__.py in src, and tests/ in tests; it checks fuzz/ in fuzz and src/ in src.
2. It uploads coverage to Codecov.

## Who reads the results

CI writes nothing this map can see.

## The other doors

**Release** runs tests/, checks fuzz/ and src/, publishes to PyPI, creates a GitHub release, and uploads release-assets/* to the release.

**Deploy site to GitHub Pages** runs site/astro.config.mjs and site/src/, and deploys the site.

**OpenSSF Scorecard** runs no file this map can see and uploads a SARIF report to code scanning.

**mcp-arcade** (a command people run) runs src/mcp_arcade/cli.py.

## What breaks what

- **src** is imported by 1 part (fuzz), and by 1 more only from tests; it sits on the path of 3 doors.
- **fuzz** is imported only from tests, by 1 part (tests), and sits on the path of 2 doors.
- **the site** is imported by no other part and sits on the path of 2 doors.
- **tests** is imported by no other part and sits on the path of 2 doors.

## What tends to change together

- **src/mcp_arcade/atoms/poison.py** and **src/mcp_arcade/bout.py** changed together in 5 of 10 commits, inside the src part.

2 files changed together with their own tests, as expected.

Confidence is low: fewer than 25 source files reach 10 revisions in the window.

Window: 180 days; a pair counts from 3 shared commits, since 1 source file reaches 10 revisions; the floor rises to 10 when 25 do.

## What no test touches

Every code part is imported by at least one test.

## Written but never read

No place this map can see is written, so none goes unread.

## Helpers that look duplicated

No two parts export a helper that looks alike.

## Generated, never hand-edited

Nothing in this repository writes to a tracked place this map can see.

## Hand-authored

People write .github/, the repository root and site/. The data in docs/ is written by no code this map names; 2 writes with paths built at run time may land here.

## Where to start

src/mcp_arcade/cli.py → src/mcp_arcade/atoms/poison.py → src/mcp_arcade/agent.py → src/mcp_arcade/client.py → src/mcp_arcade/models.py

Read those in order to follow one run of mcp-arcade end to end. This path follows mcp-arcade (a command people run) from its entry, since CI runs only tests, scripts that import no code here and checks.

## What this map cannot see

- 2 writes use paths built at run time and are not named here.
- 5 writes and 7 reads go to a path their caller passes, not to this repository.
- Statistics confidence is low: fewer than 25 source files reach 10 revisions in the window.

Regenerate with `npx --yes @dogfood-lab/atlas map`.

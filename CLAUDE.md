# agentscan: notes for Claude Code

Job application project (GTM Engineer Intern, General Machines). Full spec: section 4 of the build prompt the user pastes in.
agentscan checks what a plain AI agent (no browser, no JS) can read on an online store. 8 checks, see src/agentscan/checks.py.

## Status (3 Dec 2026)
Phase 1 code written, NOT yet tested:
- config, fetcher (polite, robots, 1 req/2 s per host), robots, detect, htmlx, discover, checks (all 8), scan, runs, report, snapshot_io, cli
- tests/conftest.py has synthetic page builders and FakeFetcher. No test files yet.

## Next
1. Write tests/test_checks.py: one test per check (pass and fail case) using conftest builders. Plus robots tests and a FakeFetcher test that /cart and /checkout are never requested.
2. `pip install -e .[dev]` then `pytest`, fix bugs.
3. On the user's laptop only (cloud cannot judge real stores fairly): `agentscan check <url>` on 2 pilot stores, then `agentscan save-fixtures <url> store_a` for 3 stores, add tests that load tests/fixtures/real/* and compare to manifest expected.
4. README.md (Windows run steps), BUILD_LOG.md lines.
5. User runs `agentscan scan data/pilot.csv` 3 times, 1+ hour apart, fills out/handcheck.csv, then `agentscan agreement`. Gate 90% overall, 80% per check.
Then stop and show: results table, agreement table, 3 surprises, seconds per store.

## Rules
- Ask before pushing, making the repo public, adding secrets or GitHub Actions.
- No personal data in the repo. data/pilot.csv, data/private/, data/raw/, out/ are gitignored.
- Plain words, short sentences, no em dashes.

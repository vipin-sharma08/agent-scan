# agentscan: notes for Claude Code

Job application project (GTM Engineer Intern, General Machines). Full spec: section 4 of the build prompt the user pastes in.
agentscan checks what a plain AI agent (no browser, no JS) can read on an online store. 8 checks, see src/agentscan/checks.py.

## Status (3 Dec 2026)
- Phase 1 code is tested: tests/test_checks.py, test_pipeline.py, test_fixes.py, test_real_fixtures.py (skips until fixtures are copied in).
- Fixed from real-store runs (see BUILD_LOG.md): Shopify 429 (1 req per 6 s, wait Retry-After, retry once; lasting 429 = blocked on home, unknown elsewhere), policy check reads <main>, variant stock attributes (data-available etc.), agreement accepts signal / no_signal.
- README.md has Windows and Mac steps, every command, the hand check and privacy.
- Install: update pip and setuptools in the venv first, or jstyleson fails to build.

## Decided (3 Dec 2026, see BUILD_LOG.md)
- Check 6 reads up to 2 FAQ, Terms or Legal pages when no shipping or returns link exists, with stricter matching.
- Product checks need at least 2 judged pages, else unknown.
- Check 7 keeps failing price-only cards; the reason says sizes sit behind a button.

## Next (on the user's laptop only; the cloud must not request real stores)
1. `agentscan save-fixtures <url> store_a` (and store_b, store_c). Hand-check each manifest "expected", then `pytest`.
2. `agentscan scan data/pilot.csv` 3 times, at least 1 hour apart.
3. Fill out/handcheck.csv, then `agentscan agreement data/pilot.csv`. Gate 90% overall, 80% per check.
Then show: results table, agreement table, 3 surprises, seconds per store.

## Rules
- Ask before pushing, making the repo public, adding secrets or GitHub Actions.
- No personal data in the repo. data/pilot.csv, data/private/, data/raw/, out/ are gitignored.
- Plain words, short sentences, no em dashes.

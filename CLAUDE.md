# agentscan: notes for Claude Code

Job application project (GTM Engineer Intern, General Machines). Full spec: section 4 of the build prompt the user pastes in.
agentscan checks what a plain AI agent (no browser, no JS) can read on an online store. 9 checks, see src/agentscan/checks.py.

## Status (3 Dec 2026)
- On main (PR 1 merged). `preflight` checks the store list; `scan` refuses a bad one.
- Phase 1 code is tested: tests/test_checks.py, test_pipeline.py, test_fixes.py, test_real_fixtures.py (skips until fixtures are copied in).
- Fixed from real-store runs (see BUILD_LOG.md): Shopify 429 (1 req per 6 s, wait Retry-After, retry once; lasting 429 = blocked on home, unknown elsewhere), policy check reads <main>, variant stock attributes (data-available etc.), agreement accepts signal / no_signal.
- README.md has Windows and Mac steps, every command, the hand check and privacy.
- Install: update pip and setuptools in the venv first, or jstyleson fails to build. `.[ai]` adds the Anthropic SDK.
- Claude and Jev (src/agentscan/llm.py, jev.py): `leads` (Jev picks, Haiku extracts) and `drafts --polish` (Sonnet rewrites, rules + Jev guard). Keys only on the laptop: Claude via `ant auth login` or ANTHROPIC_API_KEY, Jev via TYPESAFE_API_KEY. Checks never use a model.

## Decided (3 Dec 2026, see BUILD_LOG.md)
- Check 6 reads up to 2 FAQ, Terms or Legal pages when no shipping or returns link exists, with stricter matching.
- Product checks need at least 2 judged pages, else unknown.
- Check 7 keeps failing price-only cards; the reason says sizes sit behind a button.

## Why this project (review, 3 Dec 2026)
- The role is GTM: cold email to online stores is the core. The application is a cold email with links to a tool built with AI, a 2-minute recording, and the AI session.
- General Machines' next product, StoreScore, shows store owners what an AI agent sees. agentscan is a small version of it for funded Indian D2C stores, plus the outbound that it feeds (`agentscan drafts`).
- Their research (CartTrace-100k) says agents fail most at reading product facts, and stores should put size, stock and delivery on the search result. That is check 7.
- Their stance is "measured, not marketed": no store is named or ranked in public. Keep the public report anonymous and claim only what held in 2 of 3 runs.

## Next (on the user's laptop only; the cloud must not request real stores)
1. `agentscan leads data/private/articles` to build the list from saved funding articles.
2. `agentscan preflight data/pilot.csv` until it shows no problem.
3. `agentscan save-fixtures <url> store_a` (and store_b, store_c). Hand-check each manifest "expected", then `pytest`.
4. `agentscan scan data/pilot.csv` 3 times, at least 1 hour apart.
5. Fill out/handcheck.csv, then `agentscan agreement data/pilot.csv`. Gate 90% overall, 80% per check.
6. `agentscan drafts data/pilot.csv --polish`, then read and edit every draft by hand.
Then show: results table, agreement table, 3 surprises, seconds per store.

## Rules
- Ask before pushing, making the repo public, adding secrets or GitHub Actions.
- No personal data in the repo. data/pilot.csv, data/private/, data/raw/, out/ are gitignored.
- Plain words, short sentences, no em dashes.

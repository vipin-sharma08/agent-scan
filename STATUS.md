# STATUS

Last updated: 2026-12-04 00:25 IST

## Current stage
Stage 5 scan schedule, running. Stages 0 to 3 are done. Stage 2 bug fixes landed tonight.

## Done
- Stage 0 setup: Python 3.11.15, .venv, `pip install -e ".[dev]"`, data/pilot.csv with the 10 given rows.
- Stage 1 tests: 186 passed, 1 skipped (real fixtures skip until saved).
- Stage 2 fixes from reading raw HTML of run 1:
  - check 6 no longer reads a company annual return PDF as the returns policy (3 Dec).
  - Wix product URLs (`/product-page/<slug>`) are now recognised. Old-list store W4 had 12 products in its
    sitemap and the scan judged none of them.
  - the listing page for check 7 now follows the store's own "Shop" links instead of only guessing
    paths. Guessing gave Old-list store W4 four 404s.
  - `agentscan scan --pages N` added (default 3).
- Stage 3 pilot run 1: 20261203T183001Z, started 00:00 IST 4 Dec, 5m42s, 91 requests, 10 stores.

## Next
1. Pilot run 2 at 01:00 IST (one hour after run 1 started).
2. Stage 4 leads list, during the wait.
3. Stage 6 rank code, during the wait.
4. Then: leads run 1, pilot run 3, leads runs 2 and 3, deep runs 1 to 3.

## Scan runs
| run | list | started IST | wall | requests |
|---|---|---|---|---|
| 20261203T183001Z | pilot | 2026-12-04 00:00 | 5m42s | 91 |

## Open questions for Vipin
1. Check 9 (UCP) reads `signal` on 9 of 10 pilot stores. This is not a bug: Shopify serves a UCP
   profile for every store, and Wix did too. So the check measures the platform, not the owner's
   work. The only `no_signal` was the one custom-built store. I will report it that way. Say if you
   would rather drop check 9 from the public report.
2. Pilot run 1 ran before tonight's fixes, so its check 6 and check 7 columns use the old
   rules. Runs 2 and 3 use the new ones, so the 2-of-3 majority follows the new rules. Noted in
   BUILD_LOG.md.

## Planned schedule (IST, 4 Dec). Scanning stops at 08:30.
| time | run |
|---|---|
| 01:00 | pilot run 2 |
| 01:20 | leads run 1 |
| 02:05 | pilot run 3 |
| 02:25 | leads run 2 |
| 03:30 | leads run 3 |
| 04:15 | deep run 1 (top 20, --pages 10) |
| 05:20 | deep run 2 |
| 06:25 | deep run 3 |
Runs of the same list stay at least 61 minutes apart. Lists never overlap in time when they
share a store, so the deep list never runs while the leads list is running.

## Stopped at Stage 8C (4 Dec 2026)
Usage limit reached mid-run. Nothing was left half-written: the last commit is clean.

Where Stage 8C stands:
- Chrome is connected (one browser, one tab). Brand 05 /collections/all was opened twice.
- Both times the tab ended on /collections/all?filter.v.availability=1. The site keeps an
  "In stock" filter from the earlier visit, so the rendered page is not the page a plain
  agent would get. Any count read from it would be biased.
- Next person (or next run) should clear that filter first, then read the rendered product
  cards and compare with the raw-HTML line already in pilot run 1:
  "0 of 8 product cards show price and stock or sizes in the raw HTML (8 show a price,
  0 show stock or sizes)".
- out/rendered_vs_raw.csv has not been written. No rows, not even partial ones.

Still to do after that: Stage 7 (deep pass on the top 20), Stage 8B and 8D, Stage 9
(hand check and agreement), the openers run, README, and the morning brief.

Open question for the user: the scan schedule in this file assumed work would continue
through the night. It did not. Pilot runs 2 and 3 and leads runs 2 and 3 have not all run,
so no check has three runs yet and the 2-of-3 majority rule cannot be applied to anything.
Do not quote any check result as final until that is fixed.

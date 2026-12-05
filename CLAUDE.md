# agentscan: notes for Claude Code

Built for a GTM Engineer Intern application at General Machines. agentscan checks what a plain AI agent (no browser, no JavaScript) can read on an online store. The 9 checks are in `src/agentscan/checks.py`.

## Why it exists
- General Machines' next product, StoreScore, shows store owners what an AI agent sees. agentscan is a small version of it for funded Indian D2C stores, plus the outreach it feeds (`rank`, `openers`, `drafts`).
- Their CartTrace-100k research says agents fail most at reading product facts, and that stores should put size, stock and delivery on the search result. That is check 7, the headline check.
- Their stance is "measured, not marketed": no store is named or ranked in public.

## Rules for the checks
- A model never decides a check result. Results must repeat and pass a hand check.
- 3 runs at least an hour apart. Claim only what failed in 2 of 3 runs.
- Product checks need at least 2 judged pages, else unknown. Unknown never counts as a fail.
- Check 6 reads up to 2 FAQ, Terms or Legal pages when no shipping or returns link exists.
- Check 7 fails price-only cards. Never loosen a check to get better numbers.

## Rules for working here
- Real stores are scanned only from the user's laptop.
- No store names or personal data in git. Store lists, raw pages and `out/` (except `out/public/`) stay local.
- Do not invent numbers. Outside numbers come only from `src/agentscan/sources.py`.
- Ask before pushing, making the repo public, adding secrets or adding GitHub Actions.
- Plain words, short sentences, no em dashes.
- Log decisions and fixes in `BUILD_LOG.md`.

# Handing agentscan to another machine

> 5 Dec 2026, 01:10 IST: superseded. Work moved to a Mac and restarted from Mindcase lists.
> Read STATUS.md and the 4 Dec evening entries in BUILD_LOG.md first. The run table below is
> from the Windows laptop and does not exist on the Mac.

Written 4 Dec 2026, 11:56 IST. Email deadline: 11:00 IST Saturday 5 Dec 2026.

## What is in this repo

All the code, all the tests, the outreach drafts, BUILD_LOG.md, STATUS.md, and the
anonymised reports in `out/public/`. 249 tests pass, 1 skips. Repo is private.

## What is NOT in this repo, and why it matters

These are gitignored on purpose (no store data in git):

| Path | What it holds | Travels? |
|---|---|---|
| `out/runs/*.json` | **every scan result so far** | no |
| `data/pilot.csv` | the 10 pilot stores | no |
| `data/leads.csv` | the 40 lead stores | no |
| `data/mindcase_ecom.csv` | 70 funded D2C stores from Mindcase | no |
| `data/domaincheck.csv` | the 3-store domain check | no |
| `data/raw/` | cached HTML, large, regenerable | no |

**Read this before you plan anything.** Without `out/runs/` the new machine has zero runs.
A check only counts if it holds in 2 of 3 runs, and runs of one list must be 61 minutes
apart, so rebuilding from nothing costs three runs and over two hours of waiting.

Two ways to avoid that, both the user's call:
1. Copy `out/runs/` (6 files, 1.4 MB) and `data/*.csv` across by hand. Nothing else is needed.
2. Commit them to this private repo. That contradicts the gitignore rule written for this
   project, so do not do it without the user saying so.

`data/raw/` does not need to travel. It is only a cache.

## Scan state as of 11:56 IST, 4 Dec

| Run id | List | Stores | Valid |
|---|---|---|---|
| 20261203T183001Z | pilot | 10 | yes |
| 20261204T050740Z | pilot | 10 | yes |
| 20261203T185910Z | leads | 40 | yes |
| 20261204T050750Z | leads | 40 | yes |
| 20261204T050045Z | domaincheck | 3 | see below |
| 20261204T050113Z | domaincheck | 3 | see below |

Both lists have 2 valid runs. **Run 3 of each is the next thing to do** and is allowed now
(the gap expired at 11:38 IST).

The two domaincheck runs started 28 seconds apart, before the gap bug was fixed, and both are
marked `gap_ok=True`. They are one observation, not two. Do not read that list's table as a
majority of anything. The three stores it covers are settled anyway (see below).

## What is established

- Check 7, facts on the listing page, in run 2 alone: pilot 8 fail / 1 pass / 1 unknown of 10;
  leads 32 fail / 1 pass / 7 unknown of 40. **Not yet quotable.** Run 3 has to vote.
- Runs 1 and 2 never contradict each other on either list. 9 changes on pilot, 22 on leads,
  every one `unknown` -> a verdict, zero pass/fail flips. So run 1 stays in the majority.
- Check 9 (UCP) fires on nearly every Shopify store, so it measures the platform, not the
  owner. Open question whether it should stay scored. It is currently a signal, not scored.
- Domain check result: a Brand 05 domain and an L1 domain redirect to the hosts already scanned,
  so those results stand. a second Brand 02 domain is a separate non-Shopify site, not the shop.

## Next steps, in order

1. `agentscan scan data/pilot.csv` and `agentscan scan data/leads.csv` (run 3 of each).
   They use different hosts, so they can run at the same time.
2. `agentscan report` and check whether check 7 holds at 2 of 3.
3. Stage 9: blind hand check, then `agentscan agreement`. Gate is 90% overall, 80% per check.
   This is human-paced work over 50 stores and is the likeliest thing to run out of clock.
   Ask the user whether to sample rather than check every row.
4. `agentscan rank`, then the deep pass at `--pages 10` on the top 20.
5. `agentscan openers`, then read and edit every draft by hand.
6. README, then the morning brief.

## Rules that do not change

- Honest crawler: declared user agent, robots.txt obeyed, never `/cart` or `/checkout`,
  1 request per 6 s per host. **Never loosen these to get better numbers.**
- No personal data in git. Run `git status` before every commit.
- Do not push, make the repo public, add secrets or add GitHub Actions without asking.
- Do not invent numbers. Every claim comes from scan output or a URL you fetched.
- Plain words, short sentences, no em dashes, no hype.
- agentscan is the quick first scan. StoreScore is the deep check. Never present one as a
  copy of the other.

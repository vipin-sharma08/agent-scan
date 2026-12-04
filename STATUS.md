# STATUS

Last updated: 2026-12-05 01:20 IST. Email deadline: 11:00 IST, 5 Dec 2026.

## Where things stand
- Restarted on a Mac on the evening of 4 Dec. Old runs stayed on the Windows laptop.
- Store lists rebuilt from Mindcase `india-funding/companies`: 289 Indian D2C stores
  (data/mindcase_ecom.csv), pilot = 10 newest rounds, leads = next 40. All gitignored.
- Pilot hand check done by Claude, not a person (out/handcheck_claude.csv). Not blind. See BUILD_LOG.md.
- Agreement on the old code: 88%, gate failed. Four tool errors found and fixed (blog posts as
  product pages, "15-day", card attributes, hidden "Sold out" labels). Old runs archived in
  out/runs_v1_oldrules/.
- Fresh runs on the fixed code since 23:31 (out/chain_v2.sh, log out/chain_v2.log).
  After fresh pilot run 1: agreement 96%, every check at 80% or more. Left: 3 judgment-call rows.
- Tests: 257 passed, 1 skipped.

## Wrap-up (01:20 IST, 5 Dec)
- Deep runs dropped to finish early. Deep run 1 was stopped at about 12 of 20 stores and saved nothing.
- Results from 2 runs per list. With 2 runs a check fails only if it failed in both (stricter than 2 of 3).
- Agreement with Claude's hand check (pilot, 2 runs): 67 of 73 rows, 92%. Gate PASS. Checks 1-7 all at 80% or more.
  Check 9 at 70%: in one run the home page of 3 stores was not read, so UCP was not asked. Signal only.
- Fails, pilot (10 stores): check 6 on 3 of 10, check 7 on 5 of 6 judged.
- Fails, leads (40 stores): check 7 on 27 of 30 judged, check 6 on 10 of 39, checks 2 and 4 on 3 of 36, check 5 on 2 of 23.
- Main finding: 32 of 36 judged stores leave stock or sizes off the listing cards (check 7).
- Openers: 20 written, all pass the rule check. Fixed: "www." domains tripped the link rule; the run count is now stated as it is.
- out/finish_v2.sh starts pilot and leads run 3 at 01:34 and rebuilds every output (drafts included) at about 02:00.
  Drafts need 3 runs, by design.

## Open questions for the user
1. The 3 judgment calls (Brand 03 meta description, Brand 07 script data, Brand 04 cards): keep the tool strict?
2. Check 9 (UCP) is on most Shopify stores, so it measures the platform. Keep it as a signal only?
3. Push and make the repo public: only on the user's say.

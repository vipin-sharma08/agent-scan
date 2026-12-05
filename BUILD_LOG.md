# Build log

No store is named in this repo. Brand 01 to 10 are the pilot stores, in the order of out/public/pilot_report.md. Other stores carry a neutral label.

- 2026-12-03: Pilot list of 10 stores (8 Shopify, 2 not). Could not find a third non-Shopify funded store in time.
- 2026-12-03: selectolax 1.0 dropped the old parser; use lexbor with a fallback import.
- 2026-12-03: Own robots.txt parser, because urllib.robotparser ignores wildcards that Shopify uses.
- 2026-12-03: Checkout widget markers for check 8 are best guesses. Confirm in the hand check.
- 2026-12-03: No API key. Phase 1 uses no model.
- 2026-12-03: Real-store fixtures must be saved from the user's laptop. The build sandbox cannot reach store sites.
- 2026-12-03: Tests written for the Phase 1 code (8 checks, robots.txt, fetcher safety, a full fake Shopify scan, report and agreement). Mutation check: breaking the never-path guard, robots longest match or the sold-out markup makes tests fail.
- 2026-12-03: Robots tests first passed even with "last rule wins", because the longer rule came last. Added tests with the longer rule first.
- 2026-12-03: pip install failed to build jstyleson (an extruct dependency) with an old setuptools. Updating pip and setuptools in the venv fixes it.
- 2026-12-03: Shopify sent HTTP 429 after about 4 requests at 1 per 2 s (JSON body TOO_MANY_REQUESTS, retry-after 60, server cloudflare). It is Shopify's own speed limit, not Cloudflare refusing us. Now 1 request per 6 s, and on 429 we wait Retry-After (default 30 s, cap 90 s) and retry once.
- 2026-12-03: Decided with the user: a 429 that lasts after the wait is blocked on the home page and unknown on every other page. A 429 on page 5 measures how many pages we asked for, not whether an agent can read the store.
- 2026-12-03: store_a: the policy check read the whole page, and a menu price ("From Rs 1,590") passed as a shipping cost. The check now reads <main> or role=main when it holds 150+ characters.
- 2026-12-03: store_c marks sold-out sizes with data-available="false" on radio inputs. Variants now count disabled, aria-disabled and data-available / data-availability / data-in-stock / data-instock. If every option states availability, check 5 passes even with nothing sold out.
- 2026-12-03: Agreement dropped check 8 rows written as signal / no_signal (the words the report prints). It now accepts them as well as otp / no_otp.
- 2026-12-03: (Superseded below.) Open, waiting on the user: store_b links only FAQs and Legal, so check 6 fails it (follow FAQ, Legal, Terms links?); a product check can pass on 1 judged page when 2 are unknown (require 2 judged pages?); listing cards on both Shopify stores show price but no stock or sizes, which fails check 7 (current rule kept).
- 2026-12-03: Decided: with no shipping or returns link (store_b links only FAQs and Legal), read up to 2 FAQ, Terms or Legal pages, in that order. On those pages the number must sit within 150 characters of a shipping or return word, because a FAQ holds many numbers. Unlinked URLs are not guessed. Pages closed by robots.txt do not use up the 2.
- 2026-12-03: Decided: a product check needs at least 2 judged pages, else unknown, whether the one page passed or failed. One page is a guess, and the 429 rule makes this case more common.
- 2026-12-03: Decided: listing cards with a price but no stock or sizes still fail. The reason now counts both, and says when sizes sit behind a "Select Size" or "Add" button. If check 7 scores under 80% agreement, mark it beta instead of loosening it.
- 2026-12-03: Review against General Machines' own work. Their next product, StoreScore, shows store owners what an AI agent sees, so agentscan is a small version of it. Their CartTrace-100k note finds agents fail most at reading product facts, often without opening the product page, and advises putting size, stock and delivery on the search result. That backs check 7 as the headline check.
- 2026-12-03: Added check 9, a signal: does the store publish a UCP profile at /.well-known/ucp? One more GET per store, robots.txt still applies. CartTrace runs agents over UCP, ACP and WebMCP, so this is what their research measures.
- 2026-12-03: Added `agentscan drafts`: rule-based cold email drafts from results that held in 2 of 3 runs, with evidence. No model, because a fixed sentence per check is enough and cannot invent a claim. Nothing is sent.
- 2026-12-03: Fixed: a store's request count included URLs that robots.txt kept us from. It now counts only real requests.
- 2026-12-03: Added Claude and Jev, each where it fits. Rule: a model never decides a check result, because results must repeat and pass a hand check. Claude writes; Jev decides yes or no with a probability.
- 2026-12-03: `agentscan leads`: Jev (noul) picks articles about an Indian D2C brand raising a round; only those go to Claude Haiku 5.5, which returns typed fields with structured outputs. Jev first means Claude never reads the rejects.
- 2026-12-03: `agentscan drafts --polish`: Claude Sonnet 5.5 rewrites a draft (low effort, server-side refusal fallback on). Rules reject any new number, link or name; then Jev checks the meaning (adds a claim, p must be 0.2 or less). Any failure keeps the rule draft. Tested with fake clients; no key is used in the cloud. Mutants caught: Jev guard off, number rule off, lead filter off.
- 2026-12-03: Set up and verified on the user's Windows laptop: Python 3.11.15, fresh .venv, pip and setuptools updated first, `pip install -e ".[dev]"` clean. The README Windows steps were followed as written and needed no change.
- 2026-12-03: Test suite ran green as cloned: 174 passed, 1 skipped (test_real_fixtures skips until fixtures are copied in). No code bug to fix for the tests to pass.
- 2026-12-03: test_checks.py gained check 9 (UCP), which had tests only in test_review.py. Five cases: a published profile is a signal, a 404 is no_signal, JSON without a "ucp" key is no_signal (a site that answers every path must not read as a UCP store), a robots-closed path is unknown, and never requested is unknown.
- 2026-12-03: Added an end-to-end test that a whole scan never asks for /cart, /checkout or /account. First version used FakeFetcher and proved nothing, because FakeFetcher does not call is_never_path and nothing else in the scan proposes a cart URL. Rewritten to drive the real Fetcher over a MockTransport, with robots.txt allowing everything and the shipping and returns links pointing under /cart on purpose, so the never-path guard is the only thing that can stop them.
- 2026-12-03: Mutation check on the new tests. is_never_path returning False fails 9 tests including the new end-to-end one; check 9 never saying no_signal fails 5; check 9 ignoring skipped and blocked fails 2. Suite after: 180 passed, 1 skipped.
- 2026-12-03: First real run on a live funded Shopify store (store_d, 173 s, 8 requests). Checks 1 to 5 pass, 8 and 9 are signals. It publishes a UCP profile (version 2026-08-25, transports embedded and mcp, checkout offered), which is the first real store seen to do so. Score 5/6, coverage 6/7.
- 2026-12-03: Open, waiting on the user. Check 6 on store_d read two annual-return PDFs (annual-return-fy-2024-25.pdf) as the returns policy and failed the store on "returns policy is a PDF". The store has a real returns page; the word "return" in a company annual return filing matched first. Fix is probably to drop /cdn/shop/ asset URLs and PDFs from policy candidates, or to rank a /pages/ or /policies/ link above an asset. Not changed yet, because every check 6 rule so far was decided with the user and this one shifts results.
- 2026-12-03: Check 7 on store_d was unknown: HTTP 429 on /search?q=...&type=product even after the Retry-After wait. The 429 rule behaved as decided, but the headline check is the one most often lost to it. Worth watching across the 3 pilot runs.
- 2026-12-04: Fixed the check 6 bug found on store_d. policy_candidates now skips links under /cdn/ (Shopify theme assets are never a readable policy page) and any link whose path or text looks like an annual return filing. The store's real return and exchange page is picked instead. Six tests in test_decisions.py; reverting the fix fails 4 of them.
- 2026-12-04: Tried a rank penalty so a readable page beats a PDF of the same policy. Dropped it: the existing /policies/ and in-path scoring already wins that case, so the penalty changed no result and no test could catch its removal. A PDF is still offered when it is the only returns link, so "policy is a PDF" stays a real finding.
- 2026-12-04: Suite after the fix: 186 passed, 1 skipped.
- 2026-12-04: First pilot run (10 stores) started before the check 6 fix landed, so its check 6 column uses the old rule. Runs 2 and 3 will use the fix. Worth a note when reading agreement for check 6.
- 2026-12-04: Read the raw HTML of the one non-Shopify pilot store (Wix). Its sitemap listed 12 product pages at /product-page/<slug>, which looks_like_product_url did not match, so checks 1 to 5 were all unknown on a store that a human can shop fine. Added product-page to the pattern. New tests in test_discovery.py; reverting the pattern fails them.
- 2026-12-04: Same store: check 7 was unknown because the listing page was only ever guessed (/search, /collections/all, /shop, /products), and all four 404 on Wix. A real agent would follow the "Shop" link, so listing discovery now reads the store's own links (text or path saying shop, store, collections, catalogue) and the parent folder of the product URLs. Order is now search first, then the store's own links, then the remaining guesses, capped at 4 fetched pages (a page robots.txt blocks does not use up a try).
- 2026-12-04: Added `agentscan scan --pages N` (default 3) for the deep pass. It threads through product sampling, so --pages 10 samples 10 product pages. Test asserts 10 pages are judged and that a deep scan still never asks for /cart, /checkout or /account.
- 2026-12-04: Writing the new listing regex through a shell heredoc turned the  word boundaries into literal backspace characters, so the pattern silently matched nothing and two new tests failed. Fixed in the file. Worth remembering: the tests caught it, a scan would not have.
- 2026-12-04: My own error, corrected: I read run 1's 18:30 UTC start as 23:30 IST on 3 Dec. IST is UTC+5:30, so run 1 started at 00:00 IST on 4 Dec. Pilot run 2 was refused by the one-hour gap rule and did not run. The schedule in STATUS.md is now built on the right times.
- 2026-12-04: Suite after the discovery fixes: 207 passed, 1 skipped.
- 2026-12-04: `agentscan rank` added (src/agentscan/rank.py): one weighted function, weights in one dict at the top. Product facts (price, stock, variants, listing) count 2, the rest 1, because CartTrace-100k's top failure is agents reading product facts. A blocked store counts as failing what it hid. The phone-OTP signal adds 1. A store is ranked only with 5 of 7 checks judged, or if it blocked us. Ties break towards the most recent round. why_on_list is built by rule from the check's own reason text, so no number in it comes from anywhere but a run. 17 tests in test_rank.py; six mutants (flat weights, blocked not counted, rank everything, no OTP bonus, no date tiebreak, inverted page count) each fail at least one.
- 2026-12-04: Found the real reason check 7 was unknown on 5 of 10 pilot stores. Shopify answers HTTP 429 on /search for a declared bot. The listing search treated that one block as the final answer and never tried /collections/all, which answers fine. So the headline check was measuring our own rate limit, not the store. A blocked listing page now falls through to the next candidate, and the block is only reported when every candidate is blocked. Nothing about politeness changed: same user agent, same robots.txt, same 1 request per 6 seconds.
- 2026-12-04: Listing results now prefer a page we could read, then a block, then a 404 on a guessed path. Being refused is a fact about the store; a guessed path that does not exist is not.
- 2026-12-04: The product URLs' parent folder is offered as a listing page only off Shopify and WooCommerce. On Shopify /products is not a page, so it wasted a request.
- 2026-12-04: Stage 4 lead list: 40 Indian D2C stores, from 22 Entrackr weekly funding reports between Dec 2025 and Nov 2026. Target was 60 and the floor was 40. Each row was checked by fetching the home page: it must answer, carry storefront markup, and name the brand in its title or host. That check caught four wrong rows, two of them parked domain-for-sale pages that my first pass accepted because they carry the words "buy now". Two more were the right name and the wrong company (a US cannabis shop, a school); both dropped.
- 2026-12-04: Could not confirm a storefront for 9 candidates. One of them answers, but its raw HTML holds no product or cart markup at all, which is the very thing we measure; I left it out rather than guess, and it is worth a look by hand.
- 2026-12-04: Leads run 1 started before the 429 fallthrough fix, so its check 7 column uses the old rule. Runs 2 and 3 use the new one, so the 2-of-3 majority follows the new rule.

## 4 Dec 2026: lead sourcing moved to the Mindcase connector

The hand-built data/leads.csv is replaced as the source of record by the Mindcase
`india-funding` dataset. Three agents, all free (price_per_record 0):
- `india-funding/rounds` - every round: month, stage, amount USD, investors, lead investors.
- `india-funding/companies` - every funded company: website, sector, sub-sector, status,
  total raised, first and last round. This is the one with the website, so it is the lead list.
- `india-funding/founders` - founders with LinkedIn. Not used yet. It would answer stage 8D
  without touching LinkedIn, but it is personal data, so it stays out of the repo.

Why this is better than the hand list: it is sourced, it carries the amount and the investors,
and it does not need a regex to guess whether a site is a storefront.

Two things it corrects in the hand list:
- One brand I had dropped was real: I had two wrong domains for it and Mindcase has the right
  one. The row was real; my domain was not.
- A second brand I could not confirm has a known domain in Mindcase.

Domain mismatches between Mindcase and what pilot/leads run 1 actually scanned. Any
per-store result on the left was measured against a different host, so it does not transfer:
- Brand 05: Mindcase a Brand 05 domain, we scanned the Brand 05 store
- Brand 02: Mindcase a second Brand 02 domain, we scanned the Brand 02 store
- Lead store L1: Mindcase an L1 domain, we scanned the L1 store
These need a hand check before any of those stores goes in an email.

### The limit that matters for a daily feed
Round dates are month-level (`2026-11`). The dataset carries no day. So "funded today"
cannot be read off the round date. The honest daily run is `addedSince: <last run date>`
on `india-funding/rounds`, which returns only rows added since then. Save the run date
each time and pass it next time. Nothing in the Notion rows invents a day.

## 4 Dec 2026: the domain mismatch, resolved. And a bug in the gap rule.

Scanned the three Mindcase domains. Result:

- a Brand 05 domain redirects to the Brand 05 store. Same host we already scanned.
- an L1 domain redirects to the L1 store. Same host we already scanned.
- a second Brand 02 domain is a different site: platform reads as custom, not Shopify,
  coverage 1 of 7, and check 6 fails. It is not the Shopify storefront at the Brand 02 store.

So two of the three "mismatches" I reported were not mismatches. Mindcase lists a domain
that redirects to the storefront we tested, so those results stand. I was wrong to flag them.
Brand 02 is real: the brand runs two separate properties and only one is the shop.

New information on Lead store L1: check 7 came back FAIL on a clean fetch, where run 1 could
only say unknown because our own limiter hit 429. That is the 429 fix doing its job, and it
confirms the 429 unknowns were our limit, not the store.

### Bug: two runs 28 seconds apart both passed the hour-gap rule
Run ids 20261204T050045Z and 20261204T050113Z. MIN_RUN_GAP_S is 3600, so the second should
have been refused. It was not, because the first run had not yet written its marker when the
second read it: `gap_ok` reads the marker that the run writes on completion, so two runs
started inside the same window both see no recent run.

This was my fault in how I launched it (a stray `&` started a first copy), but the bug is real
and it matters: the 2-of-3 majority rule assumes three independent runs an hour apart. Two runs
28 seconds apart are one observation, not two. The domaincheck table says "Runs used: 2" and
that figure should not be read as a majority of anything.

Fix needed: write the run marker when a run STARTS, not when it finishes, and keep the gap
check against that. Not done yet.

### Gap-rule bug fixed
A run now claims its slot the moment it starts, in `out/runs/started/<run_id>.json`, and
`seconds_since_last_run` takes the newest of the finished runs and the claims. So a run
launched while another is fetching is refused, as the hour rule always intended.
Only non-forced runs claim a slot, so `--force` behaves as before.

tests/test_run_gap.py, 6 tests. Mutation check: replacing the claim lookup with `[]`, which is
exactly the old behaviour, fails 2 of the 6. A damaged claim file is ignored rather than fatal.
Full suite: 244 passed, 1 skipped.

Note on my own tooling mistake, again: the backup before the mutation check went to `$TMPDIR`
with TMPDIR unset, so it wrote to the filesystem root and the restore silently failed, leaving
the mutant in the file. Same shape as the `||` short-circuit on 3 Dec. runs.py is tracked by
git, so nothing was lost. Lesson: do not hand-roll a backup for a tracked file, and never
chain a backup with `||`.

## 4 Dec 2026: pilot run 2, and whether run 1 is still usable

Pilot run 2 ran at 05:07Z, over an hour after run 1 (3 Dec 18:30Z), so the gap rule is satisfied.

I was worried run 1 was void, because the code changed between the two runs. Compared every
store-check across the two runs: 9 of 90 changed, 81 unchanged. Every single change is
`unknown` -> a verdict:

- check 7 on Brand 01 (-> pass), Brand 09, Old-list store W1, Old-list store W2, Old-list store W3 (-> fail).
  Cause: the 429 listing fallthrough. Run 1 could not judge the listing page at all.
- checks 1 to 4 on Old-list store W4 (-> pass). Cause: Wix `/product-page/<slug>` discovery.
  Run 1 found no product pages on a Wix store, so it judged nothing.

Not one pass became a fail or the other way round. So run 1 never contradicts run 2; it was
blind in 9 places and the fixes gave it sight. Since `unknown` never counts as a fail, run 1
cannot outvote a real result in the 2-of-3 majority. Run 1 therefore stays in, and no extra
run is needed to replace it. Had there been a single pass/fail flip, run 1 would have had to go.

Side effect worth noting: this is the first evidence on a real store that the Wix discovery fix
works. Old-list store W4 went from 0 product pages to 3 judged pages.

## 4 Dec 2026: the "no store named in public" rule is now a test

Checked the three generated public reports against every brand and domain in both store
lists: none leaks. But only the name column is anonymised (`s.label if public else ...`),
and the cells carry statuses rather than reasons, so the rule held by accident of layout.
A later change that printed a reason or an evidence URL into the table would leak silently.

tests/test_public_report.py, 5 tests. The summary used has the store's real URL in every
reason and evidence field, so the test fails if any of that reaches the public table. It also
asserts the private report still DOES name the store, so the guard cannot be satisfied by
stripping names everywhere.

Mutation check: making public mode use the private name fails 4 of the 5.
Full suite: 249 passed, 1 skipped.

Leads run 2: compared all store-checks against run 1. 22 changed, 0 pass/fail flips, every
change `unknown` -> a verdict, almost all check 7 gaining a result from the 429 fix. Same
conclusion as pilot: leads run 1 stays in the majority.

Check 7 in run 2 alone: pilot 8 fail, 1 pass, 1 unknown of 10. Leads 32 fail, 1 pass,
7 unknown of 40. Not yet a majority; run 3 has to vote before any of this is quotable.

## 4 Dec 2026, evening: restart on a new machine, from Mindcase

The old runs and store lists stayed on the Windows laptop (gitignored). Started fresh on a Mac.

New lists, built from Mindcase `india-funding/companies` (sector Ecommerce, status live, last
round 2024-09 or later, 424 companies, free). Kept sub-sector D2C with HQ in India and a
website: 289 stores, in `data/mindcase_ecom.csv`. Sorted by last round, newest first:
`data/pilot.csv` is the first 10, `data/leads.csv` the next 40. Category is a keyword guess
from the Mindcase description and can be wrong. Brand 02 is set to the Brand 02 store, because
a second Brand 02 domain is not the shop (see above). These are different stores from the old
lists, so the old runs and the old public reports do not carry over.

### Bug: two lists started in the same second shared one run id

Pilot run 1 and leads run 1 started in the same second, so both got run id
20261204T152944Z. Run files and start claims were named by run id alone, so:
- the pilot claim overwrote the leads claim, and a scheduled leads run 2 started 3 minutes
  after leads run 1 (run 20261204T153247Z). For about 8 minutes the first stores of the leads
  list got two of our crawlers at once, so twice our stated rate. I stopped it by hand. It
  saved no result. Its claim is kept, because the run did start.
- the leads result would have overwritten pilot run 1. Pilot run 1 was copied to
  out/runs_backup/ before that could happen and restored under its own name.

Fix: run files and claims are named `<run_id>_<list>.json`. Old names still load.
Test: test_run_gap.py::test_two_lists_started_in_the_same_second_keep_both_runs_and_both_claims.
It fails on the old code and passes on the new. Full suite: 250 passed, 1 skipped.

### Deep pass moved earlier
The top 20 for the deep pass (`--pages 10`) is fixed from leads runs 1 and 2, not 3, so deep
run 1 fits in the hour between leads runs 2 and 3. Leads and deep share hosts, so one script
runs them strictly one after another. The top 20 file is not changed after deep run 1.

## 4 Dec 2026, 22:45 IST: hand check of the pilot, done by Claude

The user asked Claude to do the pilot hand check. Results are in out/handcheck_claude.csv
(gitignored), separate from out/handcheck.csv so a person can still do their own.
Every note starts "Claude, not a person." It must not be described as a human hand check.

How it was done:
- Read the pages pilot run 2 saved in data/raw/20261204T163102Z, so the same bytes the tool
  judged. Evidence was pulled with a small script that only finds snippets (like Ctrl+F on
  view-source). It does not call agentscan's checks. The calls were made by reading them.
- Not blind: the run 1 pilot table had been printed earlier in the session.
- New requests, all with the declared agent, robots obeyed, 6 s apart, before pilot run 3:
  3 Brand 06 product pages, 1 Brand 06 listing page, the Brand 08 FAQ (7 in total
  with robots.txt). Saved in data/raw/handcheck_claude.
- Check 8 is unknown for all 10: it needs a person at checkout, and our agent never opens
  /cart or /checkout.

Tool problems the hand check found (to fix after tonight's runs, not during them):
- Brand 06: the product sampler took three /blog/product/... posts as product pages, and
  /blog/product as the listing page. Real product pages (from the store's own product
  sitemap) have Product schema, INR price and InStock. So any fail on checks 2 to 4 for this
  store comes from the wrong pages.
- Brand 01 check 6: the returns link chosen was a promo banner ("Easy 15-Day Return Policy") that
  points at /collections/fresh-drops. The store's Shipping & Returns page states both.
- Brand 05 check 7: every card element carries data-sizes-available and data-available next to
  the price. If the tool fails this store on check 7, it is not reading card attributes.

Judgment calls (6 rows, marked "JUDGMENT CALL" in the sheet): shipping text only in a meta
description (Brand 03) or an embedded data script (Brand 07); shipping only in a FAQ the scan did
not open (Brand 08); returns page with refund days but no return window (Brand 10);
hidden theme "Sold out" labels not counted as stock (Brand 01); per-variant availability data inside
the card counted as stock (Brand 04).

## 4 Dec 2026, 22:44 IST: session ended, schedulers died

The Claude Code session ended and took both background schedulers with it. Deep run 1
(20261204T165427Z) was killed after 18 of 20 stores and saved nothing; its start claim is kept,
because it did send requests. Pilot run 3 and leads run 3 had not started. Restarted the same
plan as one detached script, out/chain_tonight.sh (log: out/chain_tonight.log): pilot run 3 on
its own, then leads run 3, then deep runs 1, 2 and 3, one after another.

## 4 Dec 2026, 23:30 IST: agreement on the old rules, fixes, fresh runs

`agentscan agreement data/pilot.csv --handcheck out/handcheck_claude.csv` on the 3 pilot runs:
67 of 76 agree (88%), gate 90%: FAIL. Check 6 at 70%, check 7 at 67%. All other checks 90%+.

Fixed (tests/test_handcheck_fixes.py, 5 of its 6 tests fail on the old code; suite 257 passed, 1 skipped):
1. Product URLs: /blog/product/<post> (and /blogs/, /news/, /articles/ ...) is not a product page.
   /<slug>/dp is one. Brand 06 now gets real product pages from its sitemap.
2. Check 6: "a 15-day return policy" counts as a number of days. Brand 01.
3. Check 7: stock and sizes in card attributes (data-available, data-sizes-available) count. Brand 05.
4. Check 7: a class="hidden" label inside a card (the theme's "Sold out" text, on every card) is
   not stock. Only inside cards, and not when the class is responsive (Tailwind "hidden md:block").
   Brand 01.
Checked on the saved real pages: Brand 01 check 7 goes from 7 of 8 to 0 of 8, Brand 05 from 0 of 8 to
8 of 8, Brand 02 and Brand 09 stay 0 of 8, Brand 01 check 6 now finds "15-day return policy".

Not changed, left as judgment calls for the user: Brand 03 (shipping time only in the meta
description), Brand 07 (FAQ answers only in an embedded data script), Brand 04 (card detection).

Because the rules changed, the 3 pilot and 3 leads runs from tonight were moved to
out/runs_v1_oldrules/ with their claims and reports, not deleted, and not mixed with new runs.
Fresh runs started 23:31 with the fixed code: out/chain_v2.sh, log out/chain_v2.log.
Pilot runs 1-3 on their own; leads run 1, run 2, rank and fix the top 20, deep run 1, leads
run 3, deep runs 2 and 3.


## 5 Dec 2026, 01:20 IST: wrap-up

- Stopped the deep runs to finish early. The top 20 rests on the leads runs alone.
- Built reports, agreement, rank and openers from 2 runs per list. Agreement 92% (67 of 73), gate passes.
- Openers bug: a domain with "www." read as a link, so 8 of 20 openers were marked NO. The opener now writes the
  bare domain. It also said "three times" with 2 runs saved; it now states the real count. 2 tests added.
- Run 3 of pilot and leads is scheduled for 01:34 (out/finish_v2.sh), then every output is rebuilt.

## 5 Dec 2026: run 3 and cleanup

- Run 3 of pilot and leads finished at 01:58. All results now use 3 runs (fail = failed in 2 of 3).
- Check 7 now fails on 37 of 41 judged stores (was 32 of 36 with 2 runs). Other checks unchanged.
- Agreement with Claude's hand check: 73 of 76 (96%). Left: Brand 03 and Brand 07 on check 6, Brand 04 on check 7.
- Repo cleanup for review: README cut to one page, STATUS.md and HANDOFF.md removed (their content is here and in
  the README), the 3-store domain test report removed, the wrong company name in outreach/sequence.md fixed.
- The README said the stores raised "since September 2024". The lists run June to November 2026. Fixed.

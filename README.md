# agentscan

agentscan checks what a plain AI agent can read on an online store. A plain agent has no browser and runs no JavaScript. It reads the raw HTML, like most shopping agents do today.

## Results so far (5 Dec 2026)

50 Indian D2C stores that raised a round since September 2024 (Mindcase `india-funding/companies`). Two runs an hour apart; a check fails only if it failed in both. No store is named: the reports in `out/public/` are anonymous.

| Finding | Stores |
|---|---|
| Listing cards leave stock and sizes off (check 7) | 32 of 36 judged |
| No return window in days, or no shipping cost or time, as text (check 6) | 13 of 49 |
| No schema.org Product on product pages (check 2) | 3 of 46 |
| Stock not stated on product pages (check 4) | 3 of 46 |
| Price only inside scripts (check 3) | 0 of 46 |

The gap is not the product page. It is the listing page, where an agent picks what to open. That matches CartTrace-100k: agents fail most at reading product facts, and often decide from the listing alone.

**How much to trust it.** On the 10 pilot stores the tool agreed with a hand check on 67 of 73 rows (92%; gate 90%, every scored check at 80% or more). Claude did that hand check, not a person, and it was not blind. It found 4 tool errors, fixed with tests (BUILD_LOG.md, 4 Dec). The 6 rows left are judgment calls, listed in `out/agreement.md`. A blind hand check by a person is the next step.

**What it feeds.** `agentscan rank` picks the 20 stores where a plain agent misses most and says why each is on the list. `agentscan openers` writes one cold email opener per store and refuses any opener with a number that is not in the scan or in the published research.

It runs 9 checks on each store:

| # | Check | Pass means |
|---|---|---|
| 1 | Gets in | The home page and product pages come back as real HTML, not a block page. |
| 2 | Product schema | A schema.org Product (JSON-LD or microdata) on 2 of 3 product pages. |
| 3 | Price is text | Price and currency in the raw HTML (schema, meta tag or text), not only in a script. |
| 4 | Stock stated | In stock or sold out is stated in schema or in words. |
| 5 | Variants readable | Each size or colour states if it is available (schema offers, or options marked in the markup). |
| 6 | Shipping and returns | Returns page gives a number of days and shipping page gives a cost or a delivery time, as text. With no shipping or returns link, it reads up to 2 FAQ, Terms or Legal pages, where the number must sit near a shipping or return word. |
| 7 | Listing facts | More than half of the product cards on a search or listing page show price and stock or sizes. A price alone is not enough: an agent cannot tell if your size is in stock. Stock or sizes written as card attributes (`data-available`, `data-sizes-available`) count. A `class="hidden"` "Sold out" label that sits in every card does not. |
| 8 | Phone-OTP signal | A known phone-code checkout widget is in the page. A signal, never scored. |
| 9 | Agent protocol (UCP) | The store publishes a Universal Commerce Protocol profile at /.well-known/ucp, so agents can find its checkout API. A signal, never scored. |

Each result is pass, fail, unknown or blocked, with the URL, the HTTP status and the exact snippet as evidence. Unknown never counts as a fail.

## How it behaves on a store

- It is a declared agent. Every request says `agentscan/0.1 (+repo link)` in the User-Agent. It never pretends to be a browser.
- It obeys robots.txt for the `agentscan` token. If robots.txt gives a server error, it asks the store for nothing.
- It never requests /cart, /checkout, /checkouts, /account, /admin or /orders, even if robots.txt allows them, and it does not follow a redirect to them.
- At most 1 request every 6 seconds per store. A store takes about 3 minutes per run (185 s on average in the pilot).
- If the store answers HTTP 429 (too many requests), it waits as long as the Retry-After header says (30 s if missing, no retry if over 90 s), then asks once more. If the 429 lasts:
  - on the home page, the result is **blocked**;
  - on any other page, the result is **unknown**. A 429 on the fifth page measures how many pages we asked for. A real agent reading 1 to 3 pages would rarely hit it.
- A real refusal (a Cloudflare challenge, a 403) is **blocked** wherever it happens.
- It samples 3 product pages (skipping gift cards, bundles and blog posts about products). A product check passes if 2 of 3 pages pass. It needs at least 2 pages it could judge; with fewer, the result is unknown.

## Set up

You need Python 3.11 or newer.

### Windows (PowerShell)

```
cd agent-scan
python -m venv .venv
.venv\Scripts\Activate.ps1
```

If PowerShell says running scripts is disabled, run this once, then activate again:

```
Set-ExecutionPolicy -Scope CurrentUser RemoteSigned
```

Then:

```
python -m pip install -U pip setuptools
pip install -e ".[dev]"
pytest
```

### Mac

```
cd agent-scan
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -U pip setuptools
pip install -e ".[dev]"
pytest
```

Update pip and setuptools first. With an old setuptools, one dependency (jstyleson) fails to build.

## Commands

Activate the virtual environment first. On Windows use `\` in paths (`data\pilot.csv`).

**check**: one quick run on one store. Prints the results and saves nothing.

```
agentscan check https://example-store.com
```

**scan**: one run over every store in a CSV. The CSV needs `brand,url` and can have `category,round,round_date,source_url`. Do 3 runs at least an hour apart. A check fails only if it fails in 2 of 3 runs.

```
agentscan scan data/pilot.csv
agentscan scan data/pilot.csv --only store_a --only store_b
agentscan scan data/pilot.csv --force
```

`--force` runs even if the last run was under an hour ago. The run is saved but left out of the results. Other options: `--workers 5` (stores in parallel; each store still gets 1 request per 6 s), `--no-cache` (do not keep raw HTML in data/raw/), `--out out`.

**report**: rebuild the results from every saved run. `scan` does this for you at the end.

```
agentscan report data/pilot.csv
agentscan report data/pilot.csv --beta 5 --beta 7
```

`--beta 5` marks check 5 as beta and leaves it out of the score. `--include-forced` also uses forced runs.

It writes:

- `out/pilot_results.csv`: one row per store, check and run, with evidence.
- `out/pilot_report.md`: the table with store names, and run-to-run agreement.
- `out/public/pilot_report.md`: the same table with stores as "Brand 01, apparel, Series A". Only this one may be shared.
- `out/handcheck.csv`: the blind hand-check sheet.

**agreement**: compare the tool with your hand check. Gate: 90% overall, 80% per check.

```
agentscan agreement data/pilot.csv
agentscan agreement data/pilot.csv --handcheck out/handcheck.csv
```

Writes `out/agreement.md`.

**drafts**: write cold email drafts from the saved runs, one per store with something to fix. Rules first. Nothing is sent.

```
agentscan drafts data/pilot.csv
agentscan drafts data/pilot.csv --polish
```

Writes `out/pilot_drafts.md` and `out/pilot_drafts.csv`. A draft only uses findings that held in 2 of 3 runs, at most 2 of them, with the evidence next to it. Product facts and the listing page come first, because that is where agents fail most often (CartTrace-100k). Fill in `{first_name}` and `{sender}`, check each claim against the evidence, then send it yourself.

With `--polish`, Claude Sonnet 5.5 rewrites each draft so it reads less like a template. The rewrite is used only if it passes two checks, else the rule draft stays and the `polished` column says why:

1. Rules: no new number, link, domain or brand-style name, no em dash, exactly one question, `{first_name}` and `{sender}` kept, at most 20% longer.
2. Jev: the chance that the rewrite states something about the store that the findings do not is 0.2 or less.

**leads**: build a store list from funding articles. Nothing is fetched: save each article as a `.txt` file in `data/private/articles/` first.

```
agentscan leads data/private/articles
```

Jev decides which articles are leads (an Indian D2C brand with its own store raised a round; kept at p 0.6 or more). Claude Haiku 5.5 pulls brand, site, category, round, amount and date as typed JSON, and never guesses a site. Writes `data/private/leads.csv` (gitignored). Check every row, add missing sites, then copy the ones you want into `data/pilot.csv`.

### Claude and Jev keys

Scans, checks, the report and the agreement never use a model. They must give the same answer every time and be checkable by hand. Only `leads` and `drafts --polish` call an API. Install the extra and set keys on your laptop, never in the repo:

```
pip install -e .[ai]
ant auth login            # or set ANTHROPIC_API_KEY
```

Windows: `$env:TYPESAFE_API_KEY = "..."`. Mac: `export TYPESAFE_API_KEY=...`. Without the Jev key, `leads` keeps every article and `--polish` keeps the rule drafts.

**save-fixtures**: save the exact pages our agent received from one store, as test fixtures. Use store_a, store_b, store_c as names, never the brand.

```
agentscan save-fixtures https://example-store.com store_a
```

This writes `tests/fixtures/real/store_a/`. `pytest` then checks that the code still gives the results in its `manifest.json` "expected". Hand-check those results once.

## The hand check

1. After 3 runs, open `out/handcheck.csv`. It does not show the tool's answers.
2. For each row, look where `where_to_look` says, the way `how_to_check` says. Use view-source, not the normal page, because the agent sees the source.
3. Write `pass`, `fail` or `unknown` in `my_result`. For check 8 write `otp` or `no_otp` (`signal` or `no_signal` also work). For check 9 write `signal` or `no_signal`.
4. Run `agentscan agreement data/pilot.csv`.

Rows where you or the tool say unknown are left out. Blocked from the tool counts as fail. If you run `report` again after you started filling the sheet, it writes `handcheck_new.csv` and leaves your sheet alone.

## Privacy

- `data/pilot.csv` (the brand list), `data/private/`, `data/raw/` and `out/` are gitignored. Only `out/public/` may be committed.
- Fixtures mask emails and Indian phone numbers. They can still hold reviewer names, so `tests/fixtures/real/` is gitignored. Read them before you commit any.
- Committed files never name a real store. Use store_a, store_b, store_c.

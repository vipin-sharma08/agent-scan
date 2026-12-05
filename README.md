# agentscan

agentscan reads an online store the way most AI shopping agents do today: raw HTML, no browser, no JavaScript. It reports what the agent can and cannot see.

## Start here

- **What it found:** on 37 of 41 Indian D2C stores it could judge, the product cards on the search or listing page leave out stock and sizes. A shopper sees them. An agent does not.
- **Why it matters:** General Machines' CartTrace-100k study found that agents fail most at reading product facts, and often decide from the listing page alone.
- **What it feeds:** a ranked list of stores to contact, with a cold email opener for each, built only from that store's own result.
- **Try it:** `pip install -e .` then `agentscan check https://any-store.com`

## Results

50 Indian D2C stores that raised a round between June and November 2026 (source: Mindcase). Each store was scanned 3 times, an hour apart. A check fails only if it failed in at least 2 of the 3 runs. No store is named: the reports in [`out/public/`](out/public/) use labels like "Brand 01, apparel, Series B".

| Finding | Stores |
|---|---|
| Listing cards leave out stock and sizes (check 7) | 37 of 41 |
| No return window in days, or no shipping cost or time (check 6) | 13 of 49 |
| No product schema on product pages (check 2) | 3 of 46 |
| Stock not stated on product pages (check 4) | 3 of 46 |
| Sizes or colours don't say if they're available (check 5) | 2 of 30 |
| Price hidden inside scripts (check 3) | 0 of 46 |

Product pages are mostly fine. The gap is the listing page, where an agent picks what to open.

**How far to trust it:**
- On the 10 pilot stores, the tool agreed with a hand check on 73 of 76 results (96%). Every check agreed at 80% or more.
- The hand check was done by Claude, not a person, and it was not blind.
- It found 4 tool errors, each fixed with a test (see [`BUILD_LOG.md`](BUILD_LOG.md)).
- The 3 results left are judgment calls.
- A blind hand check by a person is the next step.

## The 9 checks

| # | Check | Passes when |
|---|---|---|
| 1 | Gets in | Home and product pages return real HTML, not a block page. |
| 2 | Product schema | schema.org Product data is on product pages. |
| 3 | Price is text | Price and currency are in the HTML, not only in a script. |
| 4 | Stock stated | The page says in stock or sold out. |
| 5 | Variants readable | Each size or colour says if it is available. |
| 6 | Shipping and returns | A shipping cost or delivery time, and a return window in days, are written as text. |
| 7 | Listing facts | Most product cards on a search or listing page show stock or sizes, not just a price. |
| 8 | Phone-code checkout | Signal only: a checkout widget that likely asks for a phone code. |
| 9 | Agent protocol | Signal only: the store publishes a UCP profile for agents. |

Product checks sample 3 product pages and pass on 2 of 3. Every result comes with the page it read and the exact text it saw. "Unknown" never counts as a fail.

## How it behaves on a store

- It says who it is (`agentscan/0.1` plus a link to this repo) and never pretends to be a browser.
- It follows robots.txt.
- It never opens cart, checkout, account, admin or order pages.
- It makes at most 1 request every 6 seconds per store, so a store takes about 3 minutes.
- If a store says "too many requests" (HTTP 429), it waits and tries once more.

## Set up

Python 3.11 or newer.

```
python3 -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\Activate.ps1
python -m pip install -U pip setuptools
pip install -e ".[dev]"
pytest
```

## Commands

| Command | What it does |
|---|---|
| `agentscan check <url>` | One quick scan of one store. Saves nothing. |
| `agentscan scan stores.csv` | One run over a CSV of stores (`brand,url`, plus optional `category,round,round_date`). Run it 3 times, an hour apart. |
| `agentscan report stores.csv` | Rebuilds the results from all saved runs. Writes a named report to `out/` and an anonymous one to `out/public/`. |
| `agentscan agreement stores.csv` | Compares the tool with the hand check sheet (`out/handcheck.csv`). |
| `agentscan rank stores.csv` | Picks the 20 stores where an agent misses most, and says why. |
| `agentscan openers stores.csv` | Writes one email opener per ranked store. Refuses any number that isn't in the scan or the cited research. |
| `agentscan drafts stores.csv` | Writes full email drafts from findings that held in 2 of 3 runs. Nothing is sent. |

The checks never use an AI model, so they give the same answer every time and can be checked by hand.

Two optional commands use Claude, and neither was used for the results above:
- `agentscan leads`: builds a store list from saved funding articles.
- `agentscan drafts --polish`: rewrites drafts and rejects any rewrite that adds a claim.

They need `pip install -e ".[ai]"` and an API key.

## Privacy

- Store lists, raw pages and named results stay on the laptop and out of git. Only the anonymous reports in `out/public/` are committed.
- No file in this repo names a real store.

## More

- [`BUILD_LOG.md`](BUILD_LOG.md): every decision and fix, with dates.
- [`outreach/`](outreach/): the email sequence and the opener test plan.
- [`CLAUDE.md`](CLAUDE.md): the notes Claude Code worked from.

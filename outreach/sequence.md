# Cold email sequence

Three emails, as General Machines might send them once StoreScore launches. Written to be
sent by a person who has read the store's own scan output first.

Rules this sequence follows:
- One claim per email, measured on that store, with the page it came from.
- Every outside number names its source. The only numbers used are in `src/agentscan/sources.py`.
- No store is named, ranked or compared against another store, in public or in the email.
- agentscan is the quick first scan. StoreScore is the deep check. The email never pretends
  the first is the second.
- Nothing is sent automatically. A person reads and edits every email.

Fields: `{first_name}`, `{brand}`, `{domain}`, `{page}`, `{n}`, `{total}`, `{sender}`.
`{n}` and `{total}` come from the store's own scan, never typed by hand.

---

## E1, day 0

**Subject:** {brand}: what a shopping agent cannot read on {domain}

Hi {first_name},

I pointed a plain AI shopping agent at {domain}, three times, an hour apart. It reads the
page the way most agents do today: no browser, no JavaScript.

On {page}, {n} of {total} product cards do not say whether the item is in stock or which
sizes are left. A shopper sees all of it. An agent reading the page does not.

In CartTrace-100k, General Machines' study of 101,416 agent shopping journeys, reading
product facts was the most common failure, in 37.5% of journeys.

Want the one-page scan?

{sender}

---

## E2, day 3

**Subject:** The page agents decide on

Hi {first_name},

One more thing from the run on {domain}. The agent made its choice from your search results,
not your product page. In CartTrace-100k the agent skipped the product page on 46.8% of
journeys on Shopify stores, the highest of any platform they tested.

That matters because the facts it needs are on the page it skipped. General Machines'
advice to stores is to put size, stock and delivery on the search result itself.

The quick scan I ran covers nine checks on a handful of pages. The deep check, StoreScore,
runs a real agent through the store and gives you the trace of where it stopped. Want me to
put {brand} forward for it?

{sender}

---

## E3, day 8

**Subject:** Closing the loop on {domain}

Hi {first_name},

I will stop here, so this is the last one.

The short version of what the agent found on {domain} is in the scan I offered: {n} of
{total} pages missing the fact an agent needs to decide. It is a small change to the
template, not a rebuild.

If this is not yours to own, who looks after {domain}? I will send it to them instead and
leave you out of it.

{sender}

---

## Notes for whoever sends this

- E2's 46.8% figure is for Shopify stores. Only use it when the scan found the store on
  Shopify. For other platforms, drop that sentence and use the 37.5% read-facts figure.
- If check 8 fired (a phone-code checkout), say so as an observation from the raw HTML and
  label it as needing a real agent run to confirm. We have not completed a checkout.
- If the store blocked the agent, E1 changes to the refusal: that is the whole finding, and
  there are no page counts to quote.
- Stop the sequence on any reply, including an unsubscribe.

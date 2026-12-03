# Opener test

## Hypothesis

An opener that names a check that failed on the prospect's own store gets more positive
replies than a generic opener about agent readiness.

Both arms are the same email after the first two sentences, so the test is about the opener
and nothing else.

- **Arm A, measured opener.** One fact from that store's own scan, with the page and the
  count. Example: "On /collections/all, 8 of 8 product cards do not say whether the item is
  in stock."
- **Arm B, generic opener.** The same claim about stores in general, with no measurement of
  theirs. Example: "Most D2C stores do not show stock or sizes where an AI agent reads."

## Metric

Positive replies divided by leads contacted.

A positive reply is one that asks for the scan, asks a question about the finding, or asks
for a call. An out-of-office, an unsubscribe, a bounce or a "not interested" is not positive.
One person classifies every reply, and does not know which arm the lead was in while doing it.

## Size

100 leads per arm, 200 in total, assigned at random when the list is built. Leads are
assigned by store, so no store ever sees both arms.

200 leads is small. At a 5% base rate it can only see a large difference, roughly a doubling.
It cannot measure a 1 or 2 point difference, and the write-up has to say so.

## Stop rule

Read the result once, after all 200 are contacted and the reply window of 10 days has closed.
No peeking and stopping early, because stopping on an early lead is how a coin flip turns
into a finding.

If the difference is under 5 positive replies either way, the answer is "not measured here",
not "no difference".

## Pause rule

Pause every send if bounces pass 2% of messages delivered, and fix the list before resuming.
Also pause on any spam complaint, or if a provider starts deferring our mail.

## What would make me drop the measured opener

If Arm A does not beat Arm B, the per-store scan is still useful for the call, but it is not
worth the time it takes to run before the first email. In that case the scan moves after the
reply, not before the send.

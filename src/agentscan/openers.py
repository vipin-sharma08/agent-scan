"""One opener per store, built by rule, plus the rule check that each one has to pass.

An opener is the first line of a cold email, so it gets one fact we measured on that store,
one number from a source we read, and one easy ask. No links. Under 70 words.

The check is the point of this module. It refuses an opener that is too long, uses an em dash,
names no check that actually failed for that store, or carries a number that is neither in
our own scan output nor in sources.FACTS.
"""

from __future__ import annotations

import csv
import re
from dataclasses import dataclass
from pathlib import Path

from .models import BLOCKED, FAIL
from .rank import Ranked
from .sources import ALLOWED_NUMBERS, CARTTRACE, fact_for

MAX_WORDS = 70

# What to say about each check, in one clause. Keyed by check id.
FAILURE_CLAUSE = {
    1: "turned away a declared shopping agent at the home page",
    2: "carries no schema.org Product data",
    3: "keeps the price out of the raw HTML",
    4: "does not say in the raw HTML whether an item is in stock",
    5: "lists sizes without saying which are available",
    6: "states no return window or delivery time an agent can read",
    7: "leaves stock and sizes off the listing cards",
}
# The same clause for a plural subject: "3 of 3 product pages do not say ...".
FAILURE_CLAUSE_PLURAL = {
    1: "turned away a declared shopping agent at the home page",
    2: "carry no schema.org Product data",
    3: "keep the price out of the raw HTML",
    4: "do not say in the raw HTML whether an item is in stock",
    5: "list sizes without saying which are available",
    6: "state no return window or delivery time an agent can read",
    7: "leave out stock and sizes",
}
# The source number that fits each check. Product-fact checks get the read-facts figure;
# the listing check gets the Shopify page-skip figure, which is what it is about.
NUMBER_FOR = {1: "one in five", 2: "37.5%", 3: "37.5%", 4: "37.5%", 5: "37.5%", 6: "37.5%", 7: "46.8%"}
NUMBER_CLAUSE = {
    "37.5%": "Across 101,416 agent journeys, reading product facts failed in 37.5% of them (CartTrace-100k).",
    "46.8%": "In CartTrace-100k the agent skipped the product page on 46.8% of Shopify journeys, "
             "deciding from the listing alone.",
    "one in five": "CartTrace-100k notes about one merchant home page in five is unreadable to a declared agent.",
}
ASK = "Worth a two-minute look at the three pages?"


@dataclass
class Opener:
    brand: str
    domain: str
    check_id: int
    text: str
    words: int
    problems: list[str]

    @property
    def ok(self) -> bool:
        return not self.problems


def _lead_check(r: Ranked) -> int | None:
    """The check to lead on: the listing first, then product facts, then the rest."""
    for cid in (7, 3, 4, 5, 2, 6, 1):
        if cid in r.failed:
            return cid
    return None


_RUN_WORDS = {1: "once", 2: "twice", 3: "three times"}


def build(r: Ranked, pages: int, runs: int = 3) -> Opener | None:
    s = r.summary
    cid = _lead_check(r)
    if cid is None:
        return None
    agg = s.aggs[cid]
    domain = s.domain or s.row.url.split("//")[-1].strip("/")
    domain = domain.removeprefix("www.")  # a bare domain is a name, "www." reads as a link
    times = _RUN_WORDS.get(runs, f"{runs} times")
    if agg.final == BLOCKED:
        measured = (f"A plain shopping agent asking {domain} for a product page was refused, "
                    f"{times} in a row.")
    else:
        from .rank import failure_count
        count = failure_count(agg.latest_reason, pages)
        lead = re.match(r"(\d+) of", count)
        clause = FAILURE_CLAUSE_PLURAL[cid] if lead and int(lead.group(1)) > 1 else FAILURE_CLAUSE[cid]
        how = f"We ran it {times}, an hour apart." if runs > 1 else "We ran it once."
        measured = f"On {domain}, {count} {clause}. {how}"
    text = " ".join([measured, NUMBER_CLAUSE[NUMBER_FOR[cid]], ASK])
    return check(Opener(brand=s.row.brand, domain=domain, check_id=cid, text=text,
                        words=len(text.split()), problems=[]), r)


# A standalone number. The trailing (?!\w) keeps names like "CartTrace-100k" from reading as 100.
_NUMBER = re.compile(r"(?<![\w.])\d[\d,]*(?:\.\d+)?%?(?!\w)")


def check(o: Opener, r: Ranked) -> Opener:
    """Refuse an opener that breaks a rule. Every problem is reported, not just the first."""
    problems: list[str] = []
    if o.words > MAX_WORDS:
        problems.append(f"{o.words} words, over {MAX_WORDS}")
    if "—" in o.text or "–" in o.text:
        problems.append("uses an em or en dash")
    if "http" in o.text or "www." in o.text:
        problems.append("contains a link")
    if o.check_id not in r.failed:
        problems.append(f"names check {o.check_id}, which did not fail for this store")
    for number in _NUMBER.findall(o.text):
        if number in ALLOWED_NUMBERS or fact_for(number):
            continue
        if _from_our_own_scan(number, r):
            continue
        problems.append(f"number {number!r} is not in our scan output or in sources.FACTS")
    o.problems = problems
    return o


def _from_our_own_scan(number: str, r: Ranked) -> bool:
    """True if the number is one our own checks produced for this store."""
    haystack = " ".join(filter(None, [
        r.why_on_list,
        *(a.latest_reason or "" for a in r.summary.aggs.values()),
        "once twice three 3",  # the run count, which is our own method
    ]))
    return number in _NUMBER.findall(haystack)


def write_openers(ranked: list[Ranked], path: Path, pages: int, runs: int = 3) -> tuple[int, list[Opener]]:
    openers = [o for r in ranked if (o := build(r, pages, runs)) is not None]
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["brand", "domain", "lead_check", "words", "passes_rule_check", "problems",
                    "opener", "source"])
        for o in openers:
            w.writerow([o.brand, o.domain, o.check_id, o.words, "yes" if o.ok else "NO",
                        "; ".join(o.problems), o.text, CARTTRACE])
    return len(openers), [o for o in openers if not o.ok]

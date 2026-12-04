"""Tests for the opener rule check in stage 10.

The rule check is the deliverable here, not the wording, so most of these feed it a bad
opener on purpose and assert it says why.
"""

from __future__ import annotations

import csv

from agentscan.models import BLOCKED, FAIL, PASS, StoreRow
from agentscan.openers import MAX_WORDS, Opener, build, check, write_openers
from agentscan.rank import Ranked, rank_stores
from agentscan.report import Agg, StoreSummary
from agentscan.sources import ALLOWED_NUMBERS


def ranked_store(finals, reasons=None, brand="Brand", category="menswear",
                 round_="Series B (Rs 109 Cr)", date="2026-10-19") -> Ranked:
    row = StoreRow(brand=brand, url="https://brand.example.in", category=category,
                   round=round_, round_date=date, source_url="https://example.com/a")
    s = StoreSummary(row=row, label=brand, domain="brand.example.in", platform="Shopify")
    for cid, final in finals.items():
        s.aggs[cid] = Agg(check_id=cid, final=final, statuses=[final] * 3,
                          latest_reason=(reasons or {}).get(cid, ""), latest_evidence="")
    return rank_stores([s], pages=3)[0]


ALL_PASS = {c: PASS for c in range(1, 8)}


def test_an_opener_names_the_check_that_failed_and_cites_a_real_number():
    r = ranked_store({**ALL_PASS, 7: FAIL},
                     reasons={7: "0 of 8 product cards show price and stock or sizes"})
    o = build(r, pages=3)
    assert o is not None and o.ok, o.problems
    assert "8 of 8 product cards" in o.text
    assert "46.8%" in o.text and "CartTrace-100k" in o.text
    assert o.words <= MAX_WORDS


def test_every_opener_stays_under_seventy_words_and_has_no_link():
    for cid in (1, 2, 3, 4, 5, 6, 7):
        r = ranked_store({**ALL_PASS, cid: FAIL})
        o = build(r, pages=3)
        assert o is not None, cid
        assert o.ok, (cid, o.problems)
        assert o.words <= MAX_WORDS
        assert "http" not in o.text


def test_no_opener_for_a_store_where_nothing_failed():
    assert build(ranked_store(ALL_PASS), pages=3) is None


def test_a_blocked_store_gets_the_refusal_wording():
    r = ranked_store({**ALL_PASS, 1: BLOCKED})
    o = build(r, pages=3)
    assert o is not None and o.ok, o.problems
    assert "refused" in o.text


# ---------- the check refuses bad openers ----------


def test_check_refuses_an_opener_that_is_too_long():
    r = ranked_store({**ALL_PASS, 3: FAIL})
    long = " ".join(["word"] * (MAX_WORDS + 1))
    o = check(Opener("B", "b.in", 3, long, len(long.split()), []), r)
    assert any("over" in p for p in o.problems)


def test_check_refuses_an_em_dash():
    r = ranked_store({**ALL_PASS, 3: FAIL})
    o = check(Opener("B", "b.in", 3, "A short line — with a dash.", 6, []), r)
    assert any("dash" in p for p in o.problems)


def test_check_refuses_a_link():
    r = ranked_store({**ALL_PASS, 3: FAIL})
    o = check(Opener("B", "b.in", 3, "See https://example.com for more.", 5, []), r)
    assert any("link" in p for p in o.problems)


def test_check_refuses_a_check_that_did_not_fail():
    r = ranked_store({**ALL_PASS, 3: FAIL})
    o = check(Opener("B", "b.in", 7, "Your listing cards hide stock.", 5, []), r)
    assert any("did not fail" in p for p in o.problems)


def test_check_refuses_a_number_we_never_read_or_measured():
    r = ranked_store({**ALL_PASS, 3: FAIL})
    o = check(Opener("B", "b.in", 3, "Agents fail on 91.4% of stores.", 6, []), r)
    assert any("91.4%" in p for p in o.problems)


def test_check_allows_a_number_our_own_scan_produced():
    r = ranked_store({**ALL_PASS, 3: FAIL},
                     reasons={3: "price and currency in raw HTML: 1 of 3 product pages pass"})
    o = check(Opener("B", "b.in", 3, "Price is missing on 2 of 3 product pages.", 8, []), r)
    assert o.ok, o.problems


def test_the_18_9_percent_figure_is_not_allowed():
    """We never read it on a page we fetched, so it must not pass the check."""
    assert "18.9%" not in ALLOWED_NUMBERS
    r = ranked_store({**ALL_PASS, 1: FAIL})
    o = check(Opener("B", "b.in", 1, "Agents are blocked on 18.9% of stores.", 7, []), r)
    assert any("18.9%" in p for p in o.problems)


# ---------- the file ----------


def test_write_openers_marks_failures_in_the_file(tmp_path):
    rs = [ranked_store({**ALL_PASS, 3: FAIL}, brand=f"B{i}") for i in range(3)]
    path = tmp_path / "openers.csv"
    n, bad = write_openers(rs, path, pages=3)
    assert n == 3 and bad == []
    rows = list(csv.DictReader(path.open(encoding="utf-8")))
    assert all(row["passes_rule_check"] == "yes" for row in rows)
    assert all(row["source"].startswith("https://generalmachines.ai") for row in rows)
    assert all(int(row["words"]) <= MAX_WORDS for row in rows)


def test_a_www_domain_is_written_bare_and_passes_the_link_rule():
    r = ranked_store({**ALL_PASS, 7: FAIL})
    r.summary.domain = "www.brand.example.in"
    o = build(r, pages=3)
    assert o is not None and o.ok, o.problems
    assert "www." not in o.text and "brand.example.in" in o.text


def test_the_opener_states_the_real_run_count():
    r = ranked_store({**ALL_PASS, 7: FAIL})
    assert "ran it twice" in build(r, pages=3, runs=2).text
    assert "ran it three times" in build(r, pages=3, runs=3).text
    assert build(r, pages=3, runs=2).ok


def test_a_plural_count_takes_a_plural_verb():
    r = ranked_store({**ALL_PASS, 4: FAIL}, reasons={4: "0 of 3 product pages pass"})
    o = build(r, pages=3)
    assert "3 of 3 product pages do not say" in o.text and o.ok, (o.text, o.problems)


def test_one_run_does_not_claim_an_hour_apart():
    r = ranked_store({**ALL_PASS, 7: FAIL})
    o = build(r, pages=3, runs=1)
    assert "We ran it once." in o.text and "hour apart" not in o.text

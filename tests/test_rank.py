"""Tests for the ranking in stage 6.

The weights are a judgement call, so these tests pin the behaviour that the judgement
implies: product facts outweigh a missing schema tag, a blocked store counts as failing
what it hid, a store we barely judged is not ranked at all, and why_on_list only ever
repeats numbers the checks themselves produced.
"""

from __future__ import annotations

import csv

from agentscan.models import BLOCKED, FAIL, PASS, SIGNAL, NO_SIGNAL, UNKNOWN, StoreRow
from agentscan.rank import (
    MIN_COVERAGE,
    failure_count,
    month_of,
    rank_points,
    rank_stores,
    rankable,
    write_top,
)
from agentscan.report import Agg, StoreSummary


def summary(finals: dict[int, str], *, brand="Brand", category="apparel",
            round_="Series A (Rs 10 Cr)", date="2026-05-09", reasons=None) -> StoreSummary:
    row = StoreRow(brand=brand, url=f"https://{brand.lower()}.example.in", category=category,
                   round=round_, round_date=date, source_url="https://example.com/article")
    s = StoreSummary(row=row, label=brand, domain="x.example.in", platform="Shopify")
    for cid, final in finals.items():
        s.aggs[cid] = Agg(check_id=cid, final=final, statuses=[final, final, final],
                          latest_reason=(reasons or {}).get(cid, ""), latest_evidence="")
    return s


ALL_PASS = {c: PASS for c in range(1, 8)}


# ---------- weights ----------


def test_product_facts_count_double():
    price_fails = summary({**ALL_PASS, 3: FAIL})
    schema_fails = summary({**ALL_PASS, 2: FAIL})
    assert rank_points(price_fails)[0] == 2
    assert rank_points(schema_fails)[0] == 1


def test_points_add_up_across_checks():
    s = summary({**ALL_PASS, 3: FAIL, 7: FAIL, 6: FAIL})  # 2 + 2 + 1
    points, failed = rank_points(s)
    assert points == 5
    assert failed == [3, 6, 7]


def test_a_blocked_store_counts_as_failing_what_it_hid():
    s = summary({**ALL_PASS, 4: BLOCKED})
    points, failed = rank_points(s)
    assert points == 2 and failed == [4]


def test_unknown_is_not_a_failure():
    s = summary({**ALL_PASS, 7: UNKNOWN})
    assert rank_points(s) == (0, [])


def test_the_phone_otp_signal_adds_one_point():
    without = summary({**ALL_PASS, 3: FAIL, 8: NO_SIGNAL})
    with_otp = summary({**ALL_PASS, 3: FAIL, 8: SIGNAL})
    assert rank_points(with_otp)[0] == rank_points(without)[0] + 1


# ---------- who gets ranked ----------


def test_a_store_with_thin_coverage_is_not_ranked():
    thin = summary({1: PASS, 2: PASS, 3: PASS, 4: UNKNOWN, 5: UNKNOWN, 6: UNKNOWN, 7: UNKNOWN})
    assert thin.score()[1] < MIN_COVERAGE
    assert not rankable(thin)
    assert rank_stores([thin]) == []


def test_a_blocked_store_is_ranked_even_with_thin_coverage():
    blocked = summary({1: BLOCKED, 2: UNKNOWN, 3: UNKNOWN, 4: UNKNOWN,
                       5: UNKNOWN, 6: UNKNOWN, 7: UNKNOWN})
    assert rankable(blocked)
    assert len(rank_stores([blocked])) == 1


def test_five_of_seven_is_enough():
    five = summary({1: PASS, 2: PASS, 3: PASS, 4: PASS, 5: FAIL, 6: UNKNOWN, 7: UNKNOWN})
    assert five.score()[1] == 5
    assert rankable(five)


# ---------- order ----------


def test_most_missed_comes_first():
    a = summary({**ALL_PASS, 2: FAIL}, brand="One")
    b = summary({**ALL_PASS, 3: FAIL, 7: FAIL}, brand="Two")
    assert [r.summary.row.brand for r in rank_stores([a, b])] == ["Two", "One"]


def test_ties_break_towards_the_most_recent_round():
    old = summary({**ALL_PASS, 3: FAIL}, brand="Old", date="2026-02-14")
    new = summary({**ALL_PASS, 3: FAIL}, brand="New", date="2026-11-28")
    assert [r.summary.row.brand for r in rank_stores([old, new])] == ["New", "Old"]
    assert [r.summary.row.brand for r in rank_stores([new, old])] == ["New", "Old"]


# ---------- why_on_list ----------


def test_why_on_list_uses_the_round_the_month_and_the_check():
    s = summary({**ALL_PASS, 3: FAIL}, category="menswear", round_="Series B (Rs 109 Cr)",
                date="2026-10-19", reasons={3: "price and currency in raw HTML: 1 of 3 product pages pass"})
    why = rank_stores([s])[0].why_on_list
    assert "Series B (Rs 109 Cr)" in why
    assert "October 2026" in why
    assert "2 of 3 product pages" in why
    assert "size and fit" in why


def test_why_on_list_names_the_listing_check_when_it_fails():
    s = summary({**ALL_PASS, 7: FAIL},
                reasons={7: "0 of 8 product cards show price and stock or sizes"})
    why = rank_stores([s])[0].why_on_list
    assert "Facts on the listing page" in why
    assert "8 of 8 product cards" in why


def test_why_on_list_says_so_when_the_store_blocked_us():
    s = summary({**ALL_PASS, 1: BLOCKED})
    assert "blocked our agent" in rank_stores([s])[0].why_on_list


def test_why_on_list_never_invents_a_page_count():
    """With no count in the reason, it must hedge rather than claim a number."""
    s = summary({**ALL_PASS, 6: FAIL}, reasons={6: "shipping: pass. returns: fail."})
    why = rank_stores([s])[0].why_on_list
    assert "every page we read (up to 3)" in why


def test_failure_count_reads_the_checks_own_numbers():
    assert failure_count("stock stated in raw HTML: 2 of 3 product pages pass", 3) == "1 of 3 product pages"
    assert failure_count("3 of 10 product cards show price", 10).startswith("7 of 10 product cards")
    assert failure_count("", 10) == "every page we read (up to 10)"


def test_month_of_handles_a_missing_date():
    assert month_of("") == "a round we could not date"
    assert month_of("2025-12-20") == "December 2025"


# ---------- the file ----------


def test_write_top_writes_the_named_columns(tmp_path):
    stores = [summary({**ALL_PASS, 3: FAIL}, brand=f"B{i}") for i in range(5)]
    path = tmp_path / "top20.csv"
    n = write_top(rank_stores(stores), path, top=3)
    assert n == 3
    rows = list(csv.DictReader(path.open(encoding="utf-8")))
    assert len(rows) == 3
    assert rows[0]["rank"] == "1"
    assert rows[0]["failed_checks"] == "3"
    assert rows[0]["coverage"] == "7/7"
    assert rows[0]["why_on_list"]
    assert rows[0]["url"].startswith("https://")


def test_a_mindcase_undisclosed_stage_reads_as_an_undisclosed_round():
    from agentscan.rank import why_on_list

    s = summary({**ALL_PASS, 7: FAIL}, round_="Undisclosed", date="2026-10")
    text = why_on_list(s, [7], pages=3)
    assert text.startswith("Raised an undisclosed round in October 2026.")
    assert "Raised Undisclosed" not in text

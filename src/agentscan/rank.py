"""Rank stores by how much a plain agent misses, and write the top 20.

One scoring function, on purpose. Every weight is here where it can be argued with.
"""

from __future__ import annotations

import csv
import re
from dataclasses import dataclass
from pathlib import Path

from .models import BLOCKED, FAIL, SCORED_CHECKS, SIGNAL
from .report import StoreSummary

# Product facts count double. CartTrace-100k's top failure is agents reading product facts,
# and their advice is to put size, stock and delivery on the search result, so a store that
# hides price, stock, variants or listing facts costs an agent more than a missing schema tag.
WEIGHTS = {1: 1, 2: 1, 3: 2, 4: 2, 5: 2, 6: 1, 7: 2}
OTP_BONUS = 1  # a phone-code checkout is one more wall for an agent, so it lifts the store
MIN_COVERAGE = 5  # of 7 scored checks, else we do not know enough to rank the store

SHOPPER_DECIDES = {
    "apparel": "size and fit", "menswear": "size and fit", "activewear": "size and fit",
    "ethnic wear": "size and fit", "indianwear": "size and fit", "streetwear": "size and fit",
    "footwear": "size", "shapewear": "size", "lingerie": "size",
    "jewellery": "size and metal", "watches": "size and strap",
    "beauty": "shade", "skincare": "skin type", "haircare": "hair type",
    "beauty and personal care": "shade", "mens personal care": "skin type",
    "fragrance": "size", "womens wellness": "size", "menstrual hygiene": "size",
    "pet care": "breed size", "pet food": "breed size",
    "kids food": "age", "kids food and snacks": "age",
}
DEFAULT_DECIDES = "size and price"


@dataclass
class Ranked:
    summary: StoreSummary
    points: int
    failed: list[int]
    why_on_list: str


def rank_points(summary: StoreSummary) -> tuple[int, list[int]]:
    """Weighted count of what a plain agent could not read. Blocked counts as failing what it hid."""
    points, failed = 0, []
    for cid in SCORED_CHECKS:
        agg = summary.aggs.get(cid)
        if agg is None:
            continue
        if agg.final in (FAIL, BLOCKED):
            points += WEIGHTS[cid]
            failed.append(cid)
    otp = summary.aggs.get(8)
    if otp is not None and otp.final == SIGNAL:
        points += OTP_BONUS
    return points, failed


def rankable(summary: StoreSummary) -> bool:
    """Rank a store only when we judged at least 5 of 7 checks, or the store blocked us."""
    _, evaluated, _ = summary.score()
    blocked = any(a.final == BLOCKED for a in summary.aggs.values())
    return evaluated >= MIN_COVERAGE or blocked


_MONTHS = ("January", "February", "March", "April", "May", "June",
           "July", "August", "September", "October", "November", "December")


def month_of(date_text: str) -> str:
    m = re.match(r"(\d{4})-(\d{2})", date_text or "")
    if not m:
        return "a round we could not date"
    return f"{_MONTHS[int(m.group(2)) - 1]} {m.group(1)}"


def why_on_list(summary: StoreSummary, failed: list[int], pages: int) -> str:
    """Built by rule, never written by hand or by a model, so every claim traces to a run."""
    row = summary.row
    # Mindcase writes "Undisclosed" as the stage when the round type is not public.
    stage = row.round if row.round and row.round.strip().lower() != "undisclosed" else "an undisclosed round"
    parts = [f"Raised {stage} in {month_of(row.round_date)}."]
    worst = next((c for c in (7, 3, 4, 5, 2, 6, 1) if c in failed), None)
    if worst is None:
        parts.append("No check failed in 2 of 3 runs.")
    else:
        agg = summary.aggs[worst]
        if agg.final == BLOCKED:
            parts.append(f"{CHECK_LABEL[worst]} is unknown because the store blocked our agent.")
        else:
            parts.append(f"{CHECK_LABEL[worst]} fails on {failure_count(agg.latest_reason, pages)}.")
    cat = (row.category or "").lower()
    parts.append(f"{row.category or 'These'} shoppers decide on {SHOPPER_DECIDES.get(cat, DEFAULT_DECIDES)}.")
    return " ".join(parts)


CHECK_LABEL = {1: "Getting in", 2: "Product schema", 3: "Price in raw HTML", 4: "Stock in raw HTML",
               5: "Variant availability", 6: "Shipping and returns", 7: "Facts on the listing page"}


def failure_count(reason: str, pages: int) -> str:
    """Turn a check's own reason into "<n> of <m> product pages".

    The checks already say how many pages or cards they judged, so we reuse their count
    instead of inventing one. "2 of 3 product pages pass" means it failed on 1 of 3.
    """
    reason = reason or ""
    m = re.search(r"(\d+)\s+of\s+(\d+)\s+product pages?\s+pass", reason)
    if m:
        judged, total = int(m.group(1)), int(m.group(2))
        return f"{total - judged} of {total} product pages"
    m = re.search(r"(\d+)\s+of\s+(\d+)\s+product cards", reason)
    if m:
        showed, total = int(m.group(1)), int(m.group(2))
        return f"{total - showed} of {total} product cards on the listing page"
    m = re.search(r"(\d+)\s+of\s+(\d+)\s+product pages", reason)
    if m:
        return f"{m.group(1)} of {m.group(2)} product pages"
    return f"every page we read (up to {pages})"


def rank_stores(summaries: list[StoreSummary], pages: int = 3) -> list[Ranked]:
    """Most missed first. Inside a tie, the most recent round first."""
    out = []
    for s in summaries:
        if not rankable(s):
            continue
        points, failed = rank_points(s)
        out.append(Ranked(summary=s, points=points, failed=failed,
                          why_on_list=why_on_list(s, failed, pages)))
    out.sort(key=lambda r: (-r.points, _newest_first(r.summary.row.round_date)))
    return out


def _newest_first(date_text: str) -> str:
    """A sort key that puts a later date first, so ties break towards the newest round."""
    digits = "".join(ch for ch in (date_text or "") if ch.isdigit()).ljust(8, "0")
    return "".join(chr(ord("9") - int(ch)) for ch in digits)


def write_top(ranked: list[Ranked], path: Path, top: int = 20) -> int:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["rank", "brand", "url", "category", "round", "round_date", "source_url",
                    "platform", "points", "failed_checks", "coverage", "why_on_list"])
        for i, r in enumerate(ranked[:top], 1):
            row, s = r.summary.row, r.summary
            _, evaluated, n = s.score()
            w.writerow([i, row.brand, row.url, row.category, row.round, row.round_date, row.source_url,
                        s.platform, r.points, " ".join(str(c) for c in r.failed),
                        f"{evaluated}/{n}", r.why_on_list])
    return min(top, len(ranked))

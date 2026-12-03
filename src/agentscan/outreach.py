"""Turn scan results into cold email drafts. Rules first, Claude rewrite optional. Nothing is ever sent.

Each draft uses only findings that held in 2 of 3 runs (the final result), names the page
it came from, and asks for one thing. With --polish, Claude rewrites the wording, and the rewrite
is used only if it adds no number, link or name (rules) and no claim (Jev). You read, edit and
send every draft yourself.
"""

from __future__ import annotations

import csv
from pathlib import Path
from urllib.parse import urlsplit

from .models import BLOCKED, FAIL, SIGNAL
from .report import StoreSummary

# Where agents fail most (CartTrace-100k): reading product facts, often from the listing alone.
# So the listing and product facts lead. Blocked comes last because it needs a different talk.
PRIORITY = (7, 5, 4, 3, 2, 6, 1, 8)
MAX_FINDINGS = 2
PRODUCT_FACTS = {2, 3, 4, 5, 7}


def _path(url: str) -> str:
    parts = urlsplit(url)
    return parts.path + (f"?{parts.query}" if parts.query else "") or "/"


def finding(s: StoreSummary, cid: int) -> str | None:
    """One plain sentence for a check whose final result is worth writing about, else None."""
    agg = s.aggs.get(cid)
    latest = s.latest.check(cid) if s.latest else None
    if agg is None or latest is None:
        return None
    final = agg.final
    if cid == 8:
        if final != SIGNAL:
            return None
        vendors = latest.info.get("vendors") or []
        what = " or ".join(vendors) if vendors else "a checkout widget"
        return (f"Your checkout looks like it uses {what}, which asks for a phone code before payment. "
                "An agent buying for someone cannot receive that code.")
    if final not in (FAIL, BLOCKED):
        return None
    if cid == 1:
        return "Your store turned away a declared AI shopping agent at the home page, so it saw nothing else."
    if cid == 2:
        return "Your product pages carry no schema.org Product data, so an agent has to guess name, price and stock from page text."
    if cid == 3:
        return "On your product pages the price sits only inside scripts. An agent that reads the page sees no price."
    if cid == 4:
        return "Your product pages do not say if an item is in stock, in the data or in words."
    if cid == 5:
        return "Your product pages list sizes, but the page does not say which ones are in stock. An agent can pick a sold-out size."
    if cid == 6:
        return "An agent could not find a return window in days, or a shipping cost or delivery time, written as text."
    if cid == 7:
        where = _path(s.latest.listing_url) if s.latest.listing_url else "your listing page"
        n, k = latest.pages_checked or 0, latest.pages_passed or 0
        text = f"On {where}, {k} of {n} product cards say if the item is in stock or which sizes there are."
        if "behind a button" in latest.reason:
            text += " The sizes sit behind a 'Select Size' button, which an agent reading the page never presses."
        return text
    return None


def draft(s: StoreSummary) -> dict[str, str] | None:
    found = [(cid, text) for cid in PRIORITY if (text := finding(s, cid))][:MAX_FINDINGS]
    if not found:
        return None
    domain = s.domain or urlsplit(s.row.url).netloc
    lines = [
        "Hi {first_name},",
        "",
        f"I pointed a plain AI shopping agent (no browser, like most agents today) at {domain}, three times, at least an hour apart.",
        "",
        *[f"- {text}" for _, text in found],
        "",
    ]
    if any(cid in PRODUCT_FACTS for cid, _ in found):
        lines += ["In 101,416 agent shopping journeys (CartTrace-100k), the most common failure was reading "
                  "product facts. Paying almost never failed.", ""]
    ucp = s.aggs.get(9)
    if ucp is not None and ucp.final == SIGNAL:
        lines += ["You already publish a UCP profile, so agents can reach your checkout. The gap is what they can read first.", ""]
    lines += [f"Want the full report for {domain}, with the exact pages and fixes? It is free.", "", "{sender}"]
    evidence = []
    for cid, _ in found:
        ev = s.latest.check(cid).evidence
        if ev:
            evidence.append(f"check {cid}: {ev[0].flat()}")
    return {
        "brand": s.row.brand,
        "domain": domain,
        "subject": f"{s.row.brand}: what an AI shopping agent cannot see",
        "body": "\n".join(lines),
        "checks": " ".join(str(cid) for cid, _ in found),
        "evidence": " || ".join(evidence),
    }


def facts(d: dict[str, str]) -> str:
    """The findings of a draft, the only claims a rewrite may make."""
    return "\n".join(line for line in d["body"].splitlines() if line.startswith("- "))


def polish_draft(d: dict[str, str], client=None, jev=None) -> dict[str, str]:
    """Try a Claude rewrite. Keep it only if the rules pass and Jev finds no added claim."""
    from . import llm
    from .jev import GUARD_MAX_P, GUARD_Q

    import anthropic

    from .jev import JevError

    try:
        new = llm.polish(d["body"], client=client)
    except anthropic.AuthenticationError:
        raise
    except anthropic.APIError as e:
        return {**d, "polished": f"no: Claude error, {type(e).__name__}"}
    if new is None:
        return {**d, "polished": "no: Claude returned nothing"}
    problems = llm.check_polish(d["body"], new)
    if problems:
        return {**d, "polished": "no: " + "; ".join(problems)}
    if jev is None:
        return {**d, "polished": "no: TYPESAFE_API_KEY not set, so the meaning was not checked"}
    try:
        p = jev.yes(f"FACTS:\n{facts(d)}\n\nDRAFT:\n{new}", "adds_claim", GUARD_Q)
    except JevError as e:
        return {**d, "polished": f"no: Jev error, {str(e)[:80]}"}
    if p > GUARD_MAX_P:
        return {**d, "polished": f"no: Jev says it may add a claim (p={p:.2f})"}
    return {**d, "body": new, "rule_body": d["body"], "polished": f"yes (Jev p={p:.2f})"}


def write_drafts(summaries: list[StoreSummary], csv_path: Path, md_path: Path,
                 polish: bool = False, client=None, jev=None) -> tuple[int, list[str]]:
    """Write drafts. Returns (number written, brands with nothing to write about)."""
    drafts, skipped = [], []
    for s in summaries:
        d = draft(s)
        if d is None:
            skipped.append(s.row.brand)
        else:
            drafts.append(polish_draft(d, client=client, jev=jev) if polish else d)
    csv_path.parent.mkdir(parents=True, exist_ok=True)
    with csv_path.open("w", encoding="utf-8-sig", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=["brand", "domain", "subject", "body", "checks", "evidence", "polished",
                                            "rule_body", "first_name", "send"])
        w.writeheader()
        for d in drafts:
            w.writerow({"polished": "", "rule_body": "", **d, "first_name": "", "send": ""})
    md = ["# Outreach drafts", "", "Rule-based, from results that held in 2 of 3 runs. Nothing is sent. "
          "Check each claim against the evidence before you use it.", ""]
    for d in drafts:
        md += [f"## {d['brand']}", "", f"Subject: {d['subject']}", "", d["body"], "", f"Evidence: {d['evidence']}", ""]
        if d.get("polished"):
            md += [f"Rewritten by Claude: {d['polished']}", ""]
    if skipped:
        md += ["No draft (nothing failed in 2 of 3 runs): " + ", ".join(skipped), ""]
    md_path.write_text("\n".join(md), encoding="utf-8")
    return len(drafts), skipped

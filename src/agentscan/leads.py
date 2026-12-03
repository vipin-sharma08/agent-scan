"""Build the store list from funding articles you saved as text files.

Nothing is fetched here. You save each article as a .txt file on your laptop
(data/private/articles/), then:
  Jev decides if the article is a lead (an Indian D2C brand that raised money), with a probability.
  Claude Haiku pulls brand, site, round, amount and date as typed JSON.
Rows without a website still go in the file, so you can fill the site by hand before a scan.
"""

from __future__ import annotations

import csv
from pathlib import Path

from . import llm
from .jev import LEAD_MIN_P, LEAD_Q, Jev

FIELDS = ["brand", "url", "category", "round", "amount", "date", "jev_lead_p", "source"]


def _url(site: str) -> str:
    site = site.strip().rstrip("/")
    if not site:
        return ""
    return site if site.startswith("http") else f"https://{site}"


def build_leads(articles: list[Path], jev: Jev | None, client=None) -> tuple[list[dict], list[str]]:
    """Returns (lead rows, notes on articles left out)."""
    rows, notes = [], []
    for path in articles:
        text = path.read_text(encoding="utf-8", errors="replace")
        p = None
        if jev is not None:
            p = jev.yes(text, "is_lead", LEAD_Q)
            if p < LEAD_MIN_P:
                notes.append(f"{path.name}: not a D2C funding story (Jev p={p:.2f})")
                continue
        facts = llm.extract_funding(text, client=client)
        if facts is None or not facts.brand.strip():
            notes.append(f"{path.name}: Claude found no brand")
            continue
        rows.append({
            "brand": facts.brand.strip(), "url": _url(facts.website), "category": facts.category,
            "round": facts.round, "amount": facts.amount, "date": facts.date,
            "jev_lead_p": "" if p is None else f"{p:.2f}", "source": path.name,
        })
    return rows, notes


def write_leads(rows: list[dict], out: Path) -> None:
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", encoding="utf-8-sig", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=FIELDS)
        w.writeheader()
        w.writerows(rows)

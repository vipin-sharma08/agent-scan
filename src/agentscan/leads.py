"""Build the store list from funding articles you saved as text files.

Nothing is fetched here. You save each article as a .txt file on your laptop
(data/private/articles/). If the first line is the article's link, it is kept as source_url.
  Jev decides if the article is a lead (an Indian D2C brand that raised money), with a probability.
  Claude Haiku pulls brand, site, round, amount and date as typed JSON.
The output has the same columns as data/pilot.csv, so rows can be copied straight across.
Rows without a website still go in the file, so you can fill the site by hand before a scan.
"""

from __future__ import annotations

import csv
import re
from pathlib import Path

from . import llm
from .jev import LEAD_MIN_P, LEAD_Q, Jev, JevError

FIELDS = ["brand", "url", "category", "round", "round_date", "source_url", "amount", "jev_lead_p", "sources"]


def _url(site: str) -> str:
    site = site.strip().rstrip("/")
    if not site:
        return ""
    return site if site.startswith("http") else f"https://{site}"


def _key(brand: str) -> str:
    return re.sub(r"[^a-z0-9]", "", brand.lower())


def _read(path: Path) -> tuple[str, str]:
    """(article text, link from the first line if there is one)."""
    text = path.read_text(encoding="utf-8", errors="replace")
    first, _, rest = text.partition("\n")
    if re.match(r"https?://\S+$", first.strip()):
        return rest, first.strip()
    return text, ""


def build_leads(articles: list[Path], jev: Jev | None, client=None) -> tuple[list[dict], list[str]]:
    """Returns (lead rows, notes on articles left out or merged). One API failure skips one article."""
    import anthropic

    rows: dict[str, dict] = {}
    notes = []
    for path in articles:
        text, link = _read(path)
        p = None
        try:
            if jev is not None:
                p = jev.yes(text, "is_lead", LEAD_Q)
                if p < LEAD_MIN_P:
                    notes.append(f"{path.name}: not a D2C funding story (Jev p={p:.2f})")
                    continue
            facts = llm.extract_funding(text, client=client)
        except anthropic.AuthenticationError:
            raise  # every article would fail the same way: stop now
        except (JevError, anthropic.APIError) as e:
            notes.append(f"{path.name}: skipped, {type(e).__name__}: {str(e)[:120]}")
            continue
        if facts is None or not facts.brand.strip():
            notes.append(f"{path.name}: Claude found no brand")
            continue
        key = _key(facts.brand)
        if key in rows:  # several outlets report the same round
            row = rows[key]
            row["sources"] += f" {path.name}"
            for field, value in (("url", _url(facts.website)), ("round", facts.round), ("amount", facts.amount),
                                 ("round_date", facts.date), ("category", facts.category), ("source_url", link)):
                if not row[field] and value:
                    row[field] = value
            notes.append(f"{path.name}: same brand as an earlier article, merged")
            continue
        rows[key] = {
            "brand": facts.brand.strip(), "url": _url(facts.website), "category": facts.category,
            "round": facts.round, "round_date": facts.date, "source_url": link, "amount": facts.amount,
            "jev_lead_p": "" if p is None else f"{p:.2f}", "sources": path.name,
        }
    return list(rows.values()), notes


def write_leads(rows: list[dict], out: Path) -> None:
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", encoding="utf-8-sig", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=FIELDS)
        w.writeheader()
        w.writerows(rows)

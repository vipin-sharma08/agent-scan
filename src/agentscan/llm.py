"""Claude, for the two jobs that need written language.

1. extract_funding: Claude Haiku 5.5 pulls brand, site, round, amount and date out of a funding
   article, as typed JSON (structured outputs). Cheap and fast, runs once per article.
2. polish: Claude Sonnet 5.5 rewrites a rule-based draft so it reads like a person wrote it.
   The rewrite must keep every fact and add none; check_polish enforces that with rules,
   and Jev checks the meaning. If anything fails, the rule draft is kept.

Credentials: `ant auth login` or ANTHROPIC_API_KEY on your laptop. Nothing here runs in tests
against the real API: tests pass a fake client.
"""

from __future__ import annotations

import re

from pydantic import BaseModel, Field

from . import config


class Funding(BaseModel):
    brand: str = Field(description="Brand name as the article writes it")
    website: str = Field(description="The brand's own store domain if the article gives it, else empty")
    category: str = Field(description="What the brand sells, 1 to 3 words, e.g. apparel, skincare, snacks")
    round: str = Field(description="Round name, e.g. Seed, Pre-Series A, Series A. Empty if not stated")
    amount: str = Field(description="Amount with currency exactly as stated, e.g. Rs 25 crore or $3 million")
    date: str = Field(description="Date of the announcement as YYYY-MM-DD if stated, else empty")


EXTRACT_SYSTEM = ("You read Indian startup funding news. Extract facts only as the article states them. "
                  "Never guess a website or an amount: leave the field empty when the article does not say.")

POLISH_SYSTEM = (
    "You edit short cold emails to online store founders. Rewrite the draft so it reads like one person "
    "wrote it to another: plain words, short sentences, no hype, no em dashes. Keep every finding and keep "
    "its meaning exactly. Do not add any fact, number, name, link, cause or promise. Keep the placeholders "
    "{first_name} and {sender} as they are. End with exactly one question, the same ask as the draft. "
    "Return only the email body."
)


def _client(client=None):
    if client is not None:
        return client
    import anthropic

    return anthropic.Anthropic()


def extract_funding(article: str, client=None) -> Funding | None:
    """Typed funding facts from one article, or None if Claude declined."""
    resp = _client(client).messages.parse(
        model=config.MODEL_EXTRACT,
        max_tokens=1024,
        output_config={"effort": "low"},
        system=EXTRACT_SYSTEM,
        messages=[{"role": "user", "content": f"<article>\n{article}\n</article>"}],
        output_format=Funding,
    )
    if resp.stop_reason == "refusal":
        return None
    return resp.parsed_output


def polish(body: str, client=None) -> str | None:
    """Sonnet rewrite of a draft body. None if Claude declined or returned nothing."""
    resp = _client(client).beta.messages.create(
        model=config.MODEL_DRAFT,
        max_tokens=2048,
        output_config={"effort": "low"},
        betas=["server-side-fallback-2026-07-01"],
        fallbacks="default",
        system=POLISH_SYSTEM,
        messages=[{"role": "user", "content": f"<draft>\n{body}\n</draft>"}],
    )
    if resp.stop_reason != "end_turn":
        return None
    text = "".join(b.text for b in resp.content if b.type == "text").strip()
    return text or None


# ---------- rules a rewrite must pass ----------

_NUM = re.compile(r"\d[\d,.]*")
_LINK = re.compile(r"(?:https?://|www\.)\S+|\b[\w-]+\.(?:com|in|co|io|ai|store|shop)\b", re.I)
_CAPS = re.compile(r"\b[A-Z][a-zA-Z]+[A-Z][a-zA-Z]*\b")  # vendor-style names: GoKwik, CartTrace


def check_polish(original: str, new: str) -> list[str]:
    """Reasons the rewrite is not safe to use. Empty list means it passed."""
    problems = []
    for what, rx in (("number", _NUM), ("link or domain", _LINK), ("name", _CAPS)):
        added = set(rx.findall(new)) - set(rx.findall(original))
        if added:
            problems.append(f"adds {what}: {', '.join(sorted(added))}")
    if "\u2014" in new:
        problems.append("has an em dash")
    if new.count("?") != 1:
        problems.append(f"has {new.count('?')} questions, needs exactly 1")
    for ph in ("{first_name}", "{sender}"):
        if ph not in new:
            problems.append(f"drops {ph}")
    if len(new.split()) > len(original.split()) * 1.2:
        problems.append("is more than 20% longer")
    return problems

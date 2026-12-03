"""Jev (TypeSafe AI): typed yes/no and choice decisions with a probability.

Jev does not write text. It answers questions about a piece of text and says how sure it is.
We use it where a decision gates a next step: is this article a lead, and does a rewritten
draft claim anything the scan did not find. The key comes from TYPESAFE_API_KEY. Never commit it.
"""

from __future__ import annotations

import os
from dataclasses import dataclass

import httpx

URL = "https://api.typesafe.ai/v1/systemone"
MODEL = "jev-latest"


class JevError(RuntimeError):
    pass


@dataclass
class Jev:
    key: str
    client: httpx.Client

    @classmethod
    def from_env(cls, client: httpx.Client | None = None) -> "Jev | None":
        """None when no key is set, so callers can skip Jev and say so."""
        key = os.environ.get("TYPESAFE_API_KEY", "").strip()
        if not key:
            return None
        return cls(key, client or httpx.Client(timeout=30.0))

    def ask(self, state: str, questions: dict[str, dict]) -> dict[str, dict]:
        """Send one state and named questions. Returns the raw answers by name."""
        try:
            r = self.client.post(URL, headers={"Authorization": f"Bearer {self.key}"},
                                 json={"model": MODEL, "state": state, "questions": questions})
        except httpx.HTTPError as e:
            raise JevError(f"Jev request failed: {e}") from e
        if r.status_code != 200:
            raise JevError(f"Jev HTTP {r.status_code}: {r.text[:200]}")
        answers = r.json().get("answers") or {}
        missing = set(questions) - set(answers)
        if missing:
            raise JevError(f"Jev gave no answer for: {', '.join(sorted(missing))}")
        return answers

    def yes(self, state: str, name: str, instructions: str) -> float:
        """Probability (0 to 1) that the answer is yes."""
        a = self.ask(state, {name: {"type": "noul", "instructions": instructions}})[name]
        return float(a["noul"])


# ---------- the questions we ask ----------

LEAD_Q = ("Does this article report that an Indian consumer brand which sells its own products online "
          "(a D2C brand with its own web store) raised a funding round? Answer no for B2B companies, "
          "marketplaces, apps without a store, and brands outside India.")

GUARD_Q = ("The state has two parts: FACTS and DRAFT. Does the DRAFT state anything about the store that "
           "is not in the FACTS, such as a new problem, a number, a cause, a result or a promise? "
           "Greetings, the research line and the one question asked at the end do not count.")

LEAD_MIN_P = 0.6  # keep an article as a lead at or above this
GUARD_MAX_P = 0.2  # a rewritten draft is used only if the chance it adds a claim is at or below this

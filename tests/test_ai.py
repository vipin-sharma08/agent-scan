"""Claude and Jev, with fake clients. No test calls a real API."""

from __future__ import annotations

import json
from types import SimpleNamespace

import httpx
import pytest

from agentscan import config, llm
from agentscan.jev import Jev, JevError
from agentscan.leads import build_leads
from agentscan.outreach import polish_draft

RULE_BODY = (
    "Hi {first_name},\n\nI pointed a plain AI shopping agent at store_a.example, three times.\n\n"
    "- On your product pages the price sits only inside scripts. An agent that reads the page sees no price.\n\n"
    "In 101,416 agent shopping journeys (CartTrace-100k), the most common failure was reading product facts.\n\n"
    "Want the full report for store_a.example? It is free.\n\n{sender}"
)
GOOD_REWRITE = (
    "Hi {first_name},\n\nI ran a plain AI shopping agent on store_a.example three times.\n\n"
    "- Your product pages keep the price inside scripts, so an agent reading the page sees no price.\n\n"
    "Across 101,416 agent journeys (CartTrace-100k), reading product facts failed most often.\n\n"
    "Shall I send the full report for store_a.example? It is free.\n\n{sender}"
)
DRAFT = {"brand": "store_a", "domain": "store_a.example", "subject": "s", "body": RULE_BODY, "checks": "3", "evidence": "e"}


class FakeClaude:
    def __init__(self, parsed=None, text=None, stop="end_turn"):
        self.calls = []
        self.messages = SimpleNamespace(parse=self._parse)
        self.beta = SimpleNamespace(messages=SimpleNamespace(create=self._create))
        self.parsed, self.text, self.stop = parsed, text, stop

    def _parse(self, **kw):
        self.calls.append(kw)
        return SimpleNamespace(stop_reason=self.stop, parsed_output=self.parsed)

    def _create(self, **kw):
        self.calls.append(kw)
        return SimpleNamespace(stop_reason=self.stop, content=[SimpleNamespace(type="text", text=self.text or "")])


def fake_jev(p: float | dict, status: int = 200) -> tuple[Jev, list]:
    seen = []

    def handler(req: httpx.Request) -> httpx.Response:
        body = json.loads(req.content)
        seen.append((req, body))
        if status != 200:
            return httpx.Response(status, json={"detail": [{"msg": "bad"}]})
        probs = p if isinstance(p, dict) else {}
        answers = {name: {"type": "noul", "noul": probs.get(name, p)} for name in body["questions"]}
        return httpx.Response(200, json={"model": "jev-latest", "answers": answers,
                                         "usage": {"input_tokens": 10, "output_tokens": 1}})

    return Jev("test-key", httpx.Client(transport=httpx.MockTransport(handler))), seen


# ---------- Jev ----------


def test_jev_request_shape():
    jev, seen = fake_jev(0.83)
    assert jev.yes("some text", "is_lead", "Is it?") == pytest.approx(0.83)
    req, body = seen[0]
    assert str(req.url) == "https://api.typesafe.ai/v1/systemone"
    assert req.headers["authorization"] == "Bearer test-key"
    assert body == {"model": "jev-latest", "state": "some text",
                    "questions": {"is_lead": {"type": "noul", "instructions": "Is it?"}}}


def test_jev_errors_are_clear():
    jev, _ = fake_jev(0.5, status=422)
    with pytest.raises(JevError, match="HTTP 422"):
        jev.yes("x", "q", "?")


def test_jev_needs_a_key(monkeypatch):
    monkeypatch.delenv("TYPESAFE_API_KEY", raising=False)
    assert Jev.from_env() is None
    monkeypatch.setenv("TYPESAFE_API_KEY", "k")
    assert Jev.from_env() is not None


# ---------- Claude: funding extraction ----------


def test_extract_uses_haiku_and_typed_output():
    facts = llm.Funding(brand="Brand X", website="brandx.example", category="apparel", round="Seed",
                        amount="Rs 12 crore", date="2026-11-20")
    claude = FakeClaude(parsed=facts)
    assert llm.extract_funding("article", client=claude) == facts
    kw = claude.calls[0]
    assert kw["model"] == config.MODEL_EXTRACT == "claude-haiku-5-5"
    assert kw["output_format"] is llm.Funding
    assert "<article>" in kw["messages"][0]["content"]


def test_extract_refusal_is_none():
    assert llm.extract_funding("x", client=FakeClaude(stop="refusal")) is None


def test_leads_keep_only_what_jev_calls_a_lead(tmp_path):
    a, b = tmp_path / "a.txt", tmp_path / "b.txt"
    a.write_text("Brand X, a D2C apparel brand, raised Rs 12 crore", encoding="utf-8")
    b.write_text("A B2B logistics firm raised money", encoding="utf-8")
    facts = llm.Funding(brand="Brand X", website="brandx.example", category="apparel", round="Seed",
                        amount="Rs 12 crore", date="2026-11-20")

    probs = iter([0.9, 0.1])

    def handler(req):
        return httpx.Response(200, json={"answers": {"is_lead": {"type": "noul", "noul": next(probs)}}})

    jev = Jev("k", httpx.Client(transport=httpx.MockTransport(handler)))
    claude = FakeClaude(parsed=facts)
    rows, notes = build_leads([a, b], jev, client=claude)
    assert [r["brand"] for r in rows] == ["Brand X"]
    assert rows[0]["url"] == "https://brandx.example" and rows[0]["jev_lead_p"] == "0.90"
    assert len(claude.calls) == 1  # Claude never reads the article Jev turned down
    assert "b.txt: not a D2C funding story" in notes[0]


# ---------- Claude: draft rewrite, guarded by rules and Jev ----------


def test_polish_uses_sonnet_with_refusal_fallback():
    claude = FakeClaude(text=GOOD_REWRITE)
    assert llm.polish(RULE_BODY, client=claude) == GOOD_REWRITE
    kw = claude.calls[0]
    assert kw["model"] == config.MODEL_DRAFT == "claude-sonnet-5-5"
    assert kw["fallbacks"] == "default" and "server-side-fallback-2026-07-01" in kw["betas"]
    assert "temperature" not in kw and "thinking" not in kw


def test_good_rewrite_passes_the_rules():
    assert llm.check_polish(RULE_BODY, GOOD_REWRITE) == []


@pytest.mark.parametrize("bad,why", [
    (GOOD_REWRITE.replace("three times", "three times on 4 December"), "adds number"),
    (GOOD_REWRITE.replace("sees no price.", "sees no price. See https://fix.example"), "link"),
    (GOOD_REWRITE.replace("sees no price.", "sees no price, unlike ShopFlo stores."), "adds name"),
    (GOOD_REWRITE.replace("It is free.", "It is free. Got 10 minutes?"), "adds number"),
    (GOOD_REWRITE.replace("? It is free.", ". It is free."), "0 questions"),
    (GOOD_REWRITE.replace("{sender}", "Vipin"), "drops {sender}"),
    (GOOD_REWRITE.replace("three times.", "three times \u2014 no luck."), "em dash"),
    (GOOD_REWRITE + "\n\n" + "More words. " * 30, "longer"),
])
def test_bad_rewrites_are_caught(bad, why):
    assert any(why in p for p in llm.check_polish(RULE_BODY, bad))


def test_polish_draft_uses_rewrite_only_when_jev_agrees():
    jev, seen = fake_jev(0.05)
    out = polish_draft(DRAFT, client=FakeClaude(text=GOOD_REWRITE), jev=jev)
    assert out["body"] == GOOD_REWRITE and out["rule_body"] == RULE_BODY and out["polished"].startswith("yes")
    state = seen[0][1]["state"]
    assert state.startswith("FACTS:\n- On your product pages") and "DRAFT:" in state

    jev, _ = fake_jev(0.7)
    out = polish_draft(DRAFT, client=FakeClaude(text=GOOD_REWRITE), jev=jev)
    assert out["body"] == RULE_BODY and "may add a claim" in out["polished"]


def test_polish_draft_keeps_rule_draft_without_jev_or_on_bad_rewrite():
    out = polish_draft(DRAFT, client=FakeClaude(text=GOOD_REWRITE), jev=None)
    assert out["body"] == RULE_BODY and "TYPESAFE_API_KEY" in out["polished"]
    jev, seen = fake_jev(0.0)
    out = polish_draft(DRAFT, client=FakeClaude(text=GOOD_REWRITE.replace("three", "3")), jev=jev)
    assert out["body"] == RULE_BODY and "adds number" in out["polished"]
    assert seen == []  # Jev is not asked when the rules already said no
    out = polish_draft(DRAFT, client=FakeClaude(stop="refusal"), jev=jev)
    assert out["body"] == RULE_BODY and "returned nothing" in out["polished"]


# ---------- leads: merging, links, failures ----------


def _facts(**kw):
    base = dict(brand="Brand X", website="", category="apparel", round="Seed", amount="", date="")
    return llm.Funding(**{**base, **kw})


class SeqClaude(FakeClaude):
    def __init__(self, results):
        super().__init__()
        self.results = list(results)

    def _parse(self, **kw):
        self.calls.append(kw)
        r = self.results.pop(0)
        if isinstance(r, Exception):
            raise r
        return SimpleNamespace(stop_reason="end_turn", parsed_output=r)


def test_leads_merge_the_same_round_and_keep_the_link(tmp_path):
    a, b = tmp_path / "a.txt", tmp_path / "b.txt"
    a.write_text("https://news.example/brand-x-seed\nBrand X raised a seed round", encoding="utf-8")
    b.write_text("Brand-X, the apparel label, raised Rs 12 crore. brandx.example", encoding="utf-8")
    claude = SeqClaude([_facts(), _facts(brand="Brand-X", website="brandx.example", amount="Rs 12 crore")])
    rows, notes = build_leads([a, b], None, client=claude)
    assert len(rows) == 1
    r = rows[0]
    assert r["source_url"] == "https://news.example/brand-x-seed"
    assert r["url"] == "https://brandx.example" and r["amount"] == "Rs 12 crore" and r["sources"] == "a.txt b.txt"
    assert "https://" not in claude.calls[0]["messages"][0]["content"]  # the link line is not sent as article text
    assert "merged" in notes[0]


def test_one_api_failure_skips_one_article(tmp_path):
    import anthropic

    a, b = tmp_path / "a.txt", tmp_path / "b.txt"
    a.write_text("x", encoding="utf-8")
    b.write_text("y", encoding="utf-8")
    err = anthropic.APIConnectionError(request=httpx.Request("POST", "https://api.anthropic.com/v1/messages"))
    rows, notes = build_leads([a, b], None, client=SeqClaude([err, _facts(brand="Brand Y")]))
    assert [r["brand"] for r in rows] == ["Brand Y"]
    assert "a.txt: skipped, APIConnectionError" in notes[0]


def test_jev_failure_keeps_the_rule_draft():
    jev, _ = fake_jev(0.0, status=500)
    out = polish_draft(DRAFT, client=FakeClaude(text=GOOD_REWRITE), jev=jev)
    assert out["body"] == RULE_BODY and "Jev error" in out["polished"]


def test_leads_columns_load_as_a_pilot_list(tmp_path):
    from agentscan.leads import write_leads
    from agentscan.runs import load_rows

    (tmp_path / "a.txt").write_text("x", encoding="utf-8")
    rows, _ = build_leads([tmp_path / "a.txt"], None, client=SeqClaude([_facts(website="brandx.example", date="2026-11-20")]))
    write_leads(rows, tmp_path / "leads.csv")
    loaded = load_rows(tmp_path / "leads.csv")
    assert loaded[0].url == "https://brandx.example" and loaded[0].round_date == "2026-11-20"

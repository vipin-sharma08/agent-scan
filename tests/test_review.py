"""Tests for the changes from the 2026-12-03 review: check 9 (UCP profile) and outreach drafts."""

from __future__ import annotations

import json

import pytest
from typer.testing import CliRunner

from agentscan.checks import run_checks
from agentscan.cli import app
from agentscan.models import NO_SIGNAL, SIGNAL, UNKNOWN, Resp, StoreRow
from agentscan.scan import scan_store
from agentscan.snapshot_io import load_snapshot, save_snapshot

from conftest import BASE, SHOPIFY_ROBOTS, page, snapshot

UCP_PROFILE = {
    "ucp": {
        "version": "2026-08-25",
        "services": {"dev.ucp.shopping": [
            {"version": "2026-08-25", "transport": "rest", "endpoint": BASE + "/ucp/v1"},
            {"version": "2026-08-25", "transport": "mcp", "endpoint": BASE + "/ucp/mcp"},
        ]},
        "capabilities": {"dev.ucp.shopping.checkout": [{"version": "2026-08-25"}],
                         "dev.ucp.shopping.fulfillment": [{"version": "2026-08-25"}]},
    }
}


def ucp(body: str, status: int = 200, ctype: str = "application/json") -> Resp:
    return Resp(url=BASE + "/.well-known/ucp", final_url=BASE + "/.well-known/ucp", status=status, text=body,
                content_type=ctype)


# ---------- check 9 ----------


def test_ucp_profile_is_a_signal():
    r = run_checks(snapshot(ucp=ucp(json.dumps(UCP_PROFILE))))[8]
    assert r.status == SIGNAL
    assert "mcp, rest" in r.reason and "checkout offered" in r.reason
    assert r.info["transports"] == ["mcp", "rest"]


def test_older_list_style_capabilities():
    old = {"ucp": {"version": "2026-01-11", "capabilities": [{"name": "dev.ucp.shopping.checkout"}]}}
    r = run_checks(snapshot(ucp=ucp(json.dumps(old))))[8]
    assert r.status == SIGNAL and "checkout offered" in r.reason


@pytest.mark.parametrize("resp", [
    ucp("not found", status=404, ctype="text/html"),
    ucp("<html><body>" + "home page " * 80 + "</body></html>", ctype="text/html"),  # sites that answer every path
    ucp(json.dumps({"something": "else"})),
])
def test_no_ucp_profile(resp):
    assert run_checks(snapshot(ucp=resp))[8].status == NO_SIGNAL


def test_ucp_not_read_is_unknown():
    assert run_checks(snapshot())[8].status == UNKNOWN  # never requested
    skipped = Resp(url=BASE + "/.well-known/ucp", skipped="robots.txt disallows agentscan")
    assert run_checks(snapshot(ucp=skipped))[8].status == UNKNOWN
    limited = ucp('{"errors": []}', status=429)
    limited.block_reason = "HTTP 429 too many requests"
    assert run_checks(snapshot(ucp=limited))[8].status == UNKNOWN


def test_scan_asks_for_ucp_once_and_fixture_keeps_it(tmp_path):
    from test_checks import _fake_shopify

    fetcher = _fake_shopify()
    fetcher.pages[BASE + "/.well-known/ucp"] = ucp(json.dumps(UCP_PROFILE))
    scan, snap = scan_store(fetcher, StoreRow(brand="store_x", url=BASE), "run1")
    assert fetcher.asked.count(BASE + "/.well-known/ucp") == 1
    assert scan.check(9).status == SIGNAL
    save_snapshot(snap, tmp_path / "s")
    loaded, expected = load_snapshot(tmp_path / "s")
    assert expected["9"] == SIGNAL and loaded.ucp is not None


# ---------- drafts ----------


def test_drafts_use_only_findings_that_held(tmp_path):
    from test_pipeline import _save_three_runs

    csv_path = tmp_path / "pilot.csv"
    csv_path.write_text("brand,url\nstore_a,https://store_a.example\nstore_b,https://store_b.example\n"
                        "store_c,https://store_c.example\n", encoding="utf-8")
    out = tmp_path / "out"
    runner = CliRunner()
    res = runner.invoke(app, ["drafts", str(csv_path), "--out", str(out)])
    assert res.exit_code == 1 and "0 of 3 runs" in res.output  # no runs yet: refuse

    _save_three_runs(out)
    res = runner.invoke(app, ["drafts", str(csv_path), "--out", str(out)])
    assert res.exit_code == 0, res.output
    assert "Nothing was sent" in res.output
    md = (out / "pilot_drafts.md").read_text(encoding="utf-8")
    a = md.split("## store_a", 1)[1].split("## store_b", 1)[0]
    b = md.split("## store_b", 1)[1].split("No draft", 1)[0]
    assert "price sits only inside scripts" in a  # failed in 2 of 3 runs
    assert "CartTrace-100k" in a  # a product fact, so the research line is there
    assert "uses GoKwik, which asks for a phone code" in b  # check 8 signal held
    assert "return window" not in b  # check 6 failed in only 1 of 3 runs: not claimed
    assert "No draft (nothing failed in 2 of 3 runs): store_c" in md
    for body in (a, b):
        assert body.count("?") == 1  # one ask
    assert "\u2014" not in md  # no em dashes


def test_listing_finding_names_the_page_and_the_button():
    from agentscan.models import FAIL, CheckResult, Evidence, StoreScan
    from agentscan.outreach import finding
    from agentscan.report import summarise

    checks = [CheckResult(c, "k", "n", "pass", "ok", [Evidence("u", 200, "e")]) for c in range(1, 10)]
    checks[6] = CheckResult(7, "listing_facts", "Listing", FAIL,
                            "0 of 8 product cards show price and stock or sizes in the raw HTML (8 show a price, "
                            "0 show stock or sizes). On 8 cards the sizes sit behind a button such as 'Select Size'.",
                            [Evidence("https://s.example/collections/all", 200, "MISSING")], pages_passed=0, pages_checked=8)
    scans = [StoreScan("store_a", "s.example", f"r{i}", "Shopify", "2026-12-03T10:00:00+00:00", 30, 9, checks,
                       listing_url="https://s.example/collections/all") for i in (1, 2, 3)]
    s = summarise([StoreRow("store_a", "https://s.example")], [{"run_id": f"r{i}", "stores": [scans[i - 1]]} for i in (1, 2, 3)])[0]
    text = finding(s, 7)
    assert text.startswith("On /collections/all, 0 of 8 product cards")
    assert "Select Size" in text

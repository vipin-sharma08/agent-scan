"""The store list is checked before a scan spends an hour on it."""

from __future__ import annotations

from typer.testing import CliRunner

from agentscan.cli import app
from agentscan.models import StoreRow
from agentscan.runs import check_rows


def test_good_list_has_no_problems():
    rows = [StoreRow("store_a", "https://store-a.example"), StoreRow("store_b", "https://www.store-b.example/")]
    assert check_rows(rows) == []


def test_problems_are_named():
    rows = [
        StoreRow("store_a", "store-a.example"),
        StoreRow("store_b", "https://www.amazon.in/stores/storeb"),
        StoreRow("store_c", "https://store-c.example/collections/all"),
        StoreRow("store_d", "https://store-c.example"),
        StoreRow("Store_D", "https://store-d.example"),
    ]
    text = "\n".join(check_rows(rows))
    assert "store_a: url must start with https://" in text
    assert "amazon.in is a marketplace" in text
    assert "use the home page" in text
    assert "store_d: same site as store_c" in text
    assert "Store_D: brand listed twice" in text


def test_scan_refuses_a_bad_list_without_any_request(tmp_path, monkeypatch):
    import agentscan.cli as cli

    def no_fetch(*a, **k):
        raise AssertionError("no request may be made")

    monkeypatch.setattr(cli, "Fetcher", no_fetch)
    csv_path = tmp_path / "pilot.csv"
    csv_path.write_text("brand,url\nstore_a,https://www.flipkart.com/store-a\n", encoding="utf-8")
    res = CliRunner().invoke(app, ["scan", str(csv_path), "--out", str(tmp_path / "out")])
    assert res.exit_code == 1 and "marketplace" in res.output
    res = CliRunner().invoke(app, ["preflight", str(csv_path), "--out", str(tmp_path / "out")])
    assert res.exit_code == 1 and "PROBLEM" in res.output and "0 of 3 runs saved" in res.output


def test_preflight_ok(tmp_path):
    csv_path = tmp_path / "pilot.csv"
    csv_path.write_text("brand,url\nstore_a,https://store-a.example\nstore_b,https://store-b.example\n", encoding="utf-8")
    res = CliRunner().invoke(app, ["preflight", str(csv_path), "--out", str(tmp_path / "out")])
    assert res.exit_code == 0, res.output
    assert "2 stores" in res.output and "Next run can start now" in res.output and "agentscan/" in res.output

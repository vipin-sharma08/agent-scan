"""Tests for runs, the 2-of-3 rule, the report, the hand check, agreement and fixtures."""

from __future__ import annotations

import csv
from pathlib import Path

import pytest
from typer.testing import CliRunner

from agentscan.checks import CHECKS, run_checks
from agentscan.cli import app
from agentscan.models import BLOCKED, FAIL, NO_SIGNAL, PASS, SIGNAL, UNKNOWN, CheckResult, Evidence, StoreScan
from agentscan.report import final_status
from agentscan.runs import save_run
from agentscan.snapshot_io import load_snapshot, save_snapshot, scrub

from conftest import snapshot

# ---------- 2-of-3 rule ----------


@pytest.mark.parametrize("statuses,cid,want", [
    ([FAIL, FAIL, PASS], 2, FAIL),
    ([FAIL, PASS, PASS], 2, PASS),
    ([FAIL, PASS, UNKNOWN], 2, PASS),
    ([PASS, PASS, PASS], 2, PASS),
    ([BLOCKED, BLOCKED, PASS], 1, BLOCKED),
    ([BLOCKED, FAIL, PASS], 1, FAIL),
    ([UNKNOWN, UNKNOWN, UNKNOWN], 3, UNKNOWN),
    ([], 3, UNKNOWN),
    ([SIGNAL, SIGNAL, NO_SIGNAL], 8, SIGNAL),
    ([SIGNAL, NO_SIGNAL, NO_SIGNAL], 8, NO_SIGNAL),
    ([UNKNOWN, UNKNOWN, UNKNOWN], 8, UNKNOWN),
])
def test_final_status(statuses, cid, want):
    assert final_status(statuses, cid) == want


# ---------- runs -> report -> hand check -> agreement ----------


def _scan(brand: str, run_id: str, statuses: dict[int, str]) -> StoreScan:
    checks = [
        CheckResult(cid, key, name, statuses.get(cid, PASS), f"reason {cid}",
                    [Evidence(f"https://{brand}.example/", 200, "note")])
        for cid, key, name, _ in CHECKS
    ]
    for cid in (8, 9):
        if cid not in statuses:
            checks[cid - 1].status = NO_SIGNAL
    if statuses.get(8) == SIGNAL:
        checks[7].info = {"vendors": ["GoKwik"]}
    return StoreScan(brand=brand, domain=f"{brand}.example", run_id=run_id, platform="Shopify",
                     started_at=f"2026-12-0{run_id[-1]}T10:00:00+00:00", seconds=30.0, requests=10, checks=checks,
                     product_urls=[f"https://{brand}.example/products/a"], listing_url=f"https://{brand}.example/collections/all")


def _save_three_runs(out: Path) -> None:
    for i in (1, 2, 3):
        a = {3: FAIL} if i in (1, 2) else {}  # store_a: price fails in 2 of 3 runs
        b = {8: SIGNAL, 6: FAIL} if i == 1 else {8: SIGNAL}  # store_b: shipping fails in 1 of 3 only
        run = {
            "run_id": f"run{i}", "list_name": "pilot", "started_at": f"2026-12-0{i}T10:00:00+00:00",
            "gap_ok": True, "stores": [_scan("store_a", f"run{i}", a).to_dict(), _scan("store_b", f"run{i}", b).to_dict()],
        }
        save_run(out, run)


@pytest.fixture
def workspace(tmp_path):
    csv_path = tmp_path / "pilot.csv"
    csv_path.write_text("brand,url,category,round\nstore_a,https://store_a.example,apparel,Seed\n"
                        "store_b,https://store_b.example,beauty,Series A\n", encoding="utf-8")
    out = tmp_path / "out"
    _save_three_runs(out)
    return csv_path, out


def _read(path: Path) -> list[dict]:
    with path.open(encoding="utf-8-sig", newline="") as fh:
        return list(csv.DictReader(fh))


def _fill(path: Path, answers: dict[tuple[str, int], str]) -> None:
    rows = _read(path)
    for r in rows:
        r["my_result"] = answers.get((r["brand"], int(r["check_id"])), "")
    with path.open("w", encoding="utf-8-sig", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)


def test_report_then_handcheck_then_agreement(workspace):
    csv_path, out = workspace
    runner = CliRunner()
    res = runner.invoke(app, ["report", str(csv_path), "--out", str(out)])
    assert res.exit_code == 0, res.output

    report = (out / "pilot_report.md").read_text(encoding="utf-8")
    line_a = next(line for line in report.splitlines() if line.startswith("| store_a"))
    line_b = next(line for line in report.splitlines() if line.startswith("| store_b"))
    assert "FAIL*" in line_a  # check 3 failed in 2 of 3 runs, runs disagree
    assert "FAIL" not in line_b  # 1 fail in 3 runs is not a fail
    assert "signal" in line_b
    public = (out / "public" / "pilot_report.md").read_text(encoding="utf-8")
    assert "store_a" not in public and "Brand 01" in public

    results = _read(out / "pilot_results.csv")
    assert len(results) == 3 * 2 * 9

    sheet = out / "handcheck.csv"
    rows = _read(sheet)
    assert len(rows) == 2 * 9
    assert all(r["my_result"] == "" for r in rows)  # blind sheet

    answers = {(b, c): "pass" for b in ("store_a", "store_b") for c in range(1, 8)}
    answers[("store_a", 3)] = "fail"  # agrees with the tool
    answers[("store_b", 6)] = "fail"  # tool says pass: a disagreement
    answers[("store_a", 8)] = "no_otp"
    answers[("store_b", 8)] = "otp"
    _fill(sheet, answers)

    res = runner.invoke(app, ["agreement", str(csv_path), "--out", str(out)])
    assert res.exit_code == 0, res.output
    text = (out / "agreement.md").read_text(encoding="utf-8")
    assert "Overall: 15 of 16 agree" in text
    assert "| store_b | 6 | pass | fail |" in text

    # A second report run must not overwrite the filled sheet.
    res = runner.invoke(app, ["report", str(csv_path), "--out", str(out)])
    assert res.exit_code == 0, res.output
    assert _read(sheet)[0]["my_result"] == "pass"
    assert (out / "handcheck_new.csv").exists()
    assert all(r["my_result"] == "" for r in _read(out / "handcheck_new.csv"))


@pytest.mark.parametrize("a_word,b_word", [("no_signal", "signal"), ("no signal", "SIGNAL"), ("no_otp", "otp")])
def test_agreement_accepts_signal_words_on_check_8(workspace, a_word, b_word):
    # The sheet asks for otp / no_otp but the report prints "signal". Both must count, not be dropped.
    csv_path, out = workspace
    runner = CliRunner()
    runner.invoke(app, ["report", str(csv_path), "--out", str(out)])
    _fill(out / "handcheck.csv", {("store_a", 8): a_word, ("store_b", 8): b_word})
    res = runner.invoke(app, ["agreement", str(csv_path), "--out", str(out)])
    assert res.exit_code == 0, res.output
    text = (out / "agreement.md").read_text(encoding="utf-8")
    assert "Overall: 2 of 2 agree" in text


def test_forced_runs_are_left_out(workspace):
    csv_path, out = workspace
    run = {"run_id": "run9", "list_name": "pilot", "started_at": "2026-12-09T10:00:00+00:00", "gap_ok": False,
           "stores": [_scan("store_a", "run9", {1: FAIL}).to_dict()]}
    save_run(out, run)
    res = CliRunner().invoke(app, ["report", str(csv_path), "--out", str(out)])
    assert res.exit_code == 0
    results = _read(out / "pilot_results.csv")
    assert not any(r["run_id"] == "run9" for r in results)


# ---------- fixtures ----------


def test_snapshot_round_trip(tmp_path):
    snap = snapshot()
    before = [c.status for c in run_checks(snap)]
    save_snapshot(snap, tmp_path / "store_x")
    loaded, expected = load_snapshot(tmp_path / "store_x")
    after = [c.status for c in run_checks(loaded)]
    assert after == before
    assert expected == {str(i): s for i, s in enumerate(before, 1)}
    assert loaded.products[0].url == snap.products[0].url
    assert loaded.products[0].text == snap.products[0].text


def test_scrub_masks_emails_and_indian_phones():
    text = "Write to help@store.in or call +91 98765 43210, 09876543210 or 9876543210."
    out = scrub(text)
    assert "help@store.in" not in out and "email@example.invalid" in out
    assert "98765" not in out and "9876543210" not in out
    assert len(out) == len(text.replace("help@store.in", "email@example.invalid"))


def test_scrub_keeps_long_order_numbers():
    text = 'Order 9876543210123456 and "variant_id":42485800861783 and sku 7012345678901'
    assert scrub(text) == text

"""Run the checks on pages saved from real stores, and compare with the results we hand-checked.

Fixtures are saved on the laptop with `agentscan save-fixtures <url> store_a`. They live in
tests/fixtures/real/, which is gitignored, so these tests skip when the folder is missing.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from agentscan.checks import run_checks
from agentscan.snapshot_io import load_snapshot

REAL = Path(__file__).parent / "fixtures" / "real"
FOLDERS = sorted(p.parent for p in REAL.glob("*/manifest.json")) if REAL.exists() else []


@pytest.mark.skipif(not FOLDERS, reason="no real-store fixtures in tests/fixtures/real (gitignored, copy them in)")
@pytest.mark.parametrize("folder", FOLDERS, ids=[f.name for f in FOLDERS])
def test_real_fixture_matches_expected(folder: Path):
    snap, expected = load_snapshot(folder)
    assert expected, f"{folder.name}/manifest.json has no 'expected' results"
    got = {str(c.check_id): (c.status, c.reason) for c in run_checks(snap)}
    wrong = [
        f"check {cid}: expected {want}, got {got[cid][0]} ({got[cid][1][:160]})"
        for cid, want in sorted(expected.items())
        if got.get(cid, ("missing", ""))[0] != want
    ]
    assert not wrong, f"{folder.name}:\n" + "\n".join(wrong)

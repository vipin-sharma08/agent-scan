"""The hour-gap rule must count a run from the moment it starts.

Before this, a run's JSON was only written when it finished, so a second run launched
while the first was still fetching saw no recent run and went ahead. Two runs seconds
apart are one observation, and the 2-of-3 majority rule would count that moment twice.
See BUILD_LOG.md, 4 Dec 2026.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from agentscan import config
from agentscan.runs import claim_run, gap_ok, save_run, seconds_since_last_run


def _iso(seconds_ago: float) -> str:
    return (datetime.now(timezone.utc) - timedelta(seconds=seconds_ago)).isoformat()


def _finished_run(out, list_name: str, run_id: str, seconds_ago: float) -> None:
    save_run(out, {"run_id": run_id, "list_name": list_name, "started_at": _iso(seconds_ago),
                   "gap_ok": True, "stores": []})


def test_a_run_that_only_started_already_blocks_the_next_one(tmp_path):
    claim_run(tmp_path, "pilot", "20261204T050045Z", _iso(28))
    ok, since = gap_ok(tmp_path, "pilot")
    assert not ok, "a run that started 28 seconds ago must block the next run"
    assert since < 60


def test_the_gap_opens_again_once_an_hour_has_passed(tmp_path):
    claim_run(tmp_path, "pilot", "20261204T040000Z", _iso(config.MIN_RUN_GAP_S + 30))
    ok, _ = gap_ok(tmp_path, "pilot")
    assert ok


def test_a_claim_on_another_list_does_not_block_this_one(tmp_path):
    claim_run(tmp_path, "leads", "20261204T050045Z", _iso(28))
    ok, since = gap_ok(tmp_path, "pilot")
    assert ok and since is None


def test_the_newest_of_a_claim_and_a_finished_run_wins(tmp_path):
    _finished_run(tmp_path, "pilot", "20261204T030000Z", config.MIN_RUN_GAP_S + 500)
    claim_run(tmp_path, "pilot", "20261204T050045Z", _iso(10))
    ok, since = gap_ok(tmp_path, "pilot")
    assert not ok, "the recent claim must win over the old finished run"
    assert since < 60


def test_no_runs_at_all_means_no_gap_to_wait_for(tmp_path):
    ok, since = gap_ok(tmp_path, "pilot")
    assert ok and since is None


def test_a_damaged_claim_file_is_ignored_not_fatal(tmp_path):
    (tmp_path / "runs" / "started").mkdir(parents=True)
    (tmp_path / "runs" / "started" / "bad.json").write_text("{not json", encoding="utf-8")
    assert seconds_since_last_run(tmp_path, "pilot") is None


def test_two_lists_started_in_the_same_second_keep_both_runs_and_both_claims(tmp_path):
    # Pilot and leads launched together on 4 Dec 2026 got the same run id. With the id alone
    # as the file name, the leads claim was overwritten (so a second leads run slipped past the
    # gap rule) and the leads result would have overwritten pilot run 1.
    from agentscan.runs import load_runs

    rid = "20261204T152944Z"
    claim_run(tmp_path, "pilot", rid, _iso(5))
    claim_run(tmp_path, "leads", rid, _iso(5))
    assert not gap_ok(tmp_path, "pilot")[0]
    assert not gap_ok(tmp_path, "leads")[0], "the leads claim must survive the pilot claim"

    _finished_run(tmp_path, "pilot", rid, 5)
    _finished_run(tmp_path, "leads", rid, 5)
    assert len(load_runs(tmp_path, "pilot")) == 1
    assert len(load_runs(tmp_path, "leads")) == 1

"""Reading the store list, saving runs, loading runs."""

from __future__ import annotations

import csv
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from . import config
from .models import StoreRow, StoreScan

REQUIRED = ("brand", "url")


def load_rows(path: Path) -> list[StoreRow]:
    with path.open(encoding="utf-8-sig", newline="") as fh:
        reader = csv.DictReader(fh)
        missing = [c for c in REQUIRED if c not in (reader.fieldnames or [])]
        if missing:
            raise ValueError(f"{path} is missing columns: {', '.join(missing)}")
        rows = []
        for raw in reader:
            if not (raw.get("brand") or "").strip() or not (raw.get("url") or "").strip():
                continue
            rows.append(
                StoreRow(
                    brand=raw["brand"].strip(),
                    url=raw["url"].strip(),
                    category=(raw.get("category") or "").strip(),
                    round=(raw.get("round") or "").strip(),
                    round_date=(raw.get("round_date") or "").strip(),
                    source_url=(raw.get("source_url") or "").strip(),
                )
            )
    return rows


def file_sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()[:12]


def new_run_id() -> str:
    return datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")


def runs_dir(out: Path) -> Path:
    return out / "runs"


def save_run(out: Path, run: dict[str, Any]) -> Path:
    folder = runs_dir(out)
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{run['run_id']}.json"
    path.write_text(json.dumps(run, indent=1, ensure_ascii=False), encoding="utf-8")
    return path


def load_runs(out: Path, list_name: str | None = None, include_forced: bool = False) -> list[dict[str, Any]]:
    """All saved runs for one store list, oldest first."""
    folder = runs_dir(out)
    runs = []
    for path in sorted(folder.glob("*.json")) if folder.exists() else []:
        run = json.loads(path.read_text(encoding="utf-8"))
        if list_name and run.get("list_name") != list_name:
            continue
        if not include_forced and not run.get("gap_ok", True):
            continue
        run["stores"] = [StoreScan.from_dict(s) for s in run["stores"]]
        runs.append(run)
    return runs


def seconds_since_last_run(out: Path, list_name: str) -> float | None:
    runs = load_runs(out, list_name, include_forced=False)
    if not runs:
        return None
    last = max(datetime.fromisoformat(r["started_at"]) for r in runs)
    return (datetime.now(timezone.utc) - last).total_seconds()


def gap_ok(out: Path, list_name: str) -> tuple[bool, float | None]:
    since = seconds_since_last_run(out, list_name)
    return (since is None or since >= config.MIN_RUN_GAP_S), since

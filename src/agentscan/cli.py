"""Command line: agentscan scan | report | agreement | drafts | check | save-fixtures"""

from __future__ import annotations

import sys
from pathlib import Path

import typer

from . import config
from .fetcher import Fetcher, host_of, now_iso
from .models import BLOCKED, FAIL, PASS, SCORED_CHECKS, StoreRow, StoreScan
from .report import (
    agreement,
    agreement_md,
    report_md,
    run_agreement_table,
    summarise,
    write_handcheck,
    write_results_csv,
)
from .runs import check_rows, file_sha, gap_ok, load_rows, load_runs, new_run_id, save_run
from .scan import base_of, scan_all, scan_store

for _stream in (sys.stdout, sys.stderr):  # Windows consoles: print ₹ without crashing
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[attr-defined]
    except Exception:
        pass

app = typer.Typer(add_completion=False, help="Checks what a plain AI agent (no browser, no JavaScript) can read on an online store.")
RAW = Path("data/raw")


def _paths(out: Path, list_name: str) -> dict[str, Path]:
    pilot = list_name == "pilot"
    return {
        "results": out / f"{list_name}_results.csv",
        "report": out / f"{list_name}_report.md",
        "public": out / "public" / f"{list_name}_report.md",
        "handcheck": out / ("handcheck.csv" if pilot else f"{list_name}_handcheck.csv"),
        "agreement": out / ("agreement.md" if pilot else f"{list_name}_agreement.md"),
    }


def _write_outputs(csv_path: Path, out: Path, beta: set[int], include_forced: bool) -> None:
    rows = load_rows(csv_path)
    list_name = csv_path.stem
    runs = load_runs(out, list_name, include_forced=include_forced)
    if not runs:
        print("No runs saved yet. Run: agentscan scan", csv_path)
        return
    p = _paths(out, list_name)
    summaries = summarise(rows, runs)
    write_results_csv(rows, runs, p["results"])
    named = report_md(summaries, runs, public=False, beta=beta)
    p["report"].write_text(named + "\nRun-to-run agreement\n\n" + run_agreement_table(summaries), encoding="utf-8")
    p["public"].parent.mkdir(parents=True, exist_ok=True)
    p["public"].write_text(report_md(summaries, runs, public=True, beta=beta), encoding="utf-8")
    hand = write_handcheck(summaries, p["handcheck"])
    print(f"\nWrote {p['results']}, {p['report']}, {p['public']}, {hand}")
    if len(runs) < config.RUNS_PER_STORE:
        print(f"{len(runs)} of {config.RUNS_PER_STORE} runs done. Run again in an hour or more.")
    print()
    print(named)


@app.command()
def scan(
    csv_path: Path = typer.Argument(..., help="CSV with brand,url (and category, round, round_date, source_url)"),
    out: Path = typer.Option(Path("out"), help="Where results go"),
    force: bool = typer.Option(False, help="Run even if the last run was under an hour ago. Saved, but left out of results."),
    workers: int = typer.Option(config.WORKERS, help="Stores scanned in parallel"),
    cache: bool = typer.Option(True, help="Keep raw HTML in data/raw/"),
    only: list[str] = typer.Option([], help="Scan only these brands (repeat the option)"),
) -> None:
    """One run over every store in the CSV. Do 3 runs, at least an hour apart."""
    rows = load_rows(csv_path)
    problems = check_rows(rows)
    if problems:
        print("Fix the store list first (agentscan preflight shows the same):")
        for line in problems:
            print("  " + line)
        raise typer.Exit(1)
    if only:
        wanted = {o.lower() for o in only}
        rows = [r for r in rows if r.brand.lower() in wanted]
    list_name = csv_path.stem
    ok, since = gap_ok(out, list_name)
    if not ok and not force:
        wait = (config.MIN_RUN_GAP_S - (since or 0)) / 60
        print(f"The last run of '{list_name}' started {since / 60:.0f} min ago. Runs must be at least an hour apart.")
        print(f"Try again in about {wait:.0f} min, or pass --force (a forced run is saved but left out of the results).")
        raise typer.Exit(1)
    run_id = new_run_id()
    print(f"Run {run_id}: {len(rows)} stores as '{config.USER_AGENT}'")
    fetcher = Fetcher(run_id, cache_dir=RAW if cache else None)
    started = now_iso()

    def done(s: StoreScan) -> None:
        marks = " ".join(f"{c.check_id}:{c.status}" for c in s.checks)
        print(f"  {s.brand[:22]:<22} {s.platform:<11} {s.seconds:>5.0f}s {s.requests:>3} req  {marks}", flush=True)

    try:
        scans = scan_all(fetcher, rows, run_id, workers=workers, on_done=done)
    finally:
        fetcher.close()
    run = {
        "run_id": run_id,
        "list_name": list_name,
        "csv": str(csv_path),
        "csv_sha": file_sha(csv_path),
        "started_at": started,
        "finished_at": now_iso(),
        "gap_ok": ok,
        "agent": config.USER_AGENT,
        "version": config.VERSION,
        "stores": [s.to_dict() for s in scans],
    }
    path = save_run(out, run)
    print(f"Saved run to {path}" + ("" if ok else " (forced, left out of results)"))
    _write_outputs(csv_path, out, beta=set(), include_forced=False)


@app.command()
def preflight(
    csv_path: Path = typer.Argument(Path("data/pilot.csv")),
    out: Path = typer.Option(Path("out")),
) -> None:
    """Check the store list, the run gap and the API keys before a scan. Makes no request."""
    import os

    rows = load_rows(csv_path)
    problems = check_rows(rows)
    print(f"{len(rows)} stores in {csv_path}")
    for line in problems:
        print("  PROBLEM " + line)
    ok, since = gap_ok(out, csv_path.stem)
    runs = load_runs(out, csv_path.stem)
    print(f"{len(runs)} of {config.RUNS_PER_STORE} runs saved. "
          + ("Next run can start now." if ok else f"Last run started {since / 60:.0f} min ago; wait for the hour."))
    shas = {r.get("csv_sha") for r in runs if r.get("csv_sha")}
    if shas and file_sha(csv_path) not in shas:
        print("  NOTE the list changed since the saved runs. Stores added now get fewer than 3 runs.")
    per_store = 13 * config.MIN_GAP_S  # about 13 requests a store, 1 per MIN_GAP_S
    waves = -(-len(rows) // config.WORKERS) if rows else 0
    print(f"Expected time per run: about {waves * per_store / 60:.0f} min ({config.WORKERS} stores at a time).")
    print(f"Agent: {config.USER_AGENT}")
    print("Claude: " + ("ANTHROPIC_API_KEY set" if os.environ.get("ANTHROPIC_API_KEY") else
                        "no ANTHROPIC_API_KEY (fine if you ran `ant auth login`)"))
    print("Jev: " + ("TYPESAFE_API_KEY set" if os.environ.get("TYPESAFE_API_KEY") else "no TYPESAFE_API_KEY"))
    if problems:
        raise typer.Exit(1)


@app.command()
def report(
    csv_path: Path = typer.Argument(Path("data/pilot.csv")),
    out: Path = typer.Option(Path("out")),
    beta: list[int] = typer.Option([], help="Check id to mark beta and leave out of the score (repeat the option)"),
    include_forced: bool = typer.Option(False, help="Also use forced runs"),
) -> None:
    """Rebuild the results CSV, report and hand-check sheet from every saved run."""
    _write_outputs(csv_path, out, beta=set(beta), include_forced=include_forced)


@app.command(name="agreement")
def agreement_cmd(
    csv_path: Path = typer.Argument(Path("data/pilot.csv")),
    handcheck: Path = typer.Option(None, help="Your filled sheet. Default: out/handcheck.csv"),
    out: Path = typer.Option(Path("out")),
) -> None:
    """Compare the tool with your hand check. Gate: 90% overall, 80% per check."""
    rows = load_rows(csv_path)
    runs = load_runs(out, csv_path.stem)
    p = _paths(out, csv_path.stem)
    sheet = handcheck or p["handcheck"]
    if not sheet.exists():
        print(f"{sheet} not found.")
        raise typer.Exit(1)
    res = agreement(summarise(rows, runs), sheet)
    text = agreement_md(res)
    p["agreement"].write_text(text, encoding="utf-8")
    print(text)
    print(f"Wrote {p['agreement']}")


@app.command()
def drafts(
    csv_path: Path = typer.Argument(Path("data/pilot.csv")),
    out: Path = typer.Option(Path("out")),
    polish: bool = typer.Option(False, help="Let Claude rewrite each draft. Needs a Claude key; TYPESAFE_API_KEY for the Jev check."),
) -> None:
    """Write cold email drafts from the saved runs. Rules first, Claude rewrite optional. Nothing is sent."""
    from .outreach import write_drafts

    rows = load_rows(csv_path)
    runs = load_runs(out, csv_path.stem)
    if len(runs) < config.RUNS_PER_STORE:
        print(f"{len(runs)} of {config.RUNS_PER_STORE} runs saved. Drafts use results that held in 2 of 3 runs, "
              "so finish the runs first.")
        raise typer.Exit(1)
    csv_out, md_out = out / f"{csv_path.stem}_drafts.csv", out / f"{csv_path.stem}_drafts.md"
    jev = None
    if polish:
        from .jev import Jev

        jev = Jev.from_env()
        if jev is None:
            print("TYPESAFE_API_KEY not set: rewrites cannot be checked by Jev, so the rule drafts are kept.")
    n, skipped = write_drafts(summarise(rows, runs), csv_out, md_out, polish=polish, jev=jev)
    print(f"Wrote {n} drafts to {md_out} and {csv_out}. Nothing was sent.")
    if skipped:
        print("No draft for: " + ", ".join(skipped))


@app.command()
def leads(
    articles: Path = typer.Argument(Path("data/private/articles"), help="Folder of funding articles saved as .txt"),
    out: Path = typer.Option(Path("data/private/leads.csv")),
) -> None:
    """Turn saved funding articles into a store list. Jev picks the leads, Claude Haiku pulls the facts."""
    from .jev import Jev
    from .leads import build_leads, write_leads

    files = sorted(articles.glob("*.txt"))
    if not files:
        print(f"No .txt files in {articles}.")
        raise typer.Exit(1)
    jev = Jev.from_env()
    if jev is None:
        print("TYPESAFE_API_KEY not set: every article is kept. Check each row by hand.")
    rows, notes = build_leads(files, jev)
    write_leads(rows, out)
    for n in notes:
        print(n)
    print(f"Wrote {len(rows)} leads to {out}. Check every row, add missing sites, then copy the ones "
          "you want into data/pilot.csv.")


def _print_scan(scan: StoreScan) -> None:
    print(f"\n{scan.domain}  platform: {scan.platform}  {scan.seconds:.0f}s, {scan.requests} requests\n")
    for c in scan.checks:
        print(f"{c.check_id}. {c.name:<36} {c.status.upper():<9} {c.reason[:150]}")
        for e in c.evidence[:3]:
            print(f"     {e.flat()[:170]}")
    finals = [scan.check(i).status for i in SCORED_CHECKS]
    evaluated = sum(f in (PASS, FAIL, BLOCKED) for f in finals)
    print(f"\nScore {finals.count(PASS)}/{evaluated}, coverage {evaluated}/{len(SCORED_CHECKS)} (one run only; a real measurement is 3 runs)")


@app.command()
def check(url: str = typer.Argument(..., help="Any store URL, e.g. https://example.com")) -> None:
    """Quick single run on one store. Prints results, saves nothing."""
    run_id = "adhoc-" + new_run_id()
    fetcher = Fetcher(run_id, cache_dir=None)
    try:
        scan, _ = scan_store(fetcher, StoreRow(brand=host_of(base_of(url)), url=url), run_id)
    finally:
        fetcher.close()
    _print_scan(scan)


@app.command(name="save-fixtures")
def save_fixtures(
    url: str = typer.Argument(..., help="Store URL"),
    name: str = typer.Argument(..., help="Folder name, e.g. store_a (no brand names)"),
    folder: Path = typer.Option(Path("tests/fixtures/real")),
) -> None:
    """Save the exact pages our agent receives from one store, for tests. Emails and phones are masked."""
    from .snapshot_io import save_snapshot

    run_id = "fixture-" + new_run_id()
    fetcher = Fetcher(run_id, cache_dir=None)
    try:
        scan, snap = scan_store(fetcher, StoreRow(brand=name, url=url), run_id)
    finally:
        fetcher.close()
    snap.row.category = ""
    path = save_snapshot(snap, folder / name)
    _print_scan(scan)
    print(f"\nSaved fixture to {path}. Read the HTML for reviewer names before you commit it.")


if __name__ == "__main__":
    app()

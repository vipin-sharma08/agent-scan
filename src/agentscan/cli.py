"""Command line: agentscan scan | report | rank | openers | agreement | drafts | check | save-fixtures"""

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
from .runs import claim_run, file_sha, gap_ok, load_rows, load_runs, new_run_id, save_run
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
    pages: int = typer.Option(config.PAGES_PER_STORE, help="Product pages sampled per store"),
    cache: bool = typer.Option(True, help="Keep raw HTML in data/raw/"),
    only: list[str] = typer.Option([], help="Scan only these brands (repeat the option)"),
) -> None:
    """One run over every store in the CSV. Do 3 runs, at least an hour apart."""
    rows = load_rows(csv_path)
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
    print(f"Run {run_id}: {len(rows)} stores, {pages} product pages each, as '{config.USER_AGENT}'")
    started = now_iso()
    if ok:  # claim the slot now, so a run launched during this one is refused
        claim_run(out, list_name, run_id, started)
    fetcher = Fetcher(run_id, cache_dir=RAW if cache else None)

    def done(s: StoreScan) -> None:
        marks = " ".join(f"{c.check_id}:{c.status}" for c in s.checks)
        print(f"  {s.brand[:22]:<22} {s.platform:<11} {s.seconds:>5.0f}s {s.requests:>3} req  {marks}", flush=True)

    try:
        scans = scan_all(fetcher, rows, run_id, workers=workers, on_done=done, pages=pages)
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
        "pages_per_store": pages,
        "stores": [s.to_dict() for s in scans],
    }
    path = save_run(out, run)
    print(f"Saved run to {path}" + ("" if ok else " (forced, left out of results)"))
    _write_outputs(csv_path, out, beta=set(), include_forced=False)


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


@app.command(name="openers")
def openers_cmd(
    csv_path: Path = typer.Argument(Path("data/leads.csv")),
    out: Path = typer.Option(Path("out")),
    top: int = typer.Option(20, help="How many stores to write an opener for"),
    pages: int = typer.Option(config.PAGES_PER_STORE, help="Product pages per store in those runs"),
) -> None:
    """One cold email opener per top store, each checked by rule. Nothing is sent."""
    from .openers import write_openers
    from .rank import rank_stores

    rows = load_rows(csv_path)
    runs = load_runs(out, csv_path.stem)
    if not runs:
        print(f"No saved runs for '{csv_path.stem}'. Run: agentscan scan {csv_path}")
        raise typer.Exit(1)
    ranked = rank_stores(summarise(rows, runs), pages=pages)[:top]
    path = out / "openers.csv"
    n, bad = write_openers(ranked, path, pages=pages, runs=len(runs))
    print(f"Wrote {n} openers to {path}. Nothing was sent.")
    if bad:
        print(f"{len(bad)} failed the rule check and are marked NO in the file:")
        for o in bad:
            print(f"  {o.brand}: {'; '.join(o.problems)}")
    else:
        print("Every opener passed the rule check: under 70 words, no em dash, names a check "
              "that failed on that store, and no number from outside our data or our sources.")


@app.command(name="rank")
def rank_cmd(
    csv_path: Path = typer.Argument(Path("data/leads.csv")),
    out: Path = typer.Option(Path("out")),
    top: int = typer.Option(20, help="How many stores to write"),
    pages: int = typer.Option(config.PAGES_PER_STORE, help="Product pages per store in those runs"),
    deep: bool = typer.Option(False, help="Write out/top20_deep.csv names instead of out/top20.csv"),
) -> None:
    """Rank stores by what a plain agent misses, and write the top 20 with why_on_list."""
    from .rank import rank_stores, write_top

    rows = load_rows(csv_path)
    runs = load_runs(out, csv_path.stem)
    if not runs:
        print(f"No saved runs for '{csv_path.stem}'. Run: agentscan scan {csv_path}")
        raise typer.Exit(1)
    ranked = rank_stores(summarise(rows, runs), pages=pages)
    path = out / ("top20_deep.csv" if deep else "top20.csv")
    n = write_top(ranked, path, top=top)
    skipped = len(rows) - len(ranked)
    print(f"Ranked {len(ranked)} of {len(rows)} stores from {len(runs)} run(s). "
          f"{skipped} left out, because we judged under 5 of 7 checks and the store did not block us.")
    print(f"Wrote {n} rows to {path}")
    print()
    for i, r in enumerate(ranked[:top], 1):
        print(f"{i:>3}. {r.summary.row.brand[:24]:<24} {r.points:>2} pts  "
              f"checks {' '.join(str(c) for c in r.failed) or '-':<12} {r.why_on_list[:95]}")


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

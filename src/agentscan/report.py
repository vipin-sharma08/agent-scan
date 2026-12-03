"""Turn saved runs into the results CSV, the report, the hand-check sheet and the agreement table."""

from __future__ import annotations

import csv
import math
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from . import config
from .checks import CHECKS
from .models import BLOCKED, FAIL, NO_SIGNAL, PASS, SCORED_CHECKS, SIGNAL, SIGNAL_CHECKS, UNKNOWN, StoreRow, StoreScan

CHECK_NAMES = {cid: name for cid, _, name, _ in CHECKS}
SHORT = {1: "Gets in", 2: "Schema", 3: "Price", 4: "Stock", 5: "Variants", 6: "Ship+returns", 7: "Listing", 8: "OTP signal", 9: "UCP"}


# ---------- the 2-of-3 rule ----------


def final_status(statuses: list[str], check_id: int) -> str:
    """A check fails only if it fails in 2 of 3 runs (in general: in at least 2/3 of the runs)."""
    if not statuses:
        return UNKNOWN
    need = max(1, math.ceil(2 * len(statuses) / 3))
    if check_id in SIGNAL_CHECKS:
        if statuses.count(SIGNAL) >= need:
            return SIGNAL
        if NO_SIGNAL in statuses or SIGNAL in statuses:
            return NO_SIGNAL
        return UNKNOWN
    fails, blocked, passes = statuses.count(FAIL), statuses.count(BLOCKED), statuses.count(PASS)
    if fails + blocked >= need:
        return BLOCKED if blocked > fails else FAIL
    if passes:
        return PASS
    return UNKNOWN


@dataclass
class Agg:
    check_id: int
    final: str
    statuses: list[str]
    latest_reason: str
    latest_evidence: str

    @property
    def run_agreement(self) -> float:
        if not self.statuses:
            return 0.0
        target = self.final
        if self.check_id not in SIGNAL_CHECKS and target == FAIL:
            same = sum(s in (FAIL, BLOCKED) for s in self.statuses)
        else:
            same = sum(s == target for s in self.statuses)
        return same / len(self.statuses)


@dataclass
class StoreSummary:
    row: StoreRow
    label: str  # anonymised: "Brand 01, apparel, Series B"
    domain: str
    platform: str
    aggs: dict[int, Agg] = field(default_factory=dict)
    seconds: list[float] = field(default_factory=list)
    latest: StoreScan | None = None

    def score(self, beta: set[int] = frozenset()) -> tuple[int, int, int]:
        """(passes, evaluated, number of scored checks). Blocked counts as evaluated, not passed."""
        ids = [c for c in SCORED_CHECKS if c not in beta]
        finals = [self.aggs[c].final for c in ids if c in self.aggs]
        passes = finals.count(PASS)
        evaluated = sum(f in (PASS, FAIL, BLOCKED) for f in finals)
        return passes, evaluated, len(ids)

    def score_text(self, beta: set[int] = frozenset()) -> str:
        p, e, n = self.score(beta)
        return f"{p}/{e}, coverage {e}/{n}"


def round_type(text: str) -> str:
    return re.split(r"\s*\(", text or "", maxsplit=1)[0].strip() or "round not stated"


def summarise(rows: list[StoreRow], runs: list[dict[str, Any]]) -> list[StoreSummary]:
    out = []
    for i, row in enumerate(rows, 1):
        scans = [s for run in runs for s in run["stores"] if s.brand == row.brand]
        label = f"Brand {i:02d}, {row.category or 'category n/a'}, {round_type(row.round)}"
        latest = scans[-1] if scans else None
        summary = StoreSummary(
            row=row,
            label=label,
            domain=latest.domain if latest else "",
            platform=latest.platform if latest else "unknown",
            seconds=[s.seconds for s in scans],
            latest=latest,
        )
        for cid in CHECK_NAMES:
            statuses = []
            for s in scans:
                try:
                    statuses.append(s.check(cid).status)
                except KeyError:
                    continue
            last = latest.check(cid) if latest else None
            summary.aggs[cid] = Agg(
                check_id=cid,
                final=final_status(statuses, cid),
                statuses=statuses,
                latest_reason=last.reason if last else "",
                latest_evidence=" || ".join(e.flat() for e in last.evidence) if last else "",
            )
        out.append(summary)
    return out


# ---------- results CSV: one row per store x check x run ----------


def write_results_csv(rows: list[StoreRow], runs: list[dict[str, Any]], path: Path) -> None:
    by_brand = {r.brand: r for r in rows}
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8-sig", newline="") as fh:
        w = csv.writer(fh)
        w.writerow([
            "brand", "domain", "platform", "category", "run_id", "run_started_at", "check_id", "check",
            "result", "pages_passed", "pages_checked", "reason", "evidence_url", "http_status", "evidence",
        ])
        for run in runs:
            for s in run["stores"]:
                row = by_brand.get(s.brand)
                for c in s.checks:
                    first = c.evidence[0] if c.evidence else None
                    w.writerow([
                        s.brand, s.domain, s.platform, row.category if row else "", s.run_id, run["started_at"],
                        c.check_id, c.name, c.status, c.pages_passed, c.pages_checked, c.reason,
                        first.url if first else "", first.status if first else "",
                        " || ".join(e.flat() for e in c.evidence),
                    ])


# ---------- report: one table ----------


def _cell(agg: Agg, beta: set[int]) -> str:
    f = agg.final
    if agg.check_id in SIGNAL_CHECKS:
        word = "UCP" if agg.check_id == 9 else "signal"
        text = {SIGNAL: word, NO_SIGNAL: "-", UNKNOWN: "?"}.get(f, f)
    else:
        text = {PASS: "pass", FAIL: "FAIL", BLOCKED: "BLOCKED", UNKNOWN: "?"}.get(f, f)
        if agg.check_id in beta:
            text += " (beta)"
    if len(agg.statuses) > 1 and agg.run_agreement < 1:
        text += "*"
    return text


def report_md(summaries: list[StoreSummary], runs: list[dict[str, Any]], public: bool, beta: set[int]) -> str:
    head = ["Store", "Platform"] + [f"{cid} {SHORT[cid]}" for cid in CHECK_NAMES] + ["Score", "Runs", "Sec/run"]
    lines = ["| " + " | ".join(head) + " |", "|" + "---|" * len(head)]
    for s in summaries:
        name = s.label if public else f"{s.row.brand} ({s.domain or s.row.url})"
        runs_n = len(s.seconds)
        sec = f"{sum(s.seconds) / runs_n:.0f}" if runs_n else "-"
        cells = [name, s.platform] + [_cell(s.aggs[c], beta) for c in CHECK_NAMES] + [s.score_text(beta), str(runs_n), sec]
        lines.append("| " + " | ".join(cells) + " |")
    run_ids = ", ".join(r["run_id"] for r in runs) or "none"
    all_secs = [x for s in summaries for x in s.seconds]
    avg = f"{sum(all_secs) / len(all_secs):.0f}" if all_secs else "-"
    notes = [
        "",
        f"Runs used: {len(runs)} ({run_ids}). A check fails only if it fails in 2 of 3 runs. "
        "`*` = the runs did not all agree. `?` = unknown (never counts as a fail). "
        "BLOCKED = the store refused our agent; it counts as evaluated, not passed.",
        f"Score = passes / checks evaluated, with coverage. Check 8 is a signal, not scored: "
        f"\"{config.OTP_LABEL}\". Check 9 (UCP) is a signal too: the store publishes a checkout API "
        f"profile for agents. Average seconds per store per run: {avg}.",
    ]
    if beta:
        notes.append(f"Beta checks left out of the score: {', '.join(str(b) for b in sorted(beta))}.")
    return "\n".join(lines + notes) + "\n"


def run_agreement_table(summaries: list[StoreSummary]) -> str:
    """How often the runs agree with the final result, per check."""
    lines = ["| Check | Store-checks | All runs agree | Mean agreement |", "|---|---|---|---|"]
    for cid in CHECK_NAMES:
        aggs = [s.aggs[cid] for s in summaries if s.aggs[cid].statuses]
        if not aggs:
            continue
        full = sum(a.run_agreement == 1 for a in aggs)
        mean = sum(a.run_agreement for a in aggs) / len(aggs)
        lines.append(f"| {cid} {CHECK_NAMES[cid]} | {len(aggs)} | {full} | {mean:.0%} |")
    return "\n".join(lines) + "\n"


# ---------- hand-check sheet ----------

HOW_TO = {
    1: "view-source: each URL. Real page HTML (product name, price) = pass. A 'checking your browser' or access denied page = fail.",
    2: "view-source: each product URL, Ctrl+F 'ld+json' or 'itemtype'. A schema.org Product or ProductGroup on 2 of 3 pages = pass.",
    3: "view-source: each product URL, Ctrl+F the price or the currency sign. Price and currency in the source (schema, meta tag or text) on 2 of 3 pages = pass.",
    4: "view-source: each product URL, Ctrl+F 'availability', 'in stock', 'sold out'. Stock stated on 2 of 3 pages = pass.",
    5: "view-source: each product URL with sizes or colours. Each size or colour states if it is available (offers per variant, or options marked sold out) = pass. No sizes or colours = unknown.",
    6: "Open the shipping and returns pages. Returns page gives a number of days AND shipping page gives a cost or delivery time, as text (not PDF or image) = pass.",
    7: "view-source: the listing URL. More than half of the first 8 product cards show price and stock or sizes in the source = pass.",
    8: "Add any product to cart, go to checkout, stop before paying. Asked for a phone number and a one-time code = otp. Not asked = no_otp.",
}
HOW_TO[9] = ("Open https://<store>/.well-known/ucp in a browser. JSON with a \"ucp\" key = signal. "
             "A 404 or a normal page = no_signal.")
ALLOWED = {**{c: "pass / fail / unknown" for c in SCORED_CHECKS}, 8: "otp / no_otp / unknown",
           9: "signal / no_signal / unknown"}


def _where(s: StoreSummary, cid: int) -> str:
    latest = s.latest
    home = f"https://{s.domain}/" if s.domain else s.row.url
    if latest is None:
        return home
    products = " ".join(latest.product_urls)
    if cid == 1:
        return f"{home} {products}".strip()
    if cid in (2, 3, 4, 5):
        return products or "(no product page was found)"
    if cid == 6:
        return " ".join(latest.policy_urls) or f"{home} (look for shipping and returns links in the footer)"
    if cid == 7:
        return latest.listing_url or "(no listing page was found)"
    if cid == 9:
        return f"{home.rstrip('/')}{config.UCP_PATH}"
    return home


def write_handcheck(summaries: list[StoreSummary], path: Path) -> Path:
    """Blind sheet: the tool's answer is not shown. Never overwrites a sheet you started filling."""
    if path.exists():
        with path.open(encoding="utf-8-sig", newline="") as fh:
            if any((r.get("my_result") or "").strip() for r in csv.DictReader(fh)):
                path = path.with_name(path.stem + "_new.csv")
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8-sig", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["brand", "domain", "check_id", "check", "where_to_look", "how_to_check", "allowed", "my_result", "my_note"])
        for s in summaries:
            for cid in CHECK_NAMES:
                w.writerow([s.row.brand, s.domain, cid, CHECK_NAMES[cid], _where(s, cid), HOW_TO[cid], ALLOWED[cid], "", ""])
    return path


# ---------- agreement: tool vs your hand check ----------

_HAND_MAP = {
    "pass": PASS, "p": PASS, "yes": PASS, "fail": FAIL, "f": FAIL, "no": FAIL,
    "otp": SIGNAL, "no_otp": NO_SIGNAL, "no otp": NO_SIGNAL, "nootp": NO_SIGNAL,
    # The sheet asks for otp / no_otp, but the report prints "signal". Accept both words.
    "signal": SIGNAL, "no_signal": NO_SIGNAL, "no signal": NO_SIGNAL, "nosignal": NO_SIGNAL,
}


@dataclass
class AgreementResult:
    per_check: dict[int, tuple[int, int]]  # check -> (agreed, compared)
    disagreements: list[tuple[str, int, str, str, str]]  # brand, check, tool, hand, tool reason
    overall: tuple[int, int]

    def pct(self, cid: int) -> float | None:
        a, n = self.per_check.get(cid, (0, 0))
        return a / n if n else None

    @property
    def overall_pct(self) -> float | None:
        a, n = self.overall
        return a / n if n else None


def agreement(summaries: list[StoreSummary], handcheck: Path) -> AgreementResult:
    by_key = {(s.row.brand, c): s.aggs[c] for s in summaries for c in s.aggs}
    per: dict[int, list[int]] = {c: [0, 0] for c in CHECK_NAMES}
    dis = []
    with handcheck.open(encoding="utf-8-sig", newline="") as fh:
        for r in csv.DictReader(fh):
            hand_raw = (r.get("my_result") or "").strip().lower()
            hand = _HAND_MAP.get(hand_raw)
            try:
                cid = int(r.get("check_id") or 0)
            except ValueError:
                continue
            agg = by_key.get((r.get("brand", ""), cid))
            if hand is None or agg is None or agg.final == UNKNOWN:
                continue
            tool = FAIL if agg.final == BLOCKED else agg.final
            per[cid][1] += 1
            if tool == hand:
                per[cid][0] += 1
            else:
                dis.append((r.get("brand", ""), cid, agg.final, hand_raw, agg.latest_reason))
    agreed = sum(v[0] for v in per.values())
    compared = sum(v[1] for v in per.values())
    return AgreementResult({c: (v[0], v[1]) for c, v in per.items()}, dis, (agreed, compared))


def agreement_md(res: AgreementResult) -> str:
    lines = ["| Check | Compared | Agreed | Agreement | Verdict |", "|---|---|---|---|---|"]
    for cid in CHECK_NAMES:
        a, n = res.per_check.get(cid, (0, 0))
        pct = res.pct(cid)
        if pct is None:
            verdict = "not compared"
        elif pct < config.GATE_PER_CHECK:
            verdict = "under 80%: fix it or mark it beta"
        else:
            verdict = "ok"
        lines.append(f"| {cid} {CHECK_NAMES[cid]} | {n} | {a} | {'-' if pct is None else f'{pct:.0%}'} | {verdict} |")
    op = res.overall_pct
    gate = "-" if op is None else ("PASS" if op >= config.GATE_OVERALL else "FAIL")
    lines.append("")
    lines.append(f"Overall: {res.overall[0]} of {res.overall[1]} agree ({'-' if op is None else f'{op:.0%}'}). Gate is 90%: {gate}.")
    lines.append("Rows where either side is unknown or blank are left out. BLOCKED from the tool counts as fail.")
    if res.disagreements:
        lines += ["", "Disagreements:", "", "| Store | Check | Tool | You | Tool's reason |", "|---|---|---|---|---|"]
        for brand, cid, tool, hand, reason in res.disagreements:
            lines.append(f"| {brand} | {cid} | {tool} | {hand} | {reason.replace('|', '/')[:160]} |")
    return "\n".join(lines) + "\n"

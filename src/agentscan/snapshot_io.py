"""Save a scan's pages as test fixtures, and load them back.

Fixtures are the exact bytes our declared agent received. Emails and phone numbers are masked
before saving. Store pages can still hold reviewer names, so real-store fixtures live in
tests/fixtures/real/, which is gitignored until someone has read them.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from .checks import Snapshot, run_checks
from .models import Resp, StoreRow
from .robots import Robots

_EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
_PHONE = re.compile(r"(?<![\w/=.-])(?:\+91[\s-]?|0)?[6-9]\d{4}[\s-]?\d{5}(?![\w-])")
_KEEP_HEADERS = ("content-type", "server", "x-shopid", "x-shopify-stage", "cf-mitigated", "cf-ray", "x-wix-request-id", "location", "retry-after")


def scrub(text: str) -> str:
    text = _EMAIL.sub("email@example.invalid", text)
    # Every digit becomes 9, so lengths and JSON stay valid.
    return _PHONE.sub(lambda m: re.sub(r"\d", "9", m.group(0)), text)


def _entry(r: Resp | None, folder: Path, name: str) -> dict[str, Any] | None:
    if r is None:
        return None
    file = None
    if r.text:
        file = f"{name}.html"
        (folder / file).write_text(scrub(r.text), encoding="utf-8")
    return {
        "url": r.url,
        "final_url": r.final_url,
        "status": r.status,
        "content_type": r.content_type,
        "headers": {k: v for k, v in r.headers.items() if k in _KEEP_HEADERS},
        "file": file,
        "skipped": r.skipped,
        "error": r.error,
        "block_vendor": r.block_vendor,
        "block_reason": r.block_reason,
        "title": r.memo.get("title", ""),
        "via": r.memo.get("via", ""),
    }


def save_snapshot(snap: Snapshot, folder: Path) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    manifest = {
        "base": snap.base,
        "platform": snap.platform,
        "row": {"brand": "fixture", "url": snap.base, "category": snap.row.category},
        "robots": _entry(snap.robots_resp, folder, "robots") if snap.robots_resp else None,
        "home": _entry(snap.home, folder, "home"),
        "products": [_entry(r, folder, f"product_{i}") for i, r in enumerate(snap.products, 1)],
        "policies": {
            kind: [_entry(r, folder, f"{kind}_{i}") for i, r in enumerate(rs, 1)] for kind, rs in snap.policies.items()
        },
        "listing": _entry(snap.listing, folder, "listing"),
        "ucp": _entry(snap.ucp, folder, "ucp"),
        "product_note": snap.product_note,
        "listing_note": snap.listing_note,
    }
    # Results at save time. Tests check that the code still gives these. Hand-check them once.
    manifest["expected"] = {str(c.check_id): c.status for c in run_checks(load_snapshot_from(manifest, folder))}
    (folder / "manifest.json").write_text(json.dumps(manifest, indent=1), encoding="utf-8")
    return folder / "manifest.json"


def _resp(e: dict[str, Any] | None, folder: Path) -> Resp | None:
    if e is None:
        return None
    text = (folder / e["file"]).read_text(encoding="utf-8") if e.get("file") else ""
    r = Resp(
        url=e["url"],
        status=e.get("status"),
        final_url=e.get("final_url") or e["url"],
        headers=e.get("headers") or {},
        text=text,
        content_type=e.get("content_type") or "",
        error=e.get("error"),
        skipped=e.get("skipped"),
        block_vendor=e.get("block_vendor"),
        block_reason=e.get("block_reason"),
    )
    if e.get("title"):
        r.memo["title"] = e["title"]
    if e.get("via"):
        r.memo["via"] = e["via"]
    return r


def load_snapshot_from(manifest: dict[str, Any], folder: Path) -> Snapshot:
    robots_resp = _resp(manifest.get("robots"), folder)
    if robots_resp is not None and robots_resp.status == 200 and not robots_resp.blocked:
        robots = Robots.parse(robots_resp.text)
    else:
        robots = Robots.allow_all()
    row = StoreRow(**manifest["row"])
    return Snapshot(
        row=row,
        base=manifest["base"],
        platform=manifest["platform"],
        robots=robots,
        robots_resp=robots_resp,
        home=_resp(manifest.get("home"), folder),
        products=[r for r in (_resp(e, folder) for e in manifest.get("products", [])) if r is not None],
        product_note=manifest.get("product_note", ""),
        policies={k: [r for r in (_resp(e, folder) for e in v) if r is not None] for k, v in manifest.get("policies", {}).items()},
        listing=_resp(manifest.get("listing"), folder),
        ucp=_resp(manifest.get("ucp"), folder),
        listing_note=manifest.get("listing_note", ""),
    )


def load_snapshot(folder: Path) -> tuple[Snapshot, dict[str, str]]:
    manifest = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
    return load_snapshot_from(manifest, folder), manifest.get("expected", {})

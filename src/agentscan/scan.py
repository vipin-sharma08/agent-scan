"""Scan one store: fetch the pages, then run the checks on what was fetched."""

from __future__ import annotations

import time
import traceback
from concurrent.futures import ThreadPoolExecutor
from typing import Callable
from urllib.parse import urlsplit

from . import config
from .checks import Snapshot, listing_cards, policy_text_ok, run_checks
from .detect import detect_platform
from .discover import (
    Candidate,
    evenly_spaced,
    from_links,
    from_products_json,
    listing_candidates_from_links,
    listing_urls,
    looks_like_product_url,
    parse_sitemap,
    pick_child_sitemaps,
    fallback_policy_candidates,
    policy_candidates,
    rank_candidates,
    search_word,
)
from .fetcher import FetcherLike, host_of, now_iso
from .htmlx import extract_links, main_text, page_title
from .models import UNKNOWN, CheckResult, Resp, StoreRow, StoreScan


def base_of(url: str) -> str:
    url = url.strip()
    if "://" not in url:
        url = "https://" + url
    parts = urlsplit(url)
    return f"{parts.scheme}://{parts.netloc.lower()}"


class _Counter:
    """Counts the page requests made for one store."""

    def __init__(self, fetcher: FetcherLike):
        self.fetcher = fetcher
        self.n = 0

    def get(self, url: str) -> Resp:
        r = self.fetcher.get(url)
        if not r.skipped:  # a URL robots.txt or the never-path rule kept us from is not a request
            self.n += 1
        return r


def _sample_products(get, snap: Snapshot, notes: list[str], pages: int = config.PAGES_PER_STORE) -> list[Candidate]:
    base, home = snap.base, snap.home
    cands: list[Candidate] = []
    if snap.platform == "Shopify":
        pj = get(f"{base}/products.json?limit=60")
        if pj.status == 200 and not pj.blocked:
            cands = rank_candidates(from_products_json(pj.text, base))
        if not cands:
            notes.append(f"products.json gave no products ({pj.short()})")
    if not cands:
        sitemaps = [u for u in (snap.robots.sitemaps if snap.robots else []) if host_of(u) == host_of(base)]
        first = sitemaps[0] if sitemaps else f"{base}/sitemap.xml"
        sm = get(first)
        sitemap_pages: list[str] = []
        if sm.status == 200 and not sm.blocked:
            sitemap_pages, children = parse_sitemap(sm.text)
            for child in pick_child_sitemaps(children):
                cr = get(child)
                if cr.status == 200 and not cr.blocked:
                    sitemap_pages += parse_sitemap(cr.text)[0]
        product_pages = [u for u in sitemap_pages if host_of(u) == host_of(base) and looks_like_product_url(u)]
        cands = [Candidate(url=u) for u in evenly_spaced(product_pages, pages * 3)]
        if not cands:
            notes.append(f"sitemap gave no product pages ({sm.short()})")
    if not cands and home is not None and home.real_html:
        cands = from_links(extract_links(home.text, base), base)
        if not cands:
            notes.append("home page links no product pages")
    return cands


def _fetch_products(get, cands: list[Candidate], pages: int = config.PAGES_PER_STORE) -> list[Resp]:
    """Fetch up to `pages` product pages. A 404 or a non-HTML page is replaced by the next candidate.
    A block, a timeout or a robots skip is kept, because that is a result."""
    out: list[Resp] = []
    tries = 0
    for c in cands:
        if len(out) >= pages or tries >= pages * 2:
            break
        r = get(c.url)
        tries += 1
        if r.status in (404, 410) or (r.status == 200 and not r.blocked and not r.real_html):
            continue
        r.memo["title"] = c.title
        out.append(r)
    return out


def _fetch_policies(get, snap: Snapshot) -> dict[str, list[Resp]]:
    links = extract_links(snap.home.text, snap.base) if snap.home and snap.home.real_html else []
    for r in snap.products:
        if r.real_html:
            links += extract_links(r.text, snap.base)
    cands = policy_candidates(links, snap.base)
    fetched: dict[str, list[Resp]] = {"shipping": [], "returns": []}
    seen: dict[str, Resp] = {}

    def one(url: str) -> Resp:
        if url.lower().endswith(".pdf"):
            return Resp(url=url, skipped="pdf")
        if url not in seen:
            seen[url] = get(url)
        return seen[url]

    for kind in ("shipping", "returns"):
        for url in cands.get(kind, []):
            r = one(url)
            fetched[kind].append(r)
            if r.real_html and policy_text_ok(kind, main_text(r.text))[0]:
                break  # good enough, no need to fetch the second link
        if cands.get(kind):
            continue
        # No shipping or returns link at all: a real agent would try the FAQ, Terms or Legal page.
        # Pages robots.txt keeps us out of do not count toward the limit.
        read = 0
        for label, url in fallback_policy_candidates(links, snap.base):
            if read >= config.POLICY_FALLBACK_PAGES:
                break
            r = one(url)
            r.memo["via"] = label
            fetched[kind].append(r)
            if r.skipped:
                continue
            read += 1
            if r.real_html and policy_text_ok(kind, main_text(r.text), strict=True)[0]:
                break
    return fetched


def _fetch_listing(get, snap: Snapshot, notes: list[str]) -> Resp | None:
    title = ""
    if snap.products:
        title = snap.products[0].memo.get("title") or page_title(snap.products[0].text)
    word = search_word(title)
    last = None
    blocked: Resp | None = None
    links = extract_links(snap.home.text, snap.base) if snap.home and snap.home.real_html else []
    # The parent folder of the product URLs is a listing page on Wix (/product-page) but not
    # on Shopify or WooCommerce, where /products is not a page at all. Only offer it elsewhere.
    parents = [] if snap.platform in ("Shopify", "WooCommerce") else [r.url for r in snap.products]
    from_site = listing_candidates_from_links(links, snap.base, parents)
    # Search first, because a store's own search is the page CartTrace says agents land on.
    # Then the listings the store links to, and only then the remaining guessed paths.
    guesses = listing_urls(snap.platform, snap.base, word)
    order = guesses[:1] + from_site + guesses[1:]
    tried: set[str] = set()
    fetched = 0
    for url in order:
        if url in tried or fetched >= config.LISTING_TRIES:
            continue
        tried.add(url)
        r = get(url)
        if not r.skipped:  # a page robots.txt keeps us from does not use up a try
            fetched += 1
        path = urlsplit(url).path + (("?" + urlsplit(url).query) if urlsplit(url).query else "")
        if r.skipped:
            notes.append(f"{path} not requested ({r.skipped})")
            continue
        if r.blocked:
            # One blocked listing page is not the end of the search. Shopify rate limits
            # /search hard, and the store's collections usually answer fine. Keep the
            # blocked response in case every candidate is blocked: then it is the result.
            notes.append(f"{path} was blocked ({r.short()})")
            blocked = blocked or r
            continue
        n = len(listing_cards(r.text, snap.base)) if r.real_html else 0
        if n >= config.LISTING_MIN_CARDS:
            if notes:
                snap.listing_note = "; ".join(notes) + f"; used {path}"
            return r
        notes.append(f"{path} gave {n} product cards ({r.short()})")
        last = r
    snap.listing_note = "; ".join(notes)
    # A page we could read beats a block, and a block beats a 404 on a path we guessed:
    # being refused is a fact about the store, a missing guessed path is not.
    if last is not None and last.real_html:
        return last
    return blocked or last


def scan_store(fetcher: FetcherLike, row: StoreRow, run_id: str,
               pages: int = config.PAGES_PER_STORE) -> tuple[StoreScan, Snapshot]:
    t0 = time.monotonic()
    started = now_iso()
    get = _Counter(fetcher)
    notes: list[str] = []
    base = base_of(row.url)
    snap = Snapshot(row=row, base=base)
    snap.robots, snap.robots_resp = fetcher.robots_for(base)
    snap.home = get.get(base + "/")

    # Follow a host change (example.com -> www.example.com) for the rest of the scan.
    final_host = host_of(snap.home.final_url or base)
    if snap.home.real_html and final_host and final_host != host_of(base):
        base = f"{urlsplit(snap.home.final_url).scheme}://{final_host}"
        snap.base = base
        snap.robots, snap.robots_resp = fetcher.robots_for(base)
        notes.append(f"home redirects to {final_host}")

    home = snap.home
    snap.platform = detect_platform(home.headers, home.text if home.real_html else "")

    if home.real_html:
        cands = _sample_products(get.get, snap, notes, pages)
        snap.products = _fetch_products(get.get, cands, pages)
        if not snap.products:
            snap.product_note = "; ".join(notes) or "no product page found"
        snap.policies = _fetch_policies(get.get, snap)
        listing_notes: list[str] = []
        snap.listing = _fetch_listing(get.get, snap, listing_notes)
        snap.ucp = get.get(base + config.UCP_PATH)

    checks = run_checks(snap)
    scan = StoreScan(
        brand=row.brand,
        domain=host_of(base),
        run_id=run_id,
        platform=snap.platform,
        started_at=started,
        seconds=round(time.monotonic() - t0, 1),
        requests=get.n,
        checks=checks,
        product_urls=[r.url for r in snap.products],
        listing_url=snap.listing.url if snap.listing else "",
        policy_urls=[r.url for rs in snap.policies.values() for r in rs],
        ai_robots=checks[0].info.get("ai_robots", {}),
        notes=notes,
    )
    return scan, snap


def crashed_scan(row: StoreRow, run_id: str, exc: BaseException) -> StoreScan:
    from .checks import CHECKS

    why = f"scan crashed: {type(exc).__name__}: {exc}"
    return StoreScan(
        brand=row.brand,
        domain=host_of(base_of(row.url)),
        run_id=run_id,
        platform="unknown",
        started_at=now_iso(),
        seconds=0.0,
        requests=0,
        checks=[CheckResult(cid, key, name, UNKNOWN, why) for cid, key, name, _ in CHECKS],
        notes=[traceback.format_exc(limit=3)],
    )


def scan_all(
    fetcher: FetcherLike,
    rows: list[StoreRow],
    run_id: str,
    workers: int = config.WORKERS,
    on_done: Callable[[StoreScan], None] | None = None,
    pages: int = config.PAGES_PER_STORE,
) -> list[StoreScan]:
    """Scan stores in parallel. Each host still gets at most one request per MIN_GAP_S."""

    def one(row: StoreRow) -> StoreScan:
        try:
            scan, _ = scan_store(fetcher, row, run_id, pages)
        except Exception as exc:  # keep going, record the crash
            scan = crashed_scan(row, run_id, exc)
        if on_done:
            on_done(scan)
        return scan

    with ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
        return list(pool.map(one, rows))

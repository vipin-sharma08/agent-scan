"""Find the pages to test: product pages, policy pages and a listing page."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from urllib.parse import urljoin, urlsplit

from . import config
from .htmlx import Link

_SKIP = re.compile(config.SKIP_PRODUCT_RE, re.IGNORECASE)
_SIZE_OPTION = re.compile(r"size|colou?r|shade|fit|variant|weight|flavou?r|pack", re.IGNORECASE)
# Wix uses /product-page/<slug>; Shopify /products/<handle>; others /p/, /item/, /shop/<cat>/<slug>.
_PRODUCT_PATH = re.compile(r"/(?:products?|product-page|p|item|shop/[^/]+)/[^/?#]+|/[^/?#]+/dp/?$", re.IGNORECASE)
# A blog post about a product (/blog/product/<post>) is not a product page. Seen on a pilot store, 4 Dec 2026.
_NOT_PRODUCT_DIR = re.compile(r"/(?:blogs?|news|articles?|journal|stories|magazine|press)/", re.IGNORECASE)
_STOP_WORDS = {
    "with", "from", "that", "this", "your", "pack", "combo", "free", "men", "women", "for", "and", "the",
    "set", "new", "best", "plus", "size", "oil", "spf",
}


@dataclass
class Candidate:
    url: str
    title: str = ""
    n_variants: int = 0
    has_size_or_colour: bool = False


def is_skipped(text: str) -> bool:
    return bool(_SKIP.search(text))


# ---------- Shopify /products.json ----------


def from_products_json(text: str, base: str) -> list[Candidate]:
    try:
        data = json.loads(text)
    except (json.JSONDecodeError, ValueError):
        return []
    items = data.get("products") if isinstance(data, dict) else None
    out = []
    for p in items or []:
        if not isinstance(p, dict) or not p.get("handle"):
            continue
        title = str(p.get("title", ""))
        meta = f"{title} {p.get('product_type', '')} {p.get('handle', '')}"
        if is_skipped(meta):
            continue
        options = p.get("options") or []
        names = [str(o.get("name", "")) if isinstance(o, dict) else str(o) for o in options]
        out.append(
            Candidate(
                url=urljoin(base, f"/products/{p['handle']}"),
                title=title,
                n_variants=len(p.get("variants") or []),
                has_size_or_colour=any(_SIZE_OPTION.search(n) and n.lower() != "title" for n in names),
            )
        )
    return out


def rank_candidates(cands: list[Candidate]) -> list[Candidate]:
    """Prefer products with size or colour options, then more than one variant. Stable otherwise."""
    keyed = sorted(
        enumerate(cands),
        key=lambda ic: (not ic[1].has_size_or_colour, ic[1].n_variants <= 1, ic[0]),
    )
    return [c for _, c in keyed]


# ---------- sitemaps ----------


def parse_sitemap(xml: str) -> tuple[list[str], list[str]]:
    """Return (page urls, child sitemap urls)."""
    locs = re.findall(r"<loc>\s*(?:<!\[CDATA\[)?\s*([^<\]\s]+)\s*(?:\]\]>)?\s*</loc>", xml, re.IGNORECASE)
    if "<sitemapindex" in xml.lower():
        return [], locs
    return locs, []


def looks_like_product_url(url: str) -> bool:
    path = urlsplit(url).path
    return bool(_PRODUCT_PATH.search(path)) and not is_skipped(path) and not _NOT_PRODUCT_DIR.search(path)


def pick_child_sitemaps(children: list[str], limit: int = 2) -> list[str]:
    products = [c for c in children if "product" in c.lower()]
    return (products or children)[:limit]


def evenly_spaced(urls: list[str], n: int) -> list[str]:
    """Spread picks across the list, so we do not only take the oldest or newest items."""
    if len(urls) <= n:
        return urls
    step = len(urls) / n
    return [urls[int(i * step)] for i in range(n)]


def from_links(links: list[Link], base: str) -> list[Candidate]:
    host = urlsplit(base).netloc
    seen: dict[str, Candidate] = {}
    for link in links:
        parts = urlsplit(link.href)
        if parts.netloc != host or not looks_like_product_url(link.href) or is_skipped(link.text):
            continue
        url = f"{parts.scheme}://{parts.netloc}{parts.path}"
        seen.setdefault(url, Candidate(url=url, title=link.text))
    return list(seen.values())


# ---------- policy pages ----------

_SHIPPING = re.compile(r"shipping|delivery|dispatch", re.IGNORECASE)
_RETURNS = re.compile(r"return|refund|exchange|cancellation", re.IGNORECASE)

# Theme and asset files are never a policy page. Shopify serves them from /cdn/.
_ASSET_PATH = re.compile(r"^/cdn/", re.IGNORECASE)
# Every Indian company publishes an "annual return". It is a filing, not a returns policy.
_NOT_A_POLICY = re.compile(r"annual[-_ ]?returns?", re.IGNORECASE)


def policy_candidates(links: list[Link], base: str) -> dict[str, list[str]]:
    """Pick up to 2 links each for shipping and returns, best first.

    Best means: a /policies/ page, then footer links, then a match in the address, then a match in the text.
    Theme assets under /cdn/ and anything that looks like an annual return filing are left out.
    """
    host = urlsplit(base).netloc
    scored: dict[str, list[tuple[int, str]]] = {"shipping": [], "returns": []}
    for link in links:
        parts = urlsplit(link.href)
        if parts.netloc != host:
            continue
        path = parts.path.lower()
        if _ASSET_PATH.search(path):
            continue
        for kind, rx in (("shipping", _SHIPPING), ("returns", _RETURNS)):
            in_path = bool(rx.search(path))
            in_text = bool(rx.search(link.text))
            if not (in_path or in_text):
                continue
            if _NOT_A_POLICY.search(path) or _NOT_A_POLICY.search(link.text):
                continue
            score = ((4 if "/policies/" in path else 0) + (2 if link.in_footer else 0)
                     + (2 if in_path else 0) + (1 if in_text else 0))
            url = f"{parts.scheme}://{parts.netloc}{parts.path}"
            scored[kind].append((score, url))
    out: dict[str, list[str]] = {}
    for kind, items in scored.items():
        ranked: list[str] = []
        for _, url in sorted(items, key=lambda x: -x[0]):
            if url not in ranked:
                ranked.append(url)
        out[kind] = ranked[:2]
    return out


_FALLBACK = (("FAQ", re.compile(r"\bfaqs?\b|frequently asked", re.IGNORECASE)),
             ("Terms", re.compile(r"\bterms\b", re.IGNORECASE)),
             ("Legal", re.compile(r"\blegal\b", re.IGNORECASE)))


def fallback_policy_candidates(links: list[Link], base: str) -> list[tuple[str, str]]:
    """FAQ, then Terms, then Legal links on the store's own site, as (label, url).

    Used only when the store links no shipping or returns page.
    """
    host = urlsplit(base).netloc
    found: dict[str, tuple[int, int, str]] = {}
    for link in links:
        parts = urlsplit(link.href)
        if parts.netloc != host:
            continue
        url = f"{parts.scheme}://{parts.netloc}{parts.path}"
        for rank, (label, rx) in enumerate(_FALLBACK):
            if rx.search(link.text) or rx.search(parts.path.replace("-", " ").replace("_", " ")):
                key = (rank, 0 if link.in_footer else 1, label)
                if url not in found or key < found[url]:
                    found[url] = key
                break
    ordered = sorted(found.items(), key=lambda kv: kv[1][:2])
    return [(key[2], url) for url, key in ordered]


# ---------- listing page ----------


def search_word(title: str) -> str:
    words = [w for w in re.findall(r"[A-Za-z]{4,}", title) if w.lower() not in _STOP_WORDS]
    return max(words, key=len).lower() if words else "tee"


_LISTING_TEXT = re.compile(
    r"\b(shop\s*(all|now)?|all\s+products|our\s+products|store|collections?|catalogue|catalog)\b",
    re.IGNORECASE,
)
_LISTING_PATH = re.compile(r"^/(shop|store|collections?|category|categories|product-category|catalogue|catalog)(/|$)", re.IGNORECASE)


def listing_candidates_from_links(links: list[Link], base: str, product_urls: list[str]) -> list[str]:
    """Listing pages the store itself links to, best first.

    A guessed path only works on Shopify and WooCommerce. Everywhere else a real agent
    would follow a "Shop" link, so we do that instead of guessing more paths.
    The parent folder of the product URLs is tried too, since many platforms list there.
    """
    host = urlsplit(base).netloc
    scored: list[tuple[int, str]] = []
    seen: set[str] = set()
    for link in links:
        parts = urlsplit(link.href)
        if parts.netloc != host or looks_like_product_url(link.href):
            continue
        path = parts.path
        if path in ("", "/"):
            continue
        in_path = bool(_LISTING_PATH.search(path))
        in_text = bool(_LISTING_TEXT.search(link.text))
        if not (in_path or in_text):
            continue
        url = f"{parts.scheme}://{parts.netloc}{path}"
        if url in seen:
            continue
        seen.add(url)
        # Shallow paths first: /shop beats /shop/winter/gloves.
        scored.append(((2 if in_path else 0) + (1 if in_text else 0) - path.count("/"), url))
    out = [u for _, u in sorted(scored, key=lambda x: -x[0])]
    for purl in product_urls:  # /product-page/x -> /product-page
        parent = urlsplit(purl).path.rsplit("/", 1)[0]
        if parent and parent != "/":
            cand = f"{urlsplit(base).scheme}://{host}{parent}"
            if cand not in out:
                out.append(cand)
    return out


def listing_urls(platform: str, base: str, word: str) -> list[str]:
    """Search first, then a listing of everything. Robots.txt decides which one we may fetch."""
    if platform == "Shopify":
        return [f"{base}/search?q={word}&type=product", f"{base}/collections/all"]
    if platform == "WooCommerce":
        return [f"{base}/?s={word}&post_type=product", f"{base}/shop/"]
    return [f"{base}/search?q={word}", f"{base}/collections/all", f"{base}/shop", f"{base}/products"]

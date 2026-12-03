"""Tests for the fixes found by reading real store HTML in stage 2.

Three bugs, all seen on the one non-Shopify store in the pilot list:
  1. its product URLs are /product-page/<slug>, which looks_like_product_url missed,
  2. its listing page was guessed at four paths that all 404, so check 7 was never judged,
  3. scan had no way to sample more than 3 product pages (needed for the deep pass).
"""

from __future__ import annotations

import json

import httpx
import pytest

from agentscan import config
from agentscan.discover import (
    listing_candidates_from_links,
    looks_like_product_url,
    parse_sitemap,
)
from agentscan.fetcher import Fetcher
from agentscan.htmlx import Link
from agentscan.models import FAIL, PASS, StoreRow
from agentscan.scan import scan_store

BASE = "https://shop.example.in"


# ---------- 1. product URL shapes ----------


@pytest.mark.parametrize("path", [
    "/product-page/6-pack-cage-free",   # Wix
    "/products/linen-shirt",            # Shopify
    "/product/linen-shirt",
    "/p/linen-shirt",
    "/item/linen-shirt",
    "/shop/shirts/linen-shirt",
])
def test_product_url_shapes_are_recognised(path):
    assert looks_like_product_url(BASE + path)


@pytest.mark.parametrize("path", [
    "/pages/faq",
    "/collections/all",
    "/product-page",          # the listing folder itself, not a product
    "/products/gift-card",    # skipped on purpose
    "/blogs/news/why-eggs",
])
def test_non_product_urls_are_not_recognised(path):
    assert not looks_like_product_url(BASE + path)


WIX_SITEMAP = """<?xml version="1.0" encoding="UTF-8"?>
<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9" generatedBy="WIX">
<url><loc>https://shop.example.in/product-page/6-pack-cage-free</loc></url>
<url><loc>https://shop.example.in/product-page/10-pack-jumbo-eggs</loc></url>
<url><loc>https://shop.example.in/product-page/30-pack-farm-white</loc></url>
</urlset>"""


def test_wix_sitemap_yields_product_pages():
    pages, children = parse_sitemap(WIX_SITEMAP)
    assert children == []
    assert [u for u in pages if looks_like_product_url(u)] == [
        "https://shop.example.in/product-page/6-pack-cage-free",
        "https://shop.example.in/product-page/10-pack-jumbo-eggs",
        "https://shop.example.in/product-page/30-pack-farm-white",
    ]


# ---------- 2. listing page from the store's own links ----------


def _link(href: str, text: str = "", footer: bool = False) -> Link:
    return Link(href=BASE + href, text=text, in_footer=footer)


def test_listing_candidates_follow_a_shop_link():
    links = [_link("/pages/about", "About us"), _link("/our-store", "Shop all")]
    assert listing_candidates_from_links(links, BASE, []) == [BASE + "/our-store"]


def test_listing_candidates_prefer_shallow_paths():
    links = [_link("/shop/winter/gloves", "Gloves"), _link("/shop", "Shop")]
    got = listing_candidates_from_links(links, BASE, [])
    assert got[0] == BASE + "/shop"


def test_listing_candidates_skip_product_pages():
    links = [_link("/product-page/6-pack-cage-free", "Shop this egg")]
    assert listing_candidates_from_links(links, BASE, []) == []


def test_listing_candidates_add_the_product_parent_folder():
    got = listing_candidates_from_links([], BASE, [BASE + "/product-page/6-pack-cage-free"])
    assert got == [BASE + "/product-page"]


def test_listing_candidates_stay_on_the_store_host():
    links = [Link(href="https://other.example.com/shop", text="Shop", in_footer=False)]
    assert listing_candidates_from_links(links, BASE, []) == []


# ---------- 3. a whole scan of a Wix-shaped store ----------


def _html(body: str) -> httpx.Response:
    return httpx.Response(
        200,
        text="<!doctype html><html><head><title>Eggs</title></head><body>" + body
             + "<p>" + "filler text " * 60 + "</p></body></html>",
        headers={"content-type": "text/html; charset=utf-8"},
    )


def _product(slug: str, stock: str = "InStock") -> httpx.Response:
    return _html(
        f'<main><h1>{slug}</h1><div class="price">Rs. 299.00</div>'
        f'<script type="application/ld+json">{{"@context":"https://schema.org","@type":"Product",'
        f'"name":"{slug}","offers":{{"@type":"Offer","price":"299.00","priceCurrency":"INR",'
        f'"availability":"https://schema.org/{stock}"}}}}</script>'
        '<a href="/our-store">Shop all</a></main>'
    )


def _card(slug: str) -> str:
    """One listing card: link, price and stock, the facts check 7 looks for."""
    return (f'<div class="grid-product"><a href="/product-page/{slug}">{slug}</a>'
            '<span class="price">Rs. 299.00</span><span>In stock</span></div>')


def _wix_routes() -> dict[str, httpx.Response]:
    slugs = [f"pack-{i}" for i in range(1, 13)]
    locs = "".join(f"<url><loc>{BASE}/product-page/{s}</loc></url>" for s in slugs)
    routes = {
        "/robots.txt": httpx.Response(200, text="User-agent: *\nDisallow:\nSitemap: " + BASE + "/sitemap.xml\n"),
        "/": _html('<main><h1>Eggs</h1><a href="/our-store">Shop all</a>'
                   '<a href="/shipping">Shipping policy</a><a href="/returns">Return policy</a></main>'),
        "/sitemap.xml": httpx.Response(
            200,
            text='<?xml version="1.0"?><sitemapindex xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
                 f"<sitemap><loc>{BASE}/store-products-sitemap.xml</loc></sitemap></sitemapindex>",
            headers={"content-type": "application/xml"},
        ),
        "/store-products-sitemap.xml": httpx.Response(
            200,
            text='<?xml version="1.0"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
                 + locs + "</urlset>",
            headers={"content-type": "application/xml"},
        ),
        # the listing the store links to. Guessed paths are not routed, so they 404.
        "/our-store": _html("<main>" + "".join(_card(s) for s in slugs[:6]) + "</main>"),
        "/shipping": _html("<main>We dispatch in 3 days and deliver across India.</main>"),
        "/returns": _html("<main>Return any unopened pack within 7 days of delivery for a refund.</main>"),
    }
    for s in slugs:
        routes[f"/product-page/{s}"] = _product(s)
    return routes


def _scan_wix(pages: int = config.PAGES_PER_STORE):
    rec_paths: list[str] = []
    routes = _wix_routes()

    def handler(request: httpx.Request) -> httpx.Response:
        rec_paths.append(request.url.path)
        return routes.get(request.url.path, httpx.Response(404, text="nope"))

    fetcher = Fetcher("test", cache_dir=None, gap_s=0, transport=httpx.MockTransport(handler))
    scan, snap = scan_store(fetcher, StoreRow(brand="store_wix", url=BASE), "run1", pages)
    return scan, snap, rec_paths


def test_wix_store_product_pages_are_judged():
    """Before the fix every product check was unknown, because no product page was found."""
    scan, snap, _ = _scan_wix()
    assert len(snap.products) == 3
    for cid in (2, 3, 4):
        assert scan.check(cid).status == PASS, f"check {cid}: {scan.check(cid).reason}"


def test_wix_store_listing_is_judged_from_a_followed_link():
    """Before the fix the four guessed listing paths all 404'd and check 7 was unknown."""
    scan, snap, paths = _scan_wix()
    assert snap.listing is not None and snap.listing.url.endswith("/our-store")
    assert scan.check(7).status in (PASS, FAIL)
    assert "/our-store" in paths


def test_pages_option_samples_that_many_product_pages():
    scan, snap, _ = _scan_wix(pages=10)
    assert len(snap.products) == 10
    assert "10 of 10" in scan.check(3).reason or "10 of 10" in scan.check(2).reason


def test_a_deep_scan_still_never_asks_for_cart_or_checkout():
    _, _, paths = _scan_wix(pages=10)
    for bad in ("/cart", "/checkout", "/account"):
        assert not any(p.startswith(bad) for p in paths)


# ---------- 4. a rate-limited listing page must not end the search ----------


SHOPIFY_ROBOTS_ALLOW_SEARCH = """User-agent: *
Disallow: /cart
Disallow: /checkout
Sitemap: https://shop.example.in/sitemap.xml
"""


def _shopify_routes(search: httpx.Response) -> dict[str, httpx.Response]:
    """A Shopify-shaped store whose /search answers with `search`."""
    handles = [f"shirt-{i}" for i in range(1, 7)]
    products = {"products": [{"handle": h, "title": f"Linen Shirt {h}", "product_type": "Shirts",
                              "options": [{"name": "Size"}],
                              "variants": [{"available": True}, {"available": False}]} for h in handles]}
    cards = "".join(
        f'<div class="card"><a href="/products/{h}">Linen Shirt {h}</a>'
        f'<span class="price">Rs. 1,299.00</span><span>In stock</span></div>' for h in handles)
    routes = {
        "/robots.txt": httpx.Response(200, text=SHOPIFY_ROBOTS_ALLOW_SEARCH),
        "/": _html('<main><h1>Shop</h1><a href="/collections/all">Shop all</a>'
                   '<a href="/policies/shipping-policy">Shipping</a>'
                   '<a href="/policies/refund-policy">Returns</a></main>'),
        "/products.json": httpx.Response(200, text=json.dumps(products),
                                         headers={"content-type": "application/json"}),
        "/search": search,
        "/collections/all": _html("<main>" + cards + "</main>"),
        "/policies/shipping-policy": _html("<main>We dispatch in 3 days across India.</main>"),
        "/policies/refund-policy": _html("<main>Return within 7 days of delivery for a refund.</main>"),
    }
    for h in handles:
        routes[f"/products/{h}"] = _product(h)
    return routes


def _scan_shopify(search: httpx.Response):
    routes = _shopify_routes(search)
    paths: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        paths.append(request.url.path)
        return routes.get(request.url.path, httpx.Response(404, text="nope"))

    fetcher = Fetcher("test", cache_dir=None, gap_s=0, transport=httpx.MockTransport(handler))
    scan, snap = scan_store(fetcher, StoreRow(brand="store_shop", url=BASE), "run1")
    return scan, snap, paths


def test_a_rate_limited_search_page_still_lets_check_7_be_judged():
    """Shopify answers 429 on /search for bots. The store's collections answer fine.

    Before this fix the 429 was returned as the listing result, so check 7 came back
    unknown on 5 of the 10 pilot stores: we were measuring our own rate limit.
    """
    rate_limited = httpx.Response(429, text="TOO_MANY_REQUESTS", headers={"retry-after": "600"})
    scan, snap, paths = _scan_shopify(rate_limited)
    assert "/search" in paths and "/collections/all" in paths
    assert snap.listing is not None and snap.listing.url.endswith("/collections/all")
    assert scan.check(7).status in (PASS, FAIL), scan.check(7).reason


def test_every_listing_page_blocked_is_still_reported_as_blocked():
    """If nothing readable is found, the block is the honest result, not a pass."""
    rate_limited = httpx.Response(429, text="TOO_MANY_REQUESTS", headers={"retry-after": "600"})
    routes = _shopify_routes(rate_limited)
    routes["/collections/all"] = rate_limited

    def handler(request: httpx.Request) -> httpx.Response:
        return routes.get(request.url.path, httpx.Response(404, text="nope"))

    fetcher = Fetcher("test", cache_dir=None, gap_s=0, transport=httpx.MockTransport(handler))
    scan, snap = scan_store(fetcher, StoreRow(brand="store_blocked", url=BASE), "run1")
    assert snap.listing is not None and snap.listing.blocked
    assert scan.check(7).status in ("unknown", "blocked")
    assert "limit" in scan.check(7).reason.lower() or "block" in scan.check(7).reason.lower()

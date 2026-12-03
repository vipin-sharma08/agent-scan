"""Small builders for synthetic store pages, and a fake fetcher.

Synthetic pages copy the shapes seen on Shopify themes: JSON-LD Product with one Offer per
variant, a price element, variant selects, policy links in the footer.
"""

from __future__ import annotations

import json
from urllib.parse import urlsplit

import pytest

from agentscan.checks import Snapshot
from agentscan.detect import classify_block
from agentscan.models import Resp, StoreRow
from agentscan.robots import Robots

BASE = "https://shop.example.in"

SHOPIFY_ROBOTS = """
User-agent: *
Disallow: /admin
Disallow: /cart
Disallow: /orders
Disallow: /checkouts/
Disallow: /checkout
Disallow: /account
Disallow: /collections/*sort_by*
Disallow: /*/collections/*sort_by*
Disallow: /search
Allow: /search/suggest
Disallow: /policies/
Allow: /policies/shipping-policy
Allow: /policies/refund-policy
Sitemap: https://shop.example.in/sitemap.xml

User-agent: GPTBot
Disallow: /

User-agent: ClaudeBot
Disallow: /
"""


def page(body: str, head: str = "", url: str = BASE + "/", status: int = 200, headers: dict | None = None) -> Resp:
    html = f"<!doctype html><html><head><title>Test store</title>{head}</head><body>{body}<p>{'filler text ' * 60}</p></body></html>"
    hdrs = {"content-type": "text/html; charset=utf-8", **(headers or {})}
    r = Resp(url=url, final_url=url, status=status, headers=hdrs, text=html, content_type=hdrs["content-type"])
    r.block_vendor, r.block_reason = classify_block(status, hdrs, html)
    return r


def jsonld(obj) -> str:
    return f'<script type="application/ld+json">{json.dumps(obj)}</script>'


def product_schema(name="Linen Shirt", variants=(("S", "InStock"), ("M", "OutOfStock")), price="1299.00", currency="INR"):
    offers = [
        {"@type": "Offer", "sku": f"SKU-{s}", "price": price, "priceCurrency": currency,
         "availability": f"https://schema.org/{a}" if a else None}
        for s, a in variants
    ]
    for o in offers:
        if o["availability"] is None:
            del o["availability"]
    return {"@context": "https://schema.org", "@type": "Product", "name": name, "offers": offers}


FOOTER = (
    '<footer><a href="/policies/shipping-policy">Shipping policy</a>'
    '<a href="/policies/refund-policy">Refund policy</a></footer>'
)


def product_page(n: int = 1, schema=True, price_html='<div class="price"><span>Rs. 1,299.00</span></div>',
                 options=(("S", False), ("M", True)), extra="", footer=FOOTER) -> Resp:
    head = jsonld(product_schema()) if schema else ""
    opts = "".join(
        f'<option value="{i}"{" disabled" if sold else ""}>{s}{" - Sold out" if sold else ""}</option>'
        for i, (s, sold) in enumerate(options, 1)
    )
    select = f'<select name="options[Size]" id="Option-size">{opts}</select>' if options else ""
    body = f"<main><h1>Linen Shirt {n}</h1>{price_html}{select}{extra}</main>{footer}"
    return page(body, head=head, url=f"{BASE}/products/linen-shirt-{n}")


def policy_page(kind: str, text: str) -> Resp:
    path = "/policies/shipping-policy" if kind == "shipping" else "/policies/refund-policy"
    return page(f"<main><h1>{kind.title()} policy</h1><p>{text}</p></main>", url=BASE + path)


def listing_page(cards: list[str]) -> Resp:
    items = "".join(
        f'<li class="grid__item"><div class="card"><a href="/products/item-{i}">Item {i}</a>{c}</div></li>'
        for i, c in enumerate(cards)
    )
    return page(f'<header><a href="/products/menu-item">Menu item</a></header><main><ul>{items}</ul></main>',
                url=BASE + "/collections/all")


def snapshot(**kw) -> Snapshot:
    snap = Snapshot(row=StoreRow(brand="Test", url=BASE), base=BASE, platform="Shopify",
                    robots=Robots.parse(SHOPIFY_ROBOTS), robots_resp=None)
    snap.home = kw.pop("home", page("<main>Home</main>" + FOOTER))
    snap.products = kw.pop("products", [product_page(i) for i in (1, 2, 3)])
    snap.policies = kw.pop("policies", {
        "shipping": [policy_page("shipping", "We ship across India. Delivery in 3-5 business days. Free shipping above Rs. 999. " * 3)],
        "returns": [policy_page("returns", "You can return or exchange any item within 15 days of delivery for a full refund. " * 3)],
    })
    snap.listing = kw.pop("listing", listing_page(["<span class='price'>Rs. 999</span> S M L XL"] * 4))
    for k, v in kw.items():
        setattr(snap, k, v)
    return snap


class FakeFetcher:
    """Serves Resp objects from a dict. Records every URL asked for."""

    def __init__(self, pages: dict[str, Resp], robots_text: str | None = None):
        self.pages = pages
        self.robots = Robots.parse(robots_text) if robots_text is not None else Robots.allow_all()
        self.asked: list[str] = []
        self.request_count = 0

    def robots_for(self, base_url: str):
        return self.robots, Resp(url=base_url + "/robots.txt", status=200, text="")

    def get(self, url: str) -> Resp:
        self.asked.append(url)
        path = urlsplit(url).path
        if not self.robots.allowed("agentscan", url):
            return Resp(url=url, final_url=url, skipped="robots.txt disallows agentscan")
        if path.startswith(("/cart", "/checkout")):
            raise AssertionError(f"requested a cart or checkout path: {url}")
        self.request_count += 1
        r = self.pages.get(url)
        if r is None:
            return Resp(url=url, final_url=url, status=404, text="not found", content_type="text/html")
        return r


@pytest.fixture
def snap():
    return snapshot()

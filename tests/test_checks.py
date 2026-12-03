"""Tests for the 9 checks, robots.txt, the fetcher's safety rules and one full scan.

Every page here is synthetic. No test talks to a real store.
"""

from __future__ import annotations

import json

import httpx
import pytest

from agentscan import checks as checks_mod
from agentscan.checks import run_checks
from agentscan.fetcher import Fetcher, is_never_path
from agentscan.models import BLOCKED, FAIL, NO_SIGNAL, PASS, SIGNAL, UNKNOWN, Resp, StoreRow
from agentscan.robots import Robots
from agentscan.scan import scan_store

from conftest import (
    BASE,
    FOOTER,
    SHOPIFY_ROBOTS,
    FakeFetcher,
    jsonld,
    listing_page,
    page,
    policy_page,
    product_page,
    product_schema,
    snapshot,
)


def status_of(snap, cid: int) -> str:
    return run_checks(snap)[cid - 1].status


def result_of(snap, cid: int):
    return run_checks(snap)[cid - 1]


def three(**kw):
    return [product_page(i, **kw) for i in (1, 2, 3)]


def no_schema_variants(i: int) -> Resp:
    """Schema with 2 offers that state no availability, and a select with nothing sold out."""
    schema = jsonld(product_schema(variants=(("S", None), ("M", None))))
    return product_page(i, schema=False, extra=schema, options=(("S", False), ("M", False)))


CHALLENGE = page(
    "<h1>Just a moment...</h1>",
    status=403,
    headers={"server": "cloudflare", "cf-ray": "abc", "cf-mitigated": "challenge"},
)


# ---------- baseline ----------


def test_default_snapshot_passes_everything():
    res = run_checks(snapshot())
    assert [r.status for r in res[:7]] == [PASS] * 7
    assert res[7].status == NO_SIGNAL


# ---------- 1. Gets in ----------


def test_gets_in_pass():
    assert status_of(snapshot(), 1) == PASS


def test_gets_in_fail_when_home_is_not_real_html():
    stub = Resp(url=BASE + "/", status=200, text="ok", content_type="text/html")
    assert status_of(snapshot(home=stub), 1) == FAIL


def test_gets_in_fail_when_product_pages_error():
    bad = [Resp(url=f"{BASE}/products/x{i}", status=500, text="err", content_type="text/html") for i in range(3)]
    assert status_of(snapshot(products=bad), 1) == FAIL


def test_gets_in_reports_ai_robots():
    r = result_of(snapshot(), 1)
    assert "GPTBot" in r.reason and r.info["ai_robots"]["GPTBot"]["home"] is False


# ---------- 2. Product schema ----------


def test_schema_pass_json_ld():
    assert status_of(snapshot(), 2) == PASS


def test_schema_fail_without_product():
    assert status_of(snapshot(products=three(schema=False)), 2) == FAIL


def test_schema_microdata_product_counts():
    md = (
        '<div itemscope itemtype="https://schema.org/Product"><span itemprop="name">Linen Shirt</span>'
        '<div itemprop="offers" itemscope itemtype="https://schema.org/Offer">'
        '<meta itemprop="price" content="1299"><meta itemprop="priceCurrency" content="INR">'
        '<link itemprop="availability" href="https://schema.org/InStock"></div></div>'
    )
    snap = snapshot(products=three(schema=False, extra=md))
    r = result_of(snap, 2)
    assert r.status == PASS
    assert "microdata" in r.evidence[0].note


def test_two_of_three_product_pages_is_enough():
    pages = [product_page(1), product_page(2), product_page(3, schema=False)]
    r = result_of(snapshot(products=pages), 2)
    assert r.status == PASS and r.pages_passed == 2 and r.pages_checked == 3


def test_one_of_three_product_pages_fails():
    pages = [product_page(1), product_page(2, schema=False), product_page(3, schema=False)]
    assert status_of(snapshot(products=pages), 2) == FAIL


# ---------- 3. Price is text ----------


def test_price_pass_from_schema():
    assert status_of(snapshot(), 3) == PASS


def test_price_pass_from_text_only():
    r = result_of(snapshot(products=three(schema=False)), 3)
    assert r.status == PASS and "Rs. 1,299.00" in r.evidence[0].note


def test_price_fail_when_missing():
    assert status_of(snapshot(products=three(schema=False, price_html="")), 3) == FAIL


def test_price_only_inside_a_script_fails():
    script = '<script>window.meta = {"product": {"price": 129900, "currency": "INR"}};</script>'
    r = result_of(snapshot(products=three(schema=False, price_html="", extra=script)), 3)
    assert r.status == FAIL
    assert "only inside scripts" in r.evidence[0].note


# ---------- 4. Stock stated ----------


def test_stock_pass_from_schema():
    assert status_of(snapshot(products=three(options=())), 4) == PASS


def test_stock_pass_from_words():
    r = result_of(snapshot(products=three(schema=False, options=(), extra="<p>In stock, ships today</p>")), 4)
    assert r.status == PASS and "In stock" in r.evidence[0].note


def test_stock_fail():
    assert status_of(snapshot(products=three(schema=False, options=())), 4) == FAIL


# ---------- 5. Variants readable ----------


def test_variants_pass_from_schema_offers():
    assert status_of(snapshot(), 5) == PASS


def test_variants_pass_from_disabled_option():
    pages = three(schema=False)  # select has "M - Sold out" disabled
    assert status_of(snapshot(products=pages), 5) == PASS


def test_variants_fail_when_nothing_states_availability():
    r = result_of(snapshot(products=[no_schema_variants(i) for i in (1, 2, 3)]), 5)
    assert r.status == FAIL


def test_variants_radio_buttons():
    radios = (
        '<fieldset><input type="radio" name="Size" id="s1" value="S"><label for="s1">S</label>'
        '<input type="radio" name="Size" id="s2" value="M" disabled><label for="s2">M</label>'
        '<input type="radio" name="Size" id="s3" value="L"><label for="s3">L</label></fieldset>'
    )
    r = result_of(snapshot(products=three(schema=False, options=(), extra=radios)), 5)
    assert r.status == PASS
    assert "3 options, 1 marked" in r.evidence[0].note


def test_variants_radio_buttons_without_marks_fail():
    radios = "".join(f'<input type="radio" name="Size" value="{s}">' for s in "SML")
    assert status_of(snapshot(products=three(schema=False, options=(), extra=radios)), 5) == FAIL


def test_quantity_select_is_not_a_variant():
    qty = '<select name="quantity" id="Quantity">' + "".join(f'<option value="{i}">{i}</option>' for i in range(1, 6)) + "</select>"
    r = result_of(snapshot(products=three(schema=False, options=(), extra=qty)), 5)
    assert r.status == UNKNOWN


# ---------- 6. Shipping and returns ----------


def test_policies_pass():
    assert status_of(snapshot(), 6) == PASS


def test_policies_fail_when_returns_names_no_days():
    pol = {
        "shipping": [policy_page("shipping", "Delivery in 3-5 business days across India. " * 5)],
        "returns": [policy_page("returns", "We accept returns of unused items in their original packaging. " * 5)],
    }
    r = result_of(snapshot(policies=pol), 6)
    assert r.status == FAIL and "no number of days" in r.reason


def test_policies_fail_when_no_page_linked():
    assert status_of(snapshot(policies={"shipping": [], "returns": []}), 6) == FAIL


def test_policy_pdf_fails():
    pol = {
        "shipping": [policy_page("shipping", "Delivery in 3-5 business days across India. " * 5)],
        "returns": [Resp(url=BASE + "/files/returns.pdf", skipped="pdf")],
    }
    r = result_of(snapshot(policies=pol), 6)
    assert r.status == FAIL and "PDF" in r.reason


def test_policy_network_error_is_unknown():
    pol = {
        "shipping": [policy_page("shipping", "Delivery in 3-5 business days across India. " * 5)],
        "returns": [Resp(url=BASE + "/policies/refund-policy", error="ConnectTimeout: timed out")],
    }
    assert status_of(snapshot(policies=pol), 6) == UNKNOWN


# ---------- 7. Listing ----------


def test_listing_pass():
    assert status_of(snapshot(), 7) == PASS


def test_listing_fail_when_cards_show_price_only():
    lst = listing_page(["<span class='price'>Rs. 999</span> Select Size ADD +"] * 5)
    r = result_of(snapshot(listing=lst), 7)
    assert r.status == FAIL and "0 of 5" in r.reason


def test_listing_fewer_than_three_cards_is_unknown():
    lst = listing_page(["<span class='price'>Rs. 999</span> In stock"] * 2)
    assert status_of(snapshot(listing=lst), 7) == UNKNOWN


def test_listing_menu_links_are_not_cards():
    lst = listing_page(["<span class='price'>Rs. 999</span> In stock"] * 3)
    r = result_of(snapshot(listing=lst), 7)
    assert r.pages_checked == 3  # the header link to /products/menu-item is not counted


# ---------- 8. OTP signal ----------


def test_otp_signal_found():
    home = page('<main>Home</main><script src="https://pdp.gokwik.co/checkout.js"></script>' + FOOTER)
    r = result_of(snapshot(home=home), 8)
    assert r.status == SIGNAL and "GoKwik" in r.reason


def test_otp_no_signal():
    assert status_of(snapshot(), 8) == NO_SIGNAL


# ---------- 9. Agent protocol (UCP) signal ----------


def _ucp(body: str, status: int = 200, ctype: str = "application/json") -> Resp:
    url = BASE + "/.well-known/ucp"
    return Resp(url=url, final_url=url, status=status, text=body, content_type=ctype)


UCP_BODY = json.dumps({
    "ucp": {
        "version": "2026-08-25",
        "services": {"dev.ucp.shopping": [{"version": "2026-08-25", "transport": "rest",
                                           "endpoint": BASE + "/ucp/v1"}]},
        "capabilities": {"dev.ucp.shopping.checkout": [{"version": "2026-08-25"}]},
    }
})


def test_protocol_signal_when_profile_is_published():
    r = result_of(snapshot(ucp=_ucp(UCP_BODY)), 9)
    assert r.status == SIGNAL
    assert "rest" in r.reason and "checkout offered" in r.reason


def test_protocol_no_signal_when_path_is_404():
    r = result_of(snapshot(ucp=_ucp("not found", status=404, ctype="text/html")), 9)
    assert r.status == NO_SIGNAL


def test_protocol_no_signal_when_json_has_no_ucp_key():
    # A store that answers every path with JSON must not read as a UCP store.
    assert status_of(snapshot(ucp=_ucp(json.dumps({"something": "else"}))), 9) == NO_SIGNAL


def test_protocol_unknown_when_robots_closed_the_path():
    url = BASE + "/.well-known/ucp"
    skipped = Resp(url=url, final_url=url, skipped="robots.txt disallows agentscan")
    assert status_of(snapshot(ucp=skipped), 9) == UNKNOWN


def test_protocol_unknown_when_never_requested():
    assert status_of(snapshot(ucp=None), 9) == UNKNOWN


# ---------- blocks and crashes ----------


def test_blocked_home_blocks_checks_2_to_7():
    # scan_store fetches nothing else when the home page is refused
    res = run_checks(snapshot(home=CHALLENGE, products=[], listing=None, policies={"shipping": [], "returns": []}))
    assert res[0].status == BLOCKED
    assert [r.status for r in res[1:7]] == [BLOCKED] * 6
    assert res[7].status == UNKNOWN


def test_challenge_with_200_is_a_block():
    home = page("<title>Just a moment...</title>", status=200)
    assert home.blocked
    assert status_of(snapshot(home=home), 2) == BLOCKED


def test_a_check_that_crashes_becomes_unknown(monkeypatch):
    def boom(snap):
        raise RuntimeError("bad markup")

    patched = [(c, k, n, boom if c == 3 else f) for c, k, n, f in checks_mod.CHECKS]
    monkeypatch.setattr(checks_mod, "CHECKS", patched)
    res = run_checks(snapshot())
    assert res[2].status == UNKNOWN and "check crashed: RuntimeError" in res[2].reason
    assert res[1].status == PASS and res[3].status == PASS


# ---------- robots.txt ----------


@pytest.fixture
def shopify():
    return Robots.parse(SHOPIFY_ROBOTS)


@pytest.mark.parametrize("path", ["/cart", "/checkout", "/checkouts/x", "/search", "/search?q=tee", "/account"])
def test_shopify_robots_disallows(shopify, path):
    assert not shopify.allowed("agentscan", path)


@pytest.mark.parametrize("path", ["/", "/products/linen-shirt", "/collections/all", "/search/suggest",
                                  "/policies/shipping-policy"])
def test_shopify_robots_allows(shopify, path):
    assert shopify.allowed("agentscan", path)


def test_longer_allow_wins(shopify):
    assert shopify.allowed("agentscan", "/search/suggest.json?q=x")
    assert not shopify.allowed("agentscan", "/search")


def test_longest_match_wins_whatever_the_order():
    # Longer rule first, shorter rule last: "last match wins" would get these wrong.
    r = Robots.parse("User-agent: *\nAllow: /search/suggest\nDisallow: /search\n")
    assert r.allowed("agentscan", "/search/suggest")
    assert not r.allowed("agentscan", "/search")
    r = Robots.parse("User-agent: *\nDisallow: /shop/private\nAllow: /shop\n")
    assert not r.allowed("agentscan", "/shop/private/x")
    assert r.allowed("agentscan", "/shop/x")


def test_wildcard(shopify):
    assert not shopify.allowed("agentscan", "/collections/all?sort_by=price")
    assert not shopify.allowed("agentscan", "https://shop.example.in/collections/all?sort_by=x")
    assert not shopify.allowed("agentscan", "/en/collections/all?sort_by=x")


def test_named_group_beats_star():
    r = Robots.parse("User-agent: *\nDisallow: /\n\nUser-agent: agentscan\nAllow: /\n")
    assert r.allowed("agentscan", "/products/x")
    assert not r.allowed("otherbot", "/products/x")
    assert not Robots.parse(SHOPIFY_ROBOTS).allowed("GPTBot", "/")


def test_named_group_is_case_insensitive():
    r = Robots.parse("User-agent: AgentScan\nDisallow: /\n")
    assert not r.allowed("agentscan", "/")


def test_dollar_anchor():
    r = Robots.parse("User-agent: *\nDisallow: /*.pdf$\n")
    assert not r.allowed("agentscan", "/files/a.pdf")
    assert r.allowed("agentscan", "/files/a.pdf?x=1")
    assert r.allowed("agentscan", "/files/a.pdfx")


def test_allow_wins_a_tie():
    for text in ("Disallow: /page\nAllow: /page", "Allow: /page\nDisallow: /page"):
        r = Robots.parse("User-agent: *\n" + text + "\n")
        assert r.allowed("agentscan", "/page")


def test_empty_disallow_allows_everything():
    r = Robots.parse("User-agent: *\nDisallow:\n")
    assert r.allowed("agentscan", "/anything")


def test_several_agents_in_one_group():
    r = Robots.parse("User-agent: foobot\nUser-agent: agentscan\nDisallow: /private\n\nUser-agent: *\nDisallow: /\n")
    assert not r.allowed("agentscan", "/private/x")
    assert r.allowed("agentscan", "/public")
    assert not r.allowed("foobot", "/private")
    assert not r.allowed("otherbot", "/public")


def test_crawl_delay():
    r = Robots.parse("User-agent: *\nCrawl-delay: 4\nDisallow: /x\n")
    assert r.crawl_delay("agentscan") == 4.0
    assert Robots.parse(SHOPIFY_ROBOTS).crawl_delay("agentscan") is None


def test_comments_are_ignored():
    r = Robots.parse("# hello\nUser-agent: * # everyone\nDisallow: /private # secret\n")
    assert not r.allowed("agentscan", "/private")
    assert r.allowed("agentscan", "/secret")


def test_sitemaps_are_read(shopify):
    assert shopify.sitemaps == ["https://shop.example.in/sitemap.xml"]


# ---------- never request cart, checkout or account ----------


@pytest.mark.parametrize("url", [BASE + "/cart", BASE + "/cart/add", BASE + "/checkout", BASE + "/checkouts/abc",
                                 BASE + "/account", BASE + "/account/login", BASE + "/CART"])
def test_is_never_path(url):
    assert is_never_path(url)


@pytest.mark.parametrize("url", [BASE + "/cartier-bag", BASE + "/products/cart-cover", BASE + "/", BASE + "/accounts-of-us"])
def test_is_not_never_path(url):
    assert not is_never_path(url)


class Recorder:
    """An httpx handler that serves a dict of path -> response and records every request."""

    def __init__(self, routes: dict[str, httpx.Response]):
        self.routes = routes
        self.seen: list[httpx.Request] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.seen.append(request)
        return self.routes.get(request.url.path, httpx.Response(404, text="nope"))

    @property
    def paths(self) -> list[str]:
        return [r.url.path for r in self.seen]


HTML_OK = "<html><body>" + "real page " * 80 + "</body></html>"


def make_fetcher(routes: dict[str, httpx.Response]) -> tuple[Fetcher, Recorder]:
    rec = Recorder(routes)
    return Fetcher("test", cache_dir=None, gap_s=0, transport=httpx.MockTransport(rec)), rec


def test_fetcher_never_sends_cart_or_checkout_even_if_robots_allows():
    f, rec = make_fetcher({"/robots.txt": httpx.Response(200, text="User-agent: *\nAllow: /\n")})
    for path in ("/cart", "/checkout", "/checkouts/abc", "/account", "/account/orders"):
        r = f.get(BASE + path)
        assert r.skipped and "never" in r.skipped
    assert rec.paths == []  # not even robots.txt was needed


def test_fetcher_does_not_follow_a_redirect_to_checkout():
    f, rec = make_fetcher({
        "/robots.txt": httpx.Response(200, text="User-agent: *\nDisallow:\n"),
        "/buy": httpx.Response(302, headers={"location": "/checkout"}),
    })
    r = f.get(BASE + "/buy")
    assert r.skipped and "never" in r.skipped
    assert "/checkout" not in rec.paths
    assert rec.paths == ["/robots.txt", "/buy"]


def test_fetcher_robots_5xx_means_ask_nothing():
    f, rec = make_fetcher({"/robots.txt": httpx.Response(503, text="down")})
    r = f.get(BASE + "/")
    assert r.skipped and "robots" in r.skipped
    assert rec.paths == ["/robots.txt"]


def test_fetcher_robots_404_means_allow_all():
    f, rec = make_fetcher({"/": httpx.Response(200, text=HTML_OK, headers={"content-type": "text/html"})})
    r = f.get(BASE + "/")
    assert r.status == 200 and r.real_html
    assert rec.paths == ["/robots.txt", "/"]


def test_fetcher_obeys_robots():
    f, rec = make_fetcher({"/robots.txt": httpx.Response(200, text=SHOPIFY_ROBOTS)})
    r = f.get(BASE + "/search?q=tee")
    assert r.skipped and "robots" in r.skipped
    assert "/search" not in rec.paths


def test_fetcher_declares_user_agent():
    f, rec = make_fetcher({"/": httpx.Response(200, text=HTML_OK, headers={"content-type": "text/html"})})
    f.get(BASE + "/")
    assert rec.seen and all(r.headers["user-agent"].startswith("agentscan/") for r in rec.seen)


# ---------- a whole scan never asks for cart, checkout or account ----------


ALLOW_ALL_ROBOTS = """User-agent: *
Disallow:
"""

CART_LINKS = (
    '<a href="/cart">Cart</a><a href="/cart/add?id=1">Add to cart</a>'
    '<a href="/checkout">Checkout</a><a href="/checkouts/abc123">Resume checkout</a>'
    '<a href="/account/login">Login</a>'
    # a store that files its policies under /cart would otherwise be followed
    '<a href="/cart/shipping-policy">Shipping policy</a>'
    '<a href="/cart/refund-policy">Refund policy</a>'
)


def _html(body: str) -> httpx.Response:
    return httpx.Response(200, text="<!doctype html><html><head><title>Shop</title></head><body>"
                          + body + "<p>" + "filler text " * 60 + "</p></body></html>",
                          headers={"content-type": "text/html; charset=utf-8"})


def test_whole_scan_never_asks_for_cart_checkout_or_account():
    """Drive a real Fetcher over a store whose every page links to the cart.

    robots.txt allows everything, so the never-path rule is the only thing holding the
    scan back. The policy links point under /cart on purpose: those are links the scan
    does want to follow, so the guard has to be what stops them.
    """
    routes = {
        "/robots.txt": httpx.Response(200, text=ALLOW_ALL_ROBOTS),
        "/": _html('<main><a href="/products/linen-shirt-1">Shirt</a>' + CART_LINKS + "</main>"),
        "/products/linen-shirt-1": _html(
            '<main><h1>Linen Shirt</h1><div class="price">Rs. 1,299.00</div>' + CART_LINKS + "</main>"),
        "/collections/all": _html('<main><a href="/products/linen-shirt-1">Shirt</a>' + CART_LINKS + "</main>"),
    }
    fetcher, rec = make_fetcher(routes)
    scan_store(fetcher, StoreRow(brand="store_cart", url=BASE), "run1")

    assert rec.paths, "the scan asked for nothing at all, so this proves nothing"
    assert "/" in rec.paths and "/products/linen-shirt-1" in rec.paths  # it really did crawl
    assert not any(is_never_path(BASE + path) for path in rec.paths)
    for bad in ("/cart", "/checkout", "/account"):
        assert not any(path.startswith(bad) for path in rec.paths), "the scan asked for " + bad


# ---------- one full scan on a fake Shopify store ----------


def _fake_shopify() -> FakeFetcher:
    import json

    shopify_marker = '<script src="https://cdn.shopify.com/s/files/theme.js"></script>'
    home = page('<main><a href="/products/linen-shirt-1">Shirt</a></main>' + FOOTER, head=shopify_marker)
    products = {
        "products": [
            {"title": "Gift Card", "handle": "gift-card", "product_type": "Gift Card",
             "options": [{"name": "Denominations"}], "variants": [{}, {}, {}]},
            *[
                {"title": f"Linen Shirt {i}", "handle": f"linen-shirt-{i}", "product_type": "Shirt",
                 "options": [{"name": "Size"}], "variants": [{}, {}]}
                for i in (1, 2, 3)
            ],
        ]
    }
    pj = Resp(url=BASE + "/products.json?limit=60", status=200, text=json.dumps(products),
              content_type="application/json")
    pages = {
        BASE + "/": home,
        BASE + "/products.json?limit=60": pj,
        **{f"{BASE}/products/linen-shirt-{i}": product_page(i) for i in (1, 2, 3)},
        BASE + "/policies/shipping-policy": policy_page(
            "shipping", "We ship across India. Delivery in 3-5 business days. Free shipping above Rs. 999. " * 3),
        BASE + "/policies/refund-policy": policy_page(
            "returns", "You can return or exchange any item within 15 days of delivery. " * 3),
        BASE + "/collections/all": listing_page(["<span class='price'>Rs. 999</span> S M L XL"] * 4),
    }
    return FakeFetcher(pages, robots_text=SHOPIFY_ROBOTS)


def test_full_scan_on_fake_shopify_store():
    fetcher = _fake_shopify()
    scan, snap = scan_store(fetcher, StoreRow(brand="store_x", url=BASE), "run1")
    assert scan.platform == "Shopify"
    assert [c.status for c in scan.checks[:7]] == [PASS] * 7
    assert scan.product_urls == [f"{BASE}/products/linen-shirt-{i}" for i in (1, 2, 3)]
    assert not any("gift-card" in u for u in fetcher.asked)
    # /search is disallowed by robots.txt, so the listing falls back to /collections/all
    assert scan.listing_url == BASE + "/collections/all"
    assert "/search" in snap.listing_note and "robots" in snap.listing_note
    assert not any(p in u for u in fetcher.asked for p in ("/cart", "/checkout", "/account"))
    # Only real requests count: the robots-skipped /search is not one.
    assert scan.requests == fetcher.request_count == len(fetcher.asked) - 1

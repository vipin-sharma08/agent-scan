"""Tests for the 3 open questions, decided on 2026-12-03.

1. No shipping or returns link: read up to 2 FAQ, Terms or Legal pages, with stricter matching (store_b).
2. A product check needs at least 2 judged pages, else unknown.
3. Listing cards with a price but no stock or sizes still fail, with a reason that says why.
"""

from __future__ import annotations

import json

from agentscan.checks import run_checks
from agentscan.discover import fallback_policy_candidates, policy_candidates
from agentscan.htmlx import Link
from agentscan.models import FAIL, PASS, UNKNOWN, Resp, StoreRow
from agentscan.scan import scan_store
from agentscan.snapshot_io import load_snapshot, save_snapshot

from conftest import BASE, SHOPIFY_ROBOTS, FakeFetcher, listing_page, page, product_page, snapshot


def skipped(i: int) -> Resp:
    return Resp(url=f"{BASE}/products/p{i}", skipped="robots.txt disallows agentscan")


# ---------- 2. at least 2 judged product pages ----------


def test_one_judged_pass_is_unknown():
    r = run_checks(snapshot(products=[product_page(1), skipped(2), skipped(3)]))[1]
    assert r.status == UNKNOWN and "only 1 product page could be judged (need 2)" in r.reason


def test_one_judged_fail_is_unknown_too():
    r = run_checks(snapshot(products=[product_page(1, schema=False), skipped(2), skipped(3)]))[1]
    assert r.status == UNKNOWN


def test_two_judged_pages_decide():
    assert run_checks(snapshot(products=[product_page(1), product_page(2), skipped(3)]))[1].status == PASS
    pages = [product_page(1, schema=False), product_page(2, schema=False), skipped(3)]
    assert run_checks(snapshot(products=pages))[1].status == FAIL


def test_gets_in_needs_two_judged_product_pages():
    r = run_checks(snapshot(products=[product_page(1), skipped(2), skipped(3)]))[0]
    assert r.status == UNKNOWN and "only 1 product page" in r.reason


# ---------- 1. FAQ, Terms or Legal fallback (store_b) ----------

STORE_B_FOOTER = '<footer><a href="/pages/faqs">FAQs</a><a href="/pages/legal">Legal</a></footer>'
STORE_B_FAQ = (
    "<main><h1>FAQs</h1>"
    "<details><summary>How long does delivery take?</summary>"
    "<p>Orders are shipped within 24 hours and delivered in 4-7 working days.</p></details>"
    "<details><summary>Can I return my order?</summary>"
    "<p>Yes. You can request a return or exchange within 7 days of delivery.</p></details>"
    "<details><summary>Are your fabrics natural?</summary><p>All our kurtas use cotton and linen grown in India "
    "and woven by hand in small batches.</p></details></main>"
)
GAP = "<p>" + "Our team answers every message by email. " * 6 + "</p>"
# Numbers and the right words are on the page, but far apart. A loose match would pass this.
LOOSE_FAQ = (
    "<main><h1>FAQs</h1><p>Our kurtas start at ₹1,290.</p>" + GAP
    + "<p>We ship across India.</p>" + GAP
    + "<p>Sale items cannot be returned.</p>" + GAP
    + "<p>Our studio has been open for 30 days a month since 2019.</p></main>"
)


def faq(body: str, via: str = "FAQ") -> Resp:
    r = page(body, url=BASE + "/pages/faqs")
    if via:
        r.memo["via"] = via
    return r


def test_fallback_candidates_order_faq_terms_legal():
    links = [
        Link(BASE + "/pages/legal", "Legal", True),
        Link(BASE + "/pages/terms-of-service", "Terms of service", True),
        Link(BASE + "/pages/faqs", "FAQs", True),
        Link("https://help.other.com/faq", "FAQ", True),
        Link(BASE + "/pages/about", "About us", True),
    ]
    got = fallback_policy_candidates(links, BASE)
    assert got == [("FAQ", BASE + "/pages/faqs"), ("Terms", BASE + "/pages/terms-of-service"),
                   ("Legal", BASE + "/pages/legal")]


def test_store_b_faq_passes_check_6():
    f = faq(STORE_B_FAQ)
    r = run_checks(snapshot(policies={"shipping": [f], "returns": [f]}))[5]
    assert r.status == PASS
    assert "FAQ page (no returns page linked)" in " ".join(e.note for e in r.evidence)


def test_faq_needs_the_number_near_the_word():
    f = faq(LOOSE_FAQ)
    r = run_checks(snapshot(policies={"shipping": [f], "returns": [f]}))[5]
    assert r.status == FAIL
    assert "near" in r.reason


def test_a_linked_policy_page_keeps_the_loose_match():
    linked = faq(LOOSE_FAQ, via="")
    assert run_checks(snapshot(policies={"shipping": [linked], "returns": [linked]}))[5].status == PASS


def test_no_policy_and_no_fallback_link_fails():
    r = run_checks(snapshot(policies={"shipping": [], "returns": []}))[5]
    assert r.status == FAIL and "no FAQ, Terms or Legal page" in r.reason


def _store_b(robots: str = SHOPIFY_ROBOTS, extra_links: str = "") -> FakeFetcher:
    marker = '<script src="https://cdn.shopify.com/s/files/theme.js"></script>'
    footer = STORE_B_FOOTER.replace("</footer>", extra_links + "</footer>")
    products = {"products": [{"title": f"Kurta {i}", "handle": f"linen-shirt-{i}", "options": [{"name": "Size"}],
                              "variants": [{}, {}]} for i in (1, 2, 3)]}
    pages = {
        BASE + "/": page("<main>Home</main>" + footer, head=marker),
        BASE + "/products.json?limit=60": Resp(url=BASE + "/products.json?limit=60", status=200,
                                               text=json.dumps(products), content_type="application/json"),
        **{f"{BASE}/products/linen-shirt-{i}": product_page(i, footer=footer) for i in (1, 2, 3)},
        BASE + "/pages/faqs": page(STORE_B_FAQ, url=BASE + "/pages/faqs"),
        BASE + "/pages/legal": page("<main>" + "Legal notice. " * 20 + "</main>", url=BASE + "/pages/legal"),
        BASE + "/pages/terms": page("<main>" + "Terms. " * 40 + "</main>", url=BASE + "/pages/terms"),
        BASE + "/collections/all": listing_page(["<span class='price'>Rs. 999</span> S M L XL"] * 4),
    }
    return FakeFetcher(pages, robots_text=robots)


def test_full_scan_store_b_reads_the_faq():
    fetcher = _store_b()
    scan, snap = scan_store(fetcher, StoreRow(brand="store_b", url=BASE), "run1")
    assert scan.check(6).status == PASS
    assert BASE + "/pages/faqs" in scan.policy_urls
    assert fetcher.asked.count(BASE + "/pages/faqs") == 1  # read once, used for both
    assert BASE + "/pages/legal" not in fetcher.asked  # the FAQ was enough


def test_robots_closed_fallback_page_does_not_use_up_the_limit():
    robots = SHOPIFY_ROBOTS.replace("Disallow: /admin", "Disallow: /admin\nDisallow: /pages/faqs")
    fetcher = _store_b(robots=robots, extra_links='<a href="/pages/terms">Terms</a>')
    scan, _ = scan_store(fetcher, StoreRow(brand="store_b", url=BASE), "run1")
    assert BASE + "/pages/terms" in fetcher.asked and BASE + "/pages/legal" in fetcher.asked
    assert scan.check(6).status == FAIL  # Terms and Legal state neither


def test_fixture_keeps_via(tmp_path):
    f = faq(STORE_B_FAQ)
    save_snapshot(snapshot(policies={"shipping": [f], "returns": [f]}), tmp_path / "s")
    loaded, expected = load_snapshot(tmp_path / "s")
    assert loaded.policies["returns"][0].memo["via"] == "FAQ"
    assert expected["6"] == PASS


# ---------- 3. listing cards: price only still fails, and says why ----------


def test_listing_price_only_fails_and_says_sizes_are_behind_a_button():
    lst = listing_page(["<span class='price'>Rs. 1,290</span> <button>Select Size</button> <button>ADD +</button>"] * 5)
    r = run_checks(snapshot(listing=lst))[6]
    assert r.status == FAIL
    assert "5 show a price, 0 show stock or sizes" in r.reason
    assert "behind a button" in r.reason


def test_listing_price_only_without_buttons_has_no_button_note():
    lst = listing_page(["<span class='price'>Rs. 1,290</span>"] * 5)
    r = run_checks(snapshot(listing=lst))[6]
    assert r.status == FAIL and "behind a button" not in r.reason

# ---------- check 6 must not read a filing or a theme asset as a policy (live run, 4 Dec 2026) ----------


def test_annual_return_pdf_is_not_the_returns_policy():
    """A live store failed check 6 because an annual return filing matched "return" first.

    The filing sits in the theme asset folder and every Indian company publishes one.
    """
    links = [
        Link(BASE + "/cdn/shop/t/234/assets/annual-return-fy-2024-25.pdf", "Annual Return FY 2024-25", True),
        Link(BASE + "/cdn/shop/t/234/assets/annual-return-fy-2023-24.pdf", "Annual Return FY 2023-24", True),
        Link(BASE + "/pages/return-and-exchange-policy", "Return and exchange policy", True),
        Link(BASE + "/pages/shipping-and-handling", "Shipping and handling", True),
    ]
    got = policy_candidates(links, BASE)
    assert got["returns"] == [BASE + "/pages/return-and-exchange-policy"]
    assert got["shipping"] == [BASE + "/pages/shipping-and-handling"]


def test_annual_return_is_dropped_even_without_a_real_returns_page():
    # Better to report no returns page than to fail the store on a filing it had to publish.
    links = [Link(BASE + "/cdn/shop/t/1/assets/annual-return-fy-2024-25.pdf", "Annual Return", True)]
    assert policy_candidates(links, BASE)["returns"] == []


def test_annual_return_on_a_normal_path_is_still_dropped():
    links = [Link(BASE + "/pages/annual-return-2025", "Annual return 2025", True)]
    assert policy_candidates(links, BASE)["returns"] == []


def test_theme_asset_is_never_a_policy_page():
    links = [Link(BASE + "/cdn/shop/t/9/assets/shipping-banner.png", "Shipping", True)]
    assert policy_candidates(links, BASE)["shipping"] == []


def test_a_real_page_outranks_a_pdf_of_the_same_policy():
    links = [
        Link(BASE + "/files/refund-policy.pdf", "Refund policy", True),
        Link(BASE + "/policies/refund-policy", "Refund policy", True),
    ]
    assert policy_candidates(links, BASE)["returns"][0] == BASE + "/policies/refund-policy"


def test_a_pdf_policy_is_still_offered_when_it_is_all_there_is():
    # The store then fails check 6 with "policy is a PDF", which is a real finding.
    links = [Link(BASE + "/files/refund-policy.pdf", "Refund policy", True)]
    assert policy_candidates(links, BASE)["returns"] == [BASE + "/files/refund-policy.pdf"]

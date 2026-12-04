"""Fixes from the pilot hand check, 4 Dec 2026 (see BUILD_LOG.md).

Each test is a small copy of what a real pilot store served.
"""

from __future__ import annotations

from agentscan.checks import listing_cards, policy_text_ok
from agentscan.discover import looks_like_product_url
from agentscan.htmlx import STOCK_WORDS_RE, SIZE_TOKEN_RE

BASE = "https://shop.example.in"


def _states_stock_or_sizes(text: str) -> bool:
    return bool(STOCK_WORDS_RE.search(text)) or len(set(SIZE_TOKEN_RE.findall(text))) >= 2


def test_a_blog_post_about_a_product_is_not_a_product_page():
    assert not looks_like_product_url(BASE + "/blog/product/how-to-choose-laptop-stand-for-bed")
    assert not looks_like_product_url(BASE + "/blogs/news/our-new-tote")


def test_a_dp_path_is_a_product_page():
    assert looks_like_product_url(BASE + "/beam-magsafe-case-for-iphone-16/dp?f=pid~BEM-16")


def test_a_hyphenated_day_count_names_the_return_window():
    ok, _ = policy_text_ok("returns", "Returns. We offer a 15-day return policy for all unused items.")
    assert ok


def _grid(card: str, n: int = 4) -> str:
    return "<main><ul>" + "".join(card.format(i=i) for i in range(n)) + "</ul></main>"


def test_stock_and_sizes_in_card_attributes_count():
    card = ('<li><product-card data-available="true" data-sizes-available=",S,M,L,XL,">'
            '<a href="/products/jacket-{i}">Jacket {i}</a> <span>Rs. 2,499</span></product-card></li>')
    cards = listing_cards(_grid(card), BASE)
    assert len(cards) == 4
    assert all(_states_stock_or_sizes(t) for t in cards)


def test_a_hidden_sold_out_label_is_not_stock():
    card = ('<li><a href="/products/pendant-{i}">Pendant {i}</a> <span>Rs. 3,499</span>'
            '<button><span>Add to Cart</span><span class="sold-out-message hidden">Sold out</span></button></li>')
    cards = listing_cards(_grid(card), BASE)
    assert len(cards) == 4
    assert not any(_states_stock_or_sizes(t) for t in cards)


def test_a_responsive_hidden_class_still_counts_as_visible():
    card = ('<li><a href="/products/tee-{i}">Tee {i}</a> <span>Rs. 499</span>'
            '<span class="hidden md:block">Only 3 left</span></li>')
    cards = listing_cards(_grid(card), BASE)
    assert all(_states_stock_or_sizes(t) for t in cards)

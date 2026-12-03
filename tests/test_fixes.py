"""Tests for the bugs found on real stores (store_a, store_b, store_c). Each uses the markup we saw.

E (agreement accepts signal / no_signal) is in test_pipeline.py, next to the other agreement tests.
"""

from __future__ import annotations

import json

import httpx
import pytest

from agentscan import config
from agentscan.checks import run_checks
from agentscan.detect import classify_block
from agentscan.fetcher import Fetcher, retry_after_s
from agentscan.htmlx import main_text
from agentscan.models import BLOCKED, FAIL, PASS, UNKNOWN, Resp
from agentscan.snapshot_io import load_snapshot, save_snapshot

from conftest import BASE, page, policy_page, product_page, snapshot

# What Shopify sent after about 4 requests at 1 per 2 s.
SHOPIFY_429_BODY = json.dumps({"errors": [{"message": "You have sent too many requests. Try again soon.",
                                           "extensions": {"code": "TOO_MANY_REQUESTS"}}]})
SHOPIFY_429_HEADERS = {"content-type": "application/json", "retry-after": "60", "server": "cloudflare"}

HTML_OK = "<html><body>" + "real page " * 80 + "</body></html>"


def shopify_429(url: str) -> Resp:
    """A 429 as our Resp holds it after the fetcher waited and asked once more."""
    r = Resp(url=url, final_url=url, status=429, headers=dict(SHOPIFY_429_HEADERS), text=SHOPIFY_429_BODY,
             content_type="application/json")
    r.block_vendor, r.block_reason = classify_block(r.status, r.headers, r.text)
    return r


CHALLENGE_HEADERS = {"server": "cloudflare", "cf-ray": "abc", "cf-mitigated": "challenge"}


def statuses(snap) -> list[str]:
    return [c.status for c in run_checks(snap)]


# ---------- A. Shopify rate limit: wait, then retry once ----------


def test_config_is_slower_and_has_rate_limit_settings():
    assert config.MIN_GAP_S == 6.0
    assert config.RATE_LIMIT_RETRIES == 1
    assert config.RATE_LIMIT_DEFAULT_WAIT_S == 30
    assert config.RATE_LIMIT_MAX_WAIT_S == 90


@pytest.mark.parametrize("value,want", [
    ("0", 0.0), ("60", 60.0), (" 5 ", 5.0), (None, 30.0), ("", 30.0),
    ("Wed, 21 Oct 2026 07:28:00 GMT", 30.0), ("-4", 30.0),
])
def test_retry_after_s(value, want):
    assert retry_after_s(value) == want


class Script:
    """Serves a list of responses per path, in order, and counts requests."""

    def __init__(self, routes: dict[str, list[httpx.Response]]):
        self.routes = routes
        self.paths: list[str] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path
        self.paths.append(path)
        if path == "/robots.txt":
            return httpx.Response(200, text="User-agent: *\nDisallow:\n")
        queue = self.routes[path]
        return queue.pop(0) if len(queue) > 1 else queue[0]


def fetcher_for(routes: dict[str, list[httpx.Response]]) -> tuple[Fetcher, Script, list[float]]:
    script = Script(routes)
    f = Fetcher("test", cache_dir=None, gap_s=0, transport=httpx.MockTransport(script))
    slept: list[float] = []
    f.sleep = slept.append  # no real waiting in tests
    return f, script, slept


def r429(retry_after: str | None) -> httpx.Response:
    headers = {k: v for k, v in SHOPIFY_429_HEADERS.items() if k != "retry-after"}
    if retry_after is not None:
        headers["retry-after"] = retry_after
    return httpx.Response(429, headers=headers, text=SHOPIFY_429_BODY)


OK = httpx.Response(200, headers={"content-type": "text/html"}, text=HTML_OK)


def test_429_retry_after_0_then_200():
    f, script, _ = fetcher_for({"/products/a": [r429("0"), OK]})
    r = f.get(BASE + "/products/a")
    assert script.paths.count("/products/a") == 2
    assert r.status == 200 and not r.blocked and not r.rate_limited


def test_429_waits_retry_after_before_asking_again():
    f, script, slept = fetcher_for({"/products/a": [r429("20"), OK]})
    r = f.get(BASE + "/products/a")
    assert r.status == 200
    assert slept and slept[-1] == pytest.approx(20, abs=0.5)
    assert r.rate_limit_wait_s == pytest.approx(20, abs=0.5)


def test_429_without_retry_after_waits_the_default():
    f, script, slept = fetcher_for({"/products/a": [r429(None), OK]})
    r = f.get(BASE + "/products/a")
    assert r.status == 200
    assert slept[-1] == pytest.approx(30, abs=0.5)


def test_429_retry_after_3600_is_not_retried():
    f, script, slept = fetcher_for({"/products/a": [r429("3600"), OK]})
    r = f.get(BASE + "/products/a")
    assert script.paths.count("/products/a") == 1
    assert r.status == 429 and r.rate_limited and r.blocked
    assert not slept  # and we did not sit for an hour


def test_429_is_retried_only_once():
    f, script, _ = fetcher_for({"/products/a": [r429("0"), r429("0"), OK]})
    r = f.get(BASE + "/products/a")
    assert script.paths.count("/products/a") == 2
    assert r.rate_limited


def test_429_wait_also_holds_the_next_page_on_that_host():
    f, script, slept = fetcher_for({"/products/a": [r429("10"), r429("10")], "/products/b": [OK]})
    f.get(BASE + "/products/a")  # 429, wait 10, 429 again: no more retries, but still wait before the next page
    slept.clear()
    r = f.get(BASE + "/products/b")
    assert r.status == 200
    assert slept and slept[-1] == pytest.approx(10, abs=0.5)


def test_403_is_never_retried():
    f, script, _ = fetcher_for({"/products/a": [httpx.Response(403, headers=CHALLENGE_HEADERS, text="Just a moment..."), OK]})
    r = f.get(BASE + "/products/a")
    assert script.paths.count("/products/a") == 1
    assert r.status == 403 and r.blocked and not r.rate_limited


def test_network_error_is_still_retried_once():
    calls = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/robots.txt":
            return httpx.Response(404)
        calls["n"] += 1
        if calls["n"] == 1:
            raise httpx.ConnectError("reset")
        return httpx.Response(200, headers={"content-type": "text/html"}, text=HTML_OK)

    f = Fetcher("test", cache_dir=None, gap_s=0, transport=httpx.MockTransport(handler))
    r = f.get(BASE + "/")
    assert calls["n"] == 2 and r.status == 200


def test_429_block_reason():
    vendor, reason = classify_block(429, SHOPIFY_429_HEADERS, SHOPIFY_429_BODY)
    assert reason == "HTTP 429 too many requests (Cloudflare)"


def test_fixture_keeps_retry_after(tmp_path):
    snap = snapshot(listing=shopify_429(BASE + "/collections/all"))
    save_snapshot(snap, tmp_path / "s")
    loaded, _ = load_snapshot(tmp_path / "s")
    assert loaded.listing.headers["retry-after"] == "60"
    assert loaded.listing.rate_limited


# ---------- B. A 429 that lasts: blocked on the home page, unknown elsewhere ----------


def test_home_429_is_blocked():
    snap = snapshot(home=shopify_429(BASE + "/"), products=[], listing=None, policies={"shipping": [], "returns": []})
    assert statuses(snap)[:7] == [BLOCKED] * 7


def test_429_on_every_product_page_makes_checks_1_to_5_unknown():
    snap = snapshot(products=[shopify_429(f"{BASE}/products/p{i}") for i in (1, 2, 3)])
    res = run_checks(snap)
    assert [c.status for c in res[:5]] == [UNKNOWN] * 5
    for c in res[1:5]:
        assert "rate limited" in c.reason
    assert res[5].status == PASS and res[6].status == PASS


def test_429_on_one_product_page_leaves_the_other_two_to_decide():
    snap = snapshot(products=[shopify_429(BASE + "/products/p1"), product_page(2), product_page(3)])
    res = run_checks(snap)
    assert [c.status for c in res[:5]] == [PASS] * 5
    assert res[1].pages_checked == 2
    snap = snapshot(products=[shopify_429(BASE + "/products/p1"), product_page(2), product_page(3, schema=False)])
    assert run_checks(snap)[1].status == FAIL  # 1 of 2 judged pages is not enough


def test_listing_429_is_unknown():
    res = run_checks(snapshot(listing=shopify_429(BASE + "/collections/all")))
    assert res[6].status == UNKNOWN and "rate limited" in res[6].reason


def test_policy_429_is_unknown():
    pol = {"shipping": [shopify_429(BASE + "/policies/shipping-policy")],
           "returns": [shopify_429(BASE + "/policies/refund-policy")]}
    res = run_checks(snapshot(policies=pol))
    assert res[5].status == UNKNOWN and "rate limited" in res[5].reason


def test_real_refusal_on_a_product_page_is_still_blocked():
    challenge = [page("<h1>Just a moment...</h1>", url=f"{BASE}/products/p{i}", status=403, headers=CHALLENGE_HEADERS)
                 for i in (1, 2, 3)]
    assert statuses(snapshot(products=challenge))[:5] == [BLOCKED] * 5


# ---------- C. Policy check reads <main>, not the menu (store_a) ----------

MENU = '<header><nav><a href="/collections/kids">Kids wear</a> <span>From ₹1,590</span></nav></header>'
POLICY_NO_COST = ("Our shipping partners handle every order with care. We ship to all serviceable pin codes in India. "
                  "Tracking details are sent by SMS and email once your order leaves our warehouse. ")


def test_menu_price_outside_main_is_not_a_shipping_cost():
    ship = page(MENU + f"<main><h1>Shipping policy</h1><p>{POLICY_NO_COST * 2}</p></main>",
                url=BASE + "/policies/shipping-policy")
    res = run_checks(snapshot(policies={"shipping": [ship], "returns": snapshot().policies["returns"]}))
    assert res[5].status == FAIL
    assert "no cost and no delivery time" in res[5].reason


def test_policy_inside_main_still_passes_with_a_menu():
    text = "Delivery in 3-5 business days. " + POLICY_NO_COST
    ship = page(MENU + f"<main><p>{text}</p></main>", url=BASE + "/policies/shipping-policy")
    res = run_checks(snapshot(policies={"shipping": [ship], "returns": snapshot().policies["returns"]}))
    assert res[5].status == PASS


def test_main_text_rules():
    long = "word " * 40
    assert main_text(f"<html><body>{MENU}<main>{long}</main></body></html>").startswith("word")
    assert "From" not in main_text(f"<html><body>{MENU}<main>{long}</main></body></html>")
    assert "word" in main_text(f'<html><body>{MENU}<div role="main">{long}</div></body></html>')
    assert "From" not in main_text(f'<html><body>{MENU}<div role="main">{long}</div></body></html>')
    # a short <main> means the policy is elsewhere: read the whole body
    short = main_text(f"<html><body>{MENU}<main>hi</main><div>{long}</div></body></html>")
    assert "From" in short and "word" in short


# ---------- D. Variants: machine-readable stock on each option (store_c) ----------


def store_c_sizes(avail: dict[str, str | None]) -> str:
    inputs = ""
    for i, (size, a) in enumerate(avail.items()):
        attr = f' data-available="{a}"' if a is not None else ""
        inputs += (f'<input type="radio" name="pdp-size-template--123__buybox" value="{size}" '
                   f'data-variant-id="4248580086178{i}"{attr}><span>{size}</span>')
    return f'<fieldset class="pdp-sizes">{inputs}</fieldset>'


def variant_result(extra: str):
    return run_checks(snapshot(products=[product_page(i, schema=False, options=(), extra=extra) for i in (1, 2, 3)]))[4]


def test_store_c_data_available_false_marks_sold_out():
    r = variant_result(store_c_sizes({"2-3yrs": "true", "3-4yrs": "false", "4-5yrs": "true"}))
    assert r.status == PASS
    assert "3 options, 1 marked" in r.evidence[0].note


def test_availability_stated_on_every_option_passes_with_nothing_sold_out():
    r = variant_result(store_c_sizes({"2-3yrs": "true", "3-4yrs": "true", "4-5yrs": "true"}))
    assert r.status == PASS
    assert "each states availability" in r.evidence[0].note


def test_availability_on_some_options_only_fails():
    r = variant_result(store_c_sizes({"2-3yrs": "true", "3-4yrs": None, "4-5yrs": "true"}))
    assert r.status == FAIL


@pytest.mark.parametrize("attr", ['aria-disabled="true"', 'data-availability="OutOfStock"', 'data-in-stock="0"',
                                  'data-instock="no"', 'data-available="false"'])
def test_each_marking_attribute_on_a_select(attr):
    select = (f'<select name="options[Size]"><option value="1">S</option><option value="2" {attr}>M</option>'
              f'<option value="3">L</option></select>')
    assert variant_result(select).status == PASS


def test_aria_disabled_false_on_every_option_states_availability():
    radios = "".join(f'<input type="radio" name="Size" value="{s}" aria-disabled="false">' for s in "SML")
    assert variant_result(radios).status == PASS

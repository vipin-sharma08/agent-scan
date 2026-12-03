"""Settings in one place. Change them here, not inside the code."""

from __future__ import annotations

import os

VERSION = "0.1"

# The declared user agent. The link must be a page that explains who we are.
# Set AGENTSCAN_REPO_URL if the repo moves. A private repo shows a 404 to a store owner,
# so make it public (or point to a contact page) before any wide scan.
REPO_URL = os.environ.get("AGENTSCAN_REPO_URL", "https://github.com/vipin-sharma08/agent-scan")
USER_AGENT = f"agentscan/{VERSION} (+{REPO_URL})"
ROBOTS_TOKEN = "agentscan"  # the product token that robots.txt rules are matched against

# Politeness
MIN_GAP_S = 6.0  # at most 1 request per 6 seconds per host. At 1 per 2 s Shopify sent 429 after about 4 pages.
TIMEOUT_S = 15.0
RETRIES = 1  # one retry on network errors
# HTTP 429: wait as long as Retry-After says, then try once more.
RATE_LIMIT_RETRIES = 1
RATE_LIMIT_DEFAULT_WAIT_S = 30  # when Retry-After is missing or is a date
RATE_LIMIT_MAX_WAIT_S = 90  # a longer Retry-After means we do not retry
MAX_REDIRECTS = 5
MAX_BODY_BYTES = 3_000_000
WORKERS = 5  # stores scanned in parallel. Each host still gets 1 request per MIN_GAP_S.

# Method
PAGES_PER_STORE = 3  # product pages sampled
MIN_JUDGED_PAGES = 2  # a product check needs at least 2 judged pages, else unknown
POLICY_FALLBACK_PAGES = 2  # FAQ, Terms or Legal pages read when no shipping or returns link exists
POLICY_NEAR_CHARS = 150  # on those pages a number must sit this close to a shipping or return word
MIN_RUN_GAP_S = 3600  # runs must be at least an hour apart
RUNS_PER_STORE = 3  # a check fails only if it fails in 2 of 3 runs
LISTING_MIN_CARDS = 3
LISTING_CARD_LIMIT = 8
LISTING_TRIES = 4  # listing pages fetched before giving up: search, the store's own links, then guesses
LISTING_PASS_SHARE = 0.5  # more than half of the cards need price and stock or sizes
GATE_OVERALL = 0.90
GATE_PER_CHECK = 0.80

# Models. Scans and checks never use a model: they must be repeatable and hand-checkable.
# Claude is used for two writing jobs, both optional (see llm.py):
# (a) Haiku pulls brand, site, round, amount and date out of funding articles (`agentscan leads`),
# (b) Sonnet rewrites rule drafts (`agentscan drafts --polish`).
# Jev (TypeSafe AI) makes the yes/no calls around them (see jev.py).
MODEL_EXTRACT = "claude-haiku-5-5"
MODEL_DRAFT = "claude-sonnet-5-5"

# robots.txt: who is a training crawler, who is a search index, who acts for a user.
AI_AGENTS = {
    "GPTBot": "training",
    "ClaudeBot": "training",
    "Google-Extended": "training",
    "OAI-SearchBot": "search index",
    "PerplexityBot": "search index",
    "ChatGPT-User": "acts for a user",
    "Claude-User": "acts for a user",
    "Perplexity-User": "acts for a user",
}

# Paths we never request, even if robots.txt allows them.
NEVER_PATHS = ("/cart", "/checkout", "/checkouts", "/carts", "/account", "/admin", "/orders")

# Block detection
BLOCK_STATUSES = {403, 429, 430, 503}
# Only strong markers. A normal Cloudflare page also loads a script from /cdn-cgi/challenge-platform/,
# so that string alone is not a block.
BLOCK_BODY_MARKERS = {
    "Cloudflare": ("just a moment...", "attention required! | cloudflare", "cf-browser-verification"),
    "Akamai": ("errors.edgesuite.net", "reference&#32;&#35;18."),
    "DataDome": ("captcha-delivery.com",),
    "PerimeterX": ("px-captcha", "press & hold"),
    "Imperva": ("incapsula incident id", "_incapsula_resource"),
}
BLOCK_PAGE_MAX_BYTES = 60_000  # a challenge page is small. A big 200 page is a real page.

# Check 8: script markers for checkouts that ask for a phone code. Best guesses, see BUILD_LOG.md.
OTP_MARKERS = {
    "GoKwik": ("gokwik",),
    "Shopflo": ("shopflo",),
    "Razorpay Magic Checkout": ("magic-checkout", "razorpay.com/v1/magic", "rzp-magic"),
    "Shiprocket Checkout": ("shiprocketcheckout", "shiprocket-checkout", "fastrr", "checkout.shiprocket"),
    "Simpl": ("getsimpl.com", "simpl-checkout", "simplpay"),
}
UCP_PATH = "/.well-known/ucp"  # Universal Commerce Protocol profile (ucp.dev). One GET, robots.txt still applies.
OTP_LABEL = "likely asks for a phone code before payment; needs a real agent run to confirm"

# Words that mark a product as a gift card or a bundle. These are skipped when sampling.
SKIP_PRODUCT_RE = (
    r"\b(gift\s*-?\s*cards?|e-?gift|gift\s*vouchers?|bundles?|combos?|hampers?|"
    r"build\s+your\s+own|mix\s*(?:and|&)\s*match|sample\s+kit|starter\s+kit)\b"
)

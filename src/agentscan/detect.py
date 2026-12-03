"""Block detection, platform detection and checkout-widget markers."""

from __future__ import annotations

from . import config

# ---------- blocks ----------


def classify_block(status: int | None, headers: dict[str, str], text: str) -> tuple[str | None, str | None]:
    """Return (vendor, reason) if the store refused our agent, else (None, None)."""
    if status is None:
        return None, None
    h = {k.lower(): v for k, v in headers.items()}
    server = h.get("server", "").lower()
    low = text[: config.BLOCK_PAGE_MAX_BYTES].lower() if len(text) <= config.BLOCK_PAGE_MAX_BYTES else ""

    vendor = None
    if h.get("cf-mitigated", "").lower() == "challenge":
        vendor = "Cloudflare"
    if vendor is None:
        for name, markers in config.BLOCK_BODY_MARKERS.items():
            if low and any(m in low for m in markers):
                vendor = name
                break
    if vendor is None and (status in config.BLOCK_STATUSES):
        if "cloudflare" in server or "cf-ray" in h:
            vendor = "Cloudflare"
        elif "akamai" in server:
            vendor = "Akamai"
        elif "datadome" in server or "x-datadome" in h:
            vendor = "DataDome"
        elif "x-px-" in " ".join(h):
            vendor = "PerimeterX"

    if status in config.BLOCK_STATUSES:
        who = f" ({vendor})" if vendor else ""
        what = " too many requests" if status == 429 else ""
        return vendor or "unknown", f"HTTP {status}{what}{who}"
    if status == 200 and vendor:
        return vendor, f"HTTP 200 but the page is a {vendor} challenge"
    return None, None


# ---------- platform ----------


def detect_platform(headers: dict[str, str], html: str) -> str:
    h = {k.lower(): v for k, v in headers.items()}
    low = html.lower()
    if (
        "cdn.shopify.com" in low
        or "x-shopid" in h
        or "x-shopify-stage" in h
        or "shopify.theme" in low
        or "myshopify.com" in low
    ):
        return "Shopify"
    if "woocommerce" in low or "wc-ajax" in low or "wp-content/plugins/woocommerce" in low:
        return "WooCommerce"
    if "magento" in low or "mage-init" in low or "data-mage-init" in low or "/static/version" in low:
        return "Magento"
    if "x-wix-request-id" in h or "static.parastorage.com" in low or "wixstatic.com" in low:
        return "Wix"
    if "cdn11.bigcommerce.com" in low or "bigcommerce" in low:
        return "BigCommerce"
    if "static1.squarespace.com" in low or "squarespace" in low:
        return "Squarespace"
    if low.strip():
        return "custom"
    return "unknown"


# ---------- checkout widgets (check 8) ----------


def find_otp_markers(html: str) -> list[tuple[str, str]]:
    """Return [(vendor, snippet)] for each known checkout widget found in the raw HTML."""
    low = html.lower()
    found = []
    for vendor, markers in config.OTP_MARKERS.items():
        for m in markers:
            i = low.find(m)
            if i != -1:
                start = max(0, i - 60)
                snippet = " ".join(html[start : i + len(m) + 60].split())
                found.append((vendor, snippet))
                break
    return found

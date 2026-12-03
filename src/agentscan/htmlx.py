"""HTML helpers: visible text, structured data, links, prices.

Everything here reads raw HTML only. No JavaScript runs.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from urllib.parse import urljoin

try:  # selectolax 1.0 and later: lexbor only
    from selectolax.lexbor import LexborHTMLParser as HTMLParser
except ImportError:  # older selectolax
    from selectolax.parser import HTMLParser  # type: ignore[no-redef]

CURRENCY_RE = re.compile(
    r"(?:₹|Rs\.?|INR|\$|USD|€|EUR|£|GBP)\s?\d[\d,]*(?:\.\d{1,2})?"
    r"|\d[\d,]*(?:\.\d{1,2})?\s?(?:₹|INR|USD|EUR|GBP)(?![a-z])",
    re.IGNORECASE,
)
STOCK_WORDS_RE = re.compile(
    r"\b(in stock|out of stock|sold out|limited stock|low stock|only \d+ (?:items? |units? |pieces? )?left"
    r"|few left|currently unavailable|pre-?order)\b",
    re.IGNORECASE,
)
SIZE_TOKEN_RE = re.compile(r"(?<![A-Za-z0-9])(?:XXS|XS|S|M|L|XL|XXL|XXXL|3XL|4XL)(?![A-Za-z0-9])")


def collapse(s: str, limit: int = 220) -> str:
    s = " ".join(s.split())
    return s if len(s) <= limit else s[: limit - 3] + "..."


def snippet_around(html: str, pattern: str | re.Pattern[str], before: int = 8, after: int = 190) -> str | None:
    """A whitespace-collapsed slice of the raw HTML around the first match."""
    m = re.search(pattern, html, re.IGNORECASE) if isinstance(pattern, str) else pattern.search(html)
    if not m:
        return None
    return collapse(html[max(0, m.start() - before) : m.end() + after], before + after + 20)


# ---------- visible text ----------

_DROP_TAGS = ["script", "style", "noscript", "template", "head", "svg"]
_HIDDEN_SELECTORS = ['[hidden]', '[style*="display:none"]', '[style*="display: none"]']


def visible_tree(html: str) -> HTMLParser:
    """A tree with scripts, styles, templates and obviously hidden nodes removed."""
    tree = HTMLParser(html)
    tree.strip_tags(_DROP_TAGS)
    for sel in _HIDDEN_SELECTORS:
        try:
            for node in tree.css(sel):
                node.decompose()
        except Exception:  # a selector the engine does not support
            continue
    return tree


def visible_text(html: str) -> str:
    tree = visible_tree(html)
    root = tree.body or tree.root
    return " ".join((root.text(separator=" ", strip=True) if root else "").split())


MAIN_MIN_CHARS = 150


def main_text(html: str) -> str:
    """Visible text of <main> or [role="main"] if it holds 150+ characters, else of the whole body.

    Menus and footers often show prices ("From Rs. 1,590") that are not the policy.
    """
    tree = visible_tree(html)
    for sel in ("main", '[role="main"]'):
        node = tree.css_first(sel)
        if node is not None:
            text = " ".join(node.text(separator=" ", strip=True).split())
            if len(text) >= MAIN_MIN_CHARS:
                return text
    root = tree.body or tree.root
    return " ".join((root.text(separator=" ", strip=True) if root else "").split())


def page_title(html: str) -> str:
    tree = HTMLParser(html)
    node = tree.css_first("title")
    return collapse(node.text(), 120) if node else ""


# ---------- structured data ----------


@dataclass
class OfferInfo:
    price: str | None = None
    currency: str | None = None
    availability: str | None = None  # e.g. InStock, OutOfStock


@dataclass
class ProductInfo:
    name: str | None
    source: str  # json-ld or microdata
    types: list[str]
    offers: list[OfferInfo] = field(default_factory=list)
    variants: list["ProductInfo"] = field(default_factory=list)


@dataclass
class StructuredData:
    products: list[ProductInfo] = field(default_factory=list)
    jsonld_blocks: int = 0
    jsonld_errors: int = 0
    jsonld_types: list[str] = field(default_factory=list)
    microdata_types: list[str] = field(default_factory=list)
    snippet: str | None = None  # exact slice of the raw HTML that shows the Product


def _type_names(node: dict) -> list[str]:
    t = node.get("@type", node.get("type"))
    items = t if isinstance(t, list) else [t]
    return [str(x).rsplit("/", 1)[-1].rsplit(":", 1)[-1] for x in items if isinstance(x, (str, int))]


def _first(value):
    if isinstance(value, list):
        return value[0] if value else None
    return value


def _scalar(value) -> str | None:
    value = _first(value)
    if value is None:
        return None
    if isinstance(value, dict):
        value = value.get("@value", value.get("value", value.get("name")))
    return None if value is None else str(value)


def _offer_info(offer: dict) -> OfferInfo:
    price = _scalar(offer.get("price"))
    if price is None:
        price = _scalar(offer.get("lowPrice"))
    if price is None:
        spec = _first(offer.get("priceSpecification"))
        if isinstance(spec, dict):
            price = _scalar(spec.get("price"))
    currency = _scalar(offer.get("priceCurrency"))
    if currency is None:
        spec = _first(offer.get("priceSpecification"))
        if isinstance(spec, dict):
            currency = _scalar(spec.get("priceCurrency"))
    avail = _scalar(offer.get("availability"))
    if avail:
        avail = avail.rsplit("/", 1)[-1].rsplit(":", 1)[-1]
    return OfferInfo(price=price, currency=currency, availability=avail)


def _offers(node: dict) -> list[OfferInfo]:
    raw = node.get("offers")
    out: list[OfferInfo] = []
    for offer in raw if isinstance(raw, list) else [raw]:
        if not isinstance(offer, dict):
            continue
        if offer.get("offers"):  # AggregateOffer that lists its offers
            out.extend(_offers(offer))
        else:
            out.append(_offer_info(offer))
    return out


def _product_from(node: dict, source: str) -> ProductInfo:
    variants = []
    raw_variants = node.get("hasVariant")
    for v in raw_variants if isinstance(raw_variants, list) else [raw_variants]:
        if isinstance(v, dict):
            variants.append(_product_from(v, source))
    return ProductInfo(
        name=_scalar(node.get("name")),
        source=source,
        types=_type_names(node),
        offers=_offers(node),
        variants=variants,
    )


_WALK_KEYS = ("@graph", "mainEntity", "hasVariant", "itemListElement", "item")


def _walk(obj, out: list[dict], depth: int = 0) -> None:
    if depth > 8:
        return
    if isinstance(obj, list):
        for x in obj:
            _walk(x, out, depth + 1)
    elif isinstance(obj, dict):
        out.append(obj)
        for key in _WALK_KEYS:
            if key in obj:
                _walk(obj[key], out, depth + 1)


def _is_product_type(types: list[str]) -> bool:
    return any(t in ("Product", "ProductGroup", "IndividualProduct", "ProductModel") for t in types)


def _load_json(raw: str):
    raw = raw.strip()
    for text in (raw, re.sub(r"<!--.*?-->", "", raw, flags=re.S), re.sub(r",\s*([}\]])", r"\1", raw)):
        try:
            return json.loads(text, strict=False)
        except (json.JSONDecodeError, ValueError):
            continue
    return None


def extract_structured(html: str, url: str = "") -> StructuredData:
    """Find schema.org Product data in JSON-LD and microdata."""
    sd = StructuredData()
    tree = HTMLParser(html)
    for node in tree.css('script[type="application/ld+json"]'):
        sd.jsonld_blocks += 1
        data = _load_json(node.text() or "")
        if data is None:
            sd.jsonld_errors += 1
            continue
        nodes: list[dict] = []
        _walk(data, nodes)
        for n in nodes:
            types = _type_names(n)
            sd.jsonld_types.extend(t for t in types if t not in sd.jsonld_types)
            if _is_product_type(types):
                sd.products.append(_product_from(n, "json-ld"))
    if re.search(r'itemtype\s*=\s*["\']https?://schema\.org/Product', html, re.IGNORECASE):
        try:
            import extruct

            md = extruct.extract(html, base_url=url or None, syntaxes=["microdata"], uniform=True).get("microdata", [])
        except Exception:
            md = []
        nodes = []
        _walk(md, nodes)
        for n in nodes:
            types = _type_names(n)
            sd.microdata_types.extend(t for t in types if t not in sd.microdata_types)
            if _is_product_type(types):
                sd.products.append(_product_from(n, "microdata"))
    if sd.products:
        if sd.products[0].source == "json-ld":
            sd.snippet = snippet_around(html, r'"@type"\s*:\s*(?:\[[^\]]*)?"(?:schema:)?Product(?:Group)?"')
        else:
            sd.snippet = snippet_around(html, r'itemtype\s*=\s*["\']https?://schema\.org/Product')
    return sd


# ---------- links ----------


@dataclass
class Link:
    href: str
    text: str
    in_footer: bool


def extract_links(html: str, base: str) -> list[Link]:
    tree = HTMLParser(html)
    footer_ids: set[int] = set()
    for node in tree.css('footer a[href], [class*="footer"] a[href], [id*="footer"] a[href]'):
        footer_ids.add(node.mem_id)
    links = []
    for node in tree.css("a[href]"):
        href = (node.attributes.get("href") or "").strip()
        if not href or href.startswith(("#", "javascript:", "mailto:", "tel:")):
            continue
        links.append(Link(urljoin(base, href), collapse(node.text(separator=" ", strip=True), 80), node.mem_id in footer_ids))
    return links


# ---------- price ----------

_PRICE_NODE_SELECTORS = '[class*="price"], [id*="price"], [itemprop="price"], [data-price], [class*="Price"]'


def find_price_text(html: str) -> tuple[str, str] | None:
    """Return (exact element html, matched price text) for a price shown as text."""
    tree = visible_tree(html)
    for node in tree.css(_PRICE_NODE_SELECTORS):
        text = " ".join(node.text(separator=" ", strip=True).split())
        m = CURRENCY_RE.search(text)
        if m:
            return collapse(node.html or text, 200), m.group(0)
        content = node.attributes.get("content") or node.attributes.get("data-price")
        if content and re.fullmatch(r"\d[\d,]*(?:\.\d+)?", content.strip()):
            return collapse(node.html or content, 200), content
    return None


def find_price_meta(html: str) -> tuple[str, str, str] | None:
    """og:price / product:price meta tags. Returns (snippet, amount, currency)."""
    tree = HTMLParser(html)
    amount = currency = None
    for node in tree.css("meta[property], meta[name]"):
        key = (node.attributes.get("property") or node.attributes.get("name") or "").lower()
        val = node.attributes.get("content")
        if key in ("og:price:amount", "product:price:amount") and val:
            amount = val
        if key in ("og:price:currency", "product:price:currency") and val:
            currency = val
    if amount and currency:
        return f"meta price {amount} {currency}", amount, currency
    return None


def price_only_in_scripts(html: str) -> bool:
    return bool(re.search(r'"price"\s*:\s*"?\d', html))

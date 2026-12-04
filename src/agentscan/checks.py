"""The 9 checks. Each one reads a Snapshot and returns a CheckResult.

Rules for every check:
- pass, fail or unknown, with evidence: URL, HTTP status, and the exact snippet or the reason.
- unknown never counts as a fail.
- if the store refused our agent, the result is "blocked". That is a result, not unknown.
- product-page checks pass if 2 of 3 pages pass.
- an HTTP 429 that lasts after waiting is "blocked" on the home page and "unknown" on any other page.
  A 429 on page 5 measures how many pages we asked for, not whether an agent can read the store.
"""

from __future__ import annotations

import json
import math
import re
from dataclasses import dataclass, field
from urllib.parse import urljoin, urlsplit

from . import config
from .detect import find_otp_markers
from .discover import looks_like_product_url
from .htmlx import (
    CURRENCY_RE,
    SIZE_TOKEN_RE,
    STOCK_WORDS_RE,
    HTMLParser,
    StructuredData,
    collapse,
    extract_structured,
    find_price_meta,
    find_price_text,
    main_text,
    price_only_in_scripts,
    snippet_around,
    visible_text,
    visible_tree,
)
from .models import (
    BLOCKED,
    FAIL,
    NO_SIGNAL,
    PASS,
    SIGNAL,
    UNKNOWN,
    CheckResult,
    Evidence,
    Resp,
    StoreRow,
)
from .robots import Robots


@dataclass
class Snapshot:
    """Everything fetched for one store in one run. The checks read this and fetch nothing."""

    row: StoreRow
    base: str
    platform: str = "unknown"
    robots: Robots | None = None
    robots_resp: Resp | None = None
    home: Resp | None = None
    products: list[Resp] = field(default_factory=list)
    product_note: str = ""
    policies: dict[str, list[Resp]] = field(default_factory=lambda: {"shipping": [], "returns": []})
    listing: Resp | None = None
    listing_note: str = ""
    ucp: Resp | None = None  # /.well-known/ucp


# ---------- shared helpers ----------


def _structured(r: Resp) -> StructuredData:
    if "sd" not in r.memo:
        r.memo["sd"] = extract_structured(r.text, r.url)
    return r.memo["sd"]


def _vis(r: Resp) -> str:
    if "vis" not in r.memo:
        r.memo["vis"] = visible_text(r.text)
    return r.memo["vis"]


RATE_LIMITED = "rate limited: HTTP 429 even after waiting, so not judged"


def _main(r: Resp) -> str:
    if "main" not in r.memo:
        r.memo["main"] = main_text(r.text)
    return r.memo["main"]


def _ev(r: Resp, note: str) -> Evidence:
    return Evidence(url=r.url, status=r.status, note=collapse(note, 260))


def _result(cid: int, key: str, name: str, status: str, reason: str, ev: list[Evidence], **kw) -> CheckResult:
    return CheckResult(check_id=cid, key=key, name=name, status=status, reason=reason, evidence=ev, **kw)


def _hidden(cid: int, key: str, name: str, snap: Snapshot) -> CheckResult | None:
    """If the store refused our agent on the home page, every page check is blocked."""
    home = snap.home
    if home is None or home.skipped:
        why = home.short() if home else "home page was not fetched"
        return _result(cid, key, name, UNKNOWN, f"home page not read: {why}", [_ev(home, why)] if home else [])
    if home.blocked:
        return _result(
            cid, key, name, BLOCKED,
            f"the store refused our agent on the home page ({home.block_reason}), so this was hidden from us",
            [_ev(home, home.block_reason or "blocked")],
        )
    return None


@dataclass
class PageVerdict:
    status: str
    resp: Resp
    note: str


def _combine(cid: int, key: str, name: str, verdicts: list[PageVerdict], what: str) -> CheckResult:
    passes = sum(v.status == PASS for v in verdicts)
    fails = sum(v.status == FAIL for v in verdicts)
    blocked = sum(v.status == BLOCKED for v in verdicts)
    unknown = sum(v.status == UNKNOWN for v in verdicts)
    evaluated = passes + fails + blocked
    ev = [_ev(v.resp, f"{v.status.upper()}: {v.note}") for v in verdicts]
    if evaluated == 0:
        whys = "; ".join(dict.fromkeys(v.note for v in verdicts))
        return _result(cid, key, name, UNKNOWN, f"no product page could be judged ({unknown} unknown: {whys})", ev,
                       pages_passed=0, pages_checked=0)
    if evaluated < config.MIN_JUDGED_PAGES:
        return _result(cid, key, name, UNKNOWN,
                       f"only {evaluated} product page could be judged (need {config.MIN_JUDGED_PAGES}); "
                       f"{passes} passed, {unknown} unknown", ev, pages_passed=passes, pages_checked=evaluated)
    need = max(1, math.ceil(2 * evaluated / 3))
    if passes >= need:
        status = PASS
    elif blocked > fails:
        status = BLOCKED
    else:
        status = FAIL
    extra = f", {unknown} unknown" if unknown else ""
    return _result(cid, key, name, status, f"{what}: {passes} of {evaluated} product pages pass{extra}", ev,
                   pages_passed=passes, pages_checked=evaluated)


def _product_check(snap: Snapshot, cid: int, key: str, name: str, what: str, judge) -> CheckResult:
    hidden = _hidden(cid, key, name, snap)
    if hidden:
        return hidden
    if not snap.products:
        return _result(cid, key, name, UNKNOWN, f"no product pages to test. {snap.product_note}".strip(), [])
    verdicts = []
    for r in snap.products:
        if r.skipped:
            verdicts.append(PageVerdict(UNKNOWN, r, r.short()))
        elif r.rate_limited:
            verdicts.append(PageVerdict(UNKNOWN, r, RATE_LIMITED))
        elif r.blocked:
            verdicts.append(PageVerdict(BLOCKED, r, r.block_reason or "blocked"))
        elif not r.real_html:
            verdicts.append(PageVerdict(UNKNOWN, r, f"not a readable page ({r.short()})"))
        else:
            status, note = judge(r)
            verdicts.append(PageVerdict(status, r, note))
    return _combine(cid, key, name, verdicts, what)


def _all_products(sd: StructuredData):
    for p in sd.products:
        yield p
        yield from p.variants


# ---------- 1. Gets in ----------


def ai_robots_summary(snap: Snapshot) -> dict[str, dict]:
    robots = snap.robots
    if robots is None:
        return {}
    sample = urlsplit(snap.products[0].url).path if snap.products else "/products/example"
    out = {}
    for agent, role in config.AI_AGENTS.items():
        out[agent] = {
            "role": role,
            "home": robots.allowed(agent, "/"),
            "product": robots.allowed(agent, sample),
        }
    return out


def _robots_sentence(summary: dict[str, dict]) -> str:
    if not summary:
        return "robots.txt not read"
    parts = []
    for role in ("training", "search index", "acts for a user"):
        shut = [a for a, d in summary.items() if d["role"] == role and not (d["home"] and d["product"])]
        parts.append(f"{role}: {', '.join(shut) if shut else 'none'} shut out")
    return "robots.txt for AI bots: " + "; ".join(parts)


def _gets_in_status(r: Resp, is_home: bool = False) -> tuple[str, str]:
    if r.skipped:
        return UNKNOWN, r.short()
    if r.rate_limited and not is_home:
        return UNKNOWN, RATE_LIMITED
    if r.blocked:
        return BLOCKED, r.block_reason or "blocked"
    if r.error:
        return FAIL, r.short()
    if r.status != 200:
        return FAIL, f"HTTP {r.status}"
    if not r.real_html:
        return FAIL, f"HTTP 200 but not real HTML ({len(r.text)} bytes, {r.content_type or 'no content-type'})"
    return PASS, f"HTTP 200, {len(r.text)} bytes of HTML"


def check_gets_in(snap: Snapshot) -> CheckResult:
    cid, key, name = 1, "gets_in", "Gets in"
    summary = ai_robots_summary(snap)
    info = {"ai_robots": summary}
    sentence = _robots_sentence(summary)
    home = snap.home
    if home is None:
        return _result(cid, key, name, UNKNOWN, "home page was not fetched", [], info=info)
    h_status, h_note = _gets_in_status(home, is_home=True)
    ev = [_ev(home, f"home: {h_note}")]
    if snap.robots_resp is not None:
        ev.append(_ev(snap.robots_resp, sentence))
    if h_status == UNKNOWN:
        return _result(cid, key, name, UNKNOWN, f"home page not requested. {sentence}", ev, info=info)
    if h_status != PASS:
        return _result(cid, key, name, h_status, f"home page: {h_note}. {sentence}", ev, info=info,
                       pages_passed=0, pages_checked=1)
    if not snap.products:
        return _result(cid, key, name, UNKNOWN, f"home page reads fine but no product pages were sampled. {snap.product_note} {sentence}".strip(),
                       ev, info=info)
    results = []
    for i, r in enumerate(snap.products, 1):
        st, note = _gets_in_status(r)
        results.append(st)
        ev.append(_ev(r, f"product {i}: {note}"))
    judged = [s for s in results if s != UNKNOWN]
    if len(judged) < config.MIN_JUDGED_PAGES:
        return _result(cid, key, name, UNKNOWN,
                       f"home page reads fine but only {len(judged)} product page could be judged "
                       f"(need {config.MIN_JUDGED_PAGES}). {sentence}", ev, info=info)
    passes, blocked = judged.count(PASS), judged.count(BLOCKED)
    need = max(1, math.ceil(2 * len(judged) / 3))
    if passes >= need:
        status = PASS
    elif blocked > judged.count(FAIL):
        status = BLOCKED
    else:
        status = FAIL
    return _result(cid, key, name, status,
                   f"home page and {passes} of {len(judged)} product pages read fine. {sentence}", ev, info=info,
                   pages_passed=passes, pages_checked=len(judged))


# ---------- 2. Product schema ----------


def _judge_schema(r: Resp) -> tuple[str, str]:
    sd = _structured(r)
    if sd.products:
        p = sd.products[0]
        return PASS, f"{p.source} {'/'.join(p.types)} '{p.name}'. {sd.snippet or ''}"
    seen = ", ".join(sd.jsonld_types + sd.microdata_types) or "none"
    bad = f", {sd.jsonld_errors} unreadable JSON-LD block(s)" if sd.jsonld_errors else ""
    return FAIL, f"no schema.org Product in JSON-LD or microdata ({sd.jsonld_blocks} JSON-LD blocks{bad}; types seen: {seen})"


def check_schema(snap: Snapshot) -> CheckResult:
    return _product_check(snap, 2, "product_schema", "Product schema", "schema.org Product", _judge_schema)


# ---------- 3. Price is text ----------


def _judge_price(r: Resp) -> tuple[str, str]:
    sd = _structured(r)
    for p in _all_products(sd):
        for o in p.offers:
            if o.price and o.currency:
                return PASS, f"schema offer price {o.price} {o.currency}. {sd.snippet or ''}"
    meta = find_price_meta(r.text)
    if meta:
        return PASS, meta[0]
    found = find_price_text(r.text)
    if found:
        return PASS, f"price shown as text '{found[1]}': {found[0]}"
    if price_only_in_scripts(r.text):
        return FAIL, "a price appears only inside scripts, not as text, schema or meta tags"
    return FAIL, "no price and currency found in the raw HTML"


def check_price(snap: Snapshot) -> CheckResult:
    return _product_check(snap, 3, "price_text", "Price is text", "price and currency in raw HTML", _judge_price)


# ---------- 4. Stock stated ----------


def _judge_stock(r: Resp) -> tuple[str, str]:
    sd = _structured(r)
    for p in _all_products(sd):
        for o in p.offers:
            if o.availability:
                return PASS, f"schema availability {o.availability}. {sd.snippet or ''}"
    m = STOCK_WORDS_RE.search(_vis(r))
    if m:
        v = _vis(r)
        return PASS, f"stock stated in words: '{collapse(v[max(0, m.start() - 40) : m.end() + 40], 120)}'"
    return FAIL, "no availability in schema and no in stock / out of stock / sold out words in the visible HTML"


def check_stock(snap: Snapshot) -> CheckResult:
    return _product_check(snap, 4, "stock_stated", "Stock stated", "stock stated in raw HTML", _judge_stock)


# ---------- 5. Variants readable ----------

_VARIANT_NAME = re.compile(r"option|variant|size|colou?r|shade|fit|\bid\b", re.IGNORECASE)
_NOT_VARIANT = re.compile(r"quantity|qty|country|currency|language|sort|filter|locale|selling_plan|purchase|subscription|shipping|payment|province", re.IGNORECASE)
_SOLD = re.compile(r"sold[\s-]*out|unavailable|out of stock|soldout", re.IGNORECASE)
# Attributes a theme uses to state stock on each option, e.g. data-available="false".
_STOCK_ATTRS = ("data-available", "data-availability", "data-in-stock", "data-instock")
_NO_STOCK = {"false", "0", "no", "outofstock"}


def _option_state(node) -> tuple[bool, bool]:
    """(marked unavailable, states availability) from the option's own attributes."""
    attrs = node.attributes
    stated = False
    marked = "disabled" in attrs
    aria = attrs.get("aria-disabled")
    if aria is not None:
        stated = True
        marked = marked or aria.strip().lower() == "true"
    for a in _STOCK_ATTRS:
        if a in attrs:
            stated = True
            value = (attrs.get(a) or "").strip().lower().rsplit("/", 1)[-1].replace("_", "").replace("-", "")
            marked = marked or value in _NO_STOCK
    return marked, stated or marked


@dataclass
class _VariantMarkup:
    options: int = 0
    marked: int = 0
    stated: int = 0  # options whose attributes state availability, in stock or not
    example: str = ""


def _markup_variants(html: str) -> _VariantMarkup:
    tree = HTMLParser(html)
    best = _VariantMarkup()

    def consider(n: int, marked: int, stated: int, example: str) -> None:
        nonlocal best
        if n >= 2 and (n, marked, stated) > (best.options, best.marked, best.stated):
            best = _VariantMarkup(n, marked, stated, example)

    for sel in tree.css("select"):
        ident = " ".join(filter(None, [sel.attributes.get("name"), sel.attributes.get("id"), sel.attributes.get("class")]))
        if not _VARIANT_NAME.search(ident) or _NOT_VARIANT.search(ident):
            continue
        real = []
        for o in sel.css("option"):
            text = " ".join(o.text(separator=" ", strip=True).split())
            if o.attributes.get("value") in (None, "") or re.match(r"(select|choose|pick)\b", text, re.IGNORECASE):
                continue
            real.append((o, text))
        states = [_option_state(o) for o, _ in real]
        marked = sum(1 for (o, t), (m, _) in zip(real, states) if m or _SOLD.search(t))
        stated = sum(1 for (o, t), (m, st) in zip(real, states) if st or _SOLD.search(t))
        consider(len(real), marked, stated, collapse(sel.html or "", 200))

    labels = {}
    for lab in tree.css("label[for]"):
        labels[lab.attributes.get("for")] = lab
    groups: dict[str, list] = {}
    for inp in tree.css('input[type="radio"]'):
        gname = inp.attributes.get("name") or ""
        if not _VARIANT_NAME.search(gname) or _NOT_VARIANT.search(gname):
            continue
        groups.setdefault(gname, []).append(inp)
    for gname, inputs in groups.items():
        marked = stated = 0
        for inp in inputs:
            lab = labels.get(inp.attributes.get("id"))
            blob = " ".join(
                filter(None, [inp.attributes.get("class"), lab.attributes.get("class") if lab else "", lab.text() if lab else ""])
            )
            m, st = _option_state(inp)
            sold = bool(_SOLD.search(blob))
            marked += m or sold
            stated += st or sold
        consider(len(inputs), marked, stated, collapse(inputs[0].html or "", 200))
    return best


def _judge_variants(r: Resp) -> tuple[str, str]:
    sd = _structured(r)
    schema_states: list[str | None] = []
    for p in sd.products:
        if p.variants:
            schema_states += [(v.offers[0].availability if v.offers else None) for v in p.variants]
        elif len(p.offers) >= 2:
            schema_states += [o.availability for o in p.offers]
        if len(schema_states) >= 2:
            break
    markup = _markup_variants(r.text)
    if len(schema_states) < 2 and markup.options < 2:
        return UNKNOWN, "no size or colour choices in the raw HTML (the product has none, or a script adds them)"
    if len(schema_states) >= 2 and all(schema_states):
        return PASS, f"{len(schema_states)} variants, each offer states availability. {sd.snippet or ''}"
    if markup.marked > 0:
        return PASS, f"{markup.options} options, {markup.marked} marked sold out or unavailable in the markup: {markup.example}"
    if markup.options >= 2 and markup.stated == markup.options:
        return PASS, f"{markup.options} options, each states availability in its attributes (none sold out): {markup.example}"
    return FAIL, (
        f"{max(len(schema_states), markup.options)} variants shown but none states availability "
        f"(schema offers with availability: {sum(1 for s in schema_states if s)} of {len(schema_states)}; "
        f"options marked sold out in markup: {markup.marked})"
    )


def check_variants(snap: Snapshot) -> CheckResult:
    return _product_check(snap, 5, "variants_readable", "Variants readable", "each variant states availability", _judge_variants)


# ---------- 6. Shipping and returns stated ----------

# "[\s-]*" so "a 15-day return policy" counts, not only "15 days".
_DAYS = re.compile(r"\b\d{1,3}(?:\s*(?:-|–|to)\s*\d{1,3})?[\s-]*(?:calendar\s+|business\s+|working\s+)?days?\b", re.IGNORECASE)
_TIME = re.compile(
    r"\b\d{1,3}(?:\s*(?:-|–|to)\s*\d{1,3})?[\s-]*(?:calendar\s+|business\s+|working\s+)?(?:days?|hours?|hrs)\b"
    r"|\b(?:same|next)[\s-]day\b|\bovernight\b",
    re.IGNORECASE,
)
_FREE = re.compile(r"\bfree\s+(?:shipping|delivery)\b|\bno\s+(?:shipping|delivery)\s+(?:charges?|fees?)\b", re.IGNORECASE)
_RETURN_WORDS = re.compile(r"return|refund|exchange", re.IGNORECASE)
_SHIP_WORDS = re.compile(r"ship|deliver|dispatch|arrive", re.IGNORECASE)


def _near(rx: re.Pattern[str], words: re.Pattern[str], text: str) -> re.Match[str] | None:
    """First match of rx with one of the words within POLICY_NEAR_CHARS characters."""
    n = config.POLICY_NEAR_CHARS
    for m in rx.finditer(text):
        if words.search(text[max(0, m.start() - n) : m.end() + n]):
            return m
    return None


def policy_text_ok(kind: str, text: str, strict: bool = False) -> tuple[bool, str]:
    """strict: for FAQ, Terms or Legal pages, which hold many numbers. The number must sit
    near a return word (returns) or a shipping word (shipping)."""
    if kind == "returns":
        if strict:
            m = _near(_DAYS, _RETURN_WORDS, text)
        else:
            m = _DAYS.search(text) if _RETURN_WORDS.search(text) else None
        if m:
            return True, f"returns page gives a time limit: '{collapse(text[max(0, m.start() - 50) : m.end() + 50], 120)}'"
        return False, "returns page names no number of days" + (" near a return word" if strict else "")
    if strict:
        cost = _near(CURRENCY_RE, _SHIP_WORDS, text) or _FREE.search(text)
        time_ = _near(_TIME, _SHIP_WORDS, text)
    else:
        cost = CURRENCY_RE.search(text) or _FREE.search(text)
        time_ = _TIME.search(text) if _SHIP_WORDS.search(text) else None
    hit = cost or time_
    if hit:
        what = "cost" if cost else "delivery time"
        return True, f"shipping page gives a {what}: '{collapse(text[max(0, hit.start() - 50) : hit.end() + 50], 120)}'"
    return False, "shipping page gives no cost and no delivery time" + (" near a shipping word" if strict else "")


def _judge_policy(kind: str, pages: list[Resp]) -> tuple[str, str, list[Evidence]]:
    if not pages:
        return FAIL, f"no {kind} page, and no FAQ, Terms or Legal page, linked from the home page, footer or product pages", []
    ev: list[Evidence] = []
    unreadable = 0
    rate_limited = 0
    first_fail = ""
    for r in pages:
        if r.skipped == "pdf":
            ev.append(_ev(r, f"{kind} policy is a PDF"))
            first_fail = first_fail or f"{kind} policy is a PDF, not text"
            continue
        if r.skipped:
            ev.append(_ev(r, r.short()))
            unreadable += 1
            continue
        if r.rate_limited:
            ev.append(_ev(r, RATE_LIMITED))
            rate_limited += 1
            continue
        if r.blocked:
            ev.append(_ev(r, f"BLOCKED: {r.block_reason}"))
            return BLOCKED, f"the store refused our agent on the {kind} page", ev
        if r.error or r.status != 200 or not r.is_html:
            ev.append(_ev(r, r.short()))
            unreadable += 1
            continue
        text = _main(r)
        if len(text) < 150:
            ev.append(_ev(r, f"only {len(text)} characters of readable text (image or script page?)"))
            first_fail = first_fail or f"{kind} page has almost no readable text"
            continue
        via = r.memo.get("via")
        ok, note = policy_text_ok(kind, text, strict=bool(via))
        if via:
            note = f"{via} page (no {kind} page linked) " + note.removeprefix(f"{kind} page ")
        ev.append(_ev(r, note))
        if ok:
            return PASS, note, ev
        first_fail = first_fail or note
    if first_fail:
        return FAIL, first_fail, ev
    if rate_limited:
        return UNKNOWN, f"{kind} page {RATE_LIMITED}", ev
    return UNKNOWN, f"the {kind} page could not be read ({unreadable} tried)", ev


def check_policies(snap: Snapshot) -> CheckResult:
    cid, key, name = 6, "shipping_returns", "Shipping and returns stated"
    hidden = _hidden(cid, key, name, snap)
    if hidden:
        return hidden
    ev: list[Evidence] = []
    states = {}
    for kind in ("shipping", "returns"):
        st, note, e = _judge_policy(kind, snap.policies.get(kind, []))
        states[kind] = (st, note)
        ev += e or [Evidence(url=snap.base + "/", status=snap.home.status if snap.home else None, note=note)]
    sts = [s for s, _ in states.values()]
    reason = f"shipping: {states['shipping'][0]}. returns: {states['returns'][0]}. {states['returns'][1] if states['returns'][0] != PASS else states['shipping'][1]}"
    if all(s == PASS for s in sts):
        status = PASS
        reason = f"shipping and returns both stated. {states['shipping'][1]} {states['returns'][1]}"
    elif FAIL in sts:
        status = FAIL
    elif BLOCKED in sts:
        status = BLOCKED
    else:
        status = UNKNOWN
    return _result(cid, key, name, status, reason, ev)


# ---------- 7. Facts on the listing page ----------


def listing_cards(html: str, base: str, limit: int = config.LISTING_CARD_LIMIT) -> list[str]:
    """Visible text of each product card on a listing or search page."""
    tree = visible_tree(html)
    tree.strip_tags(["nav", "header", "footer"])
    host = urlsplit(base).netloc

    def keys_in(node) -> set[str]:
        out = set()
        for a in node.css("a[href]"):
            u = urlsplit(urljoin(base, a.attributes.get("href") or ""))
            if u.netloc == host and looks_like_product_url(u.path):
                out.add(u.path)
        return out

    cards: dict[str, str] = {}
    for a in tree.css("a[href]"):
        u = urlsplit(urljoin(base, a.attributes.get("href") or ""))
        if u.netloc != host or not looks_like_product_url(u.path) or u.path in cards:
            continue
        node = a
        for _ in range(6):
            parent = node.parent
            if parent is None or parent.tag in ("body", "html", "main", "[document]"):
                break
            if keys_in(parent) - {u.path}:
                break
            node = parent
        cards[u.path] = " ".join((_card_text(node) + _card_attr_facts(node)).split())
        if len(cards) >= limit:
            break
    return list(cards.values())


def _is_class_hidden(n) -> bool:
    """class="hidden" with no responsive prefix (Tailwind's "hidden md:block" shows on desktop)."""
    tokens = (n.attributes.get("class") or "").split() if n.attributes else []
    return "hidden" in tokens and not any(":" in t for t in tokens)


def _card_text(node) -> str:
    """Card text without class="hidden" labels. Shopify themes put a hidden "Sold out" label in
    every card and show it only when the item sells out, so it does not state stock."""
    hidden = [n.text(separator=" ", strip=True) for n in node.css("[class]") if _is_class_hidden(n)]
    text = node.text(separator=" ", strip=True)
    for h in hidden:
        if h:
            text = text.replace(h, " ", 1)
    return text


_CARD_STOCK_ATTRS = ("data-available", "data-availability", "data-in-stock", "data-instock", "data-stock")
_CARD_SIZE_ATTRS = ("data-sizes-available", "data-sizes", "data-variant-sizes")


def _card_attr_facts(node) -> str:
    """Stock and sizes a card states in its own attributes, written out as words.

    Some themes put them on the card element, e.g. <product-card data-available="true"
    data-sizes-available=",S,M,L,">. A plain agent reading the HTML can read these.
    """
    out: list[str] = []
    for n in [node, *node.css("*")]:
        attrs = n.attributes or {}
        for a in _CARD_STOCK_ATTRS:
            v = (attrs.get(a) or "").strip().lower()
            if v in ("true", "1", "yes", "instock", "in stock"):
                out.append("in stock")
            elif v in ("false", "0", "no", "outofstock", "out of stock"):
                out.append("out of stock")
        for a in _CARD_SIZE_ATTRS:
            sizes = [x.strip() for x in re.split(r"[,|/]", attrs.get(a) or "") if x.strip()]
            if len(sizes) >= 2:
                out.append("sizes " + " ".join(sizes))
    return (" " + " ".join(dict.fromkeys(out))) if out else ""


_BEHIND_CLICK = re.compile(r"select\s+(?:a\s+)?size|choose\s+(?:a\s+)?(?:size|option)|\badd\b|quick\s*(?:add|view|shop)",
                           re.IGNORECASE)


def check_listing(snap: Snapshot) -> CheckResult:
    cid, key, name = 7, "listing_facts", "Facts on the search or listing page"
    hidden = _hidden(cid, key, name, snap)
    if hidden:
        return hidden
    r = snap.listing
    if r is None:
        return _result(cid, key, name, UNKNOWN, f"no listing page could be fetched. {snap.listing_note}".strip(), [])
    if r.rate_limited:
        return _result(cid, key, name, UNKNOWN, f"listing page {RATE_LIMITED}", [_ev(r, RATE_LIMITED)])
    if r.blocked:
        return _result(cid, key, name, BLOCKED, f"the store refused our agent on the listing page ({r.block_reason})",
                       [_ev(r, r.block_reason or "blocked")])
    if not r.real_html:
        return _result(cid, key, name, UNKNOWN, f"listing page not readable ({r.short()}). {snap.listing_note}".strip(),
                       [_ev(r, r.short())])
    cards = listing_cards(r.text, snap.base)
    if len(cards) < config.LISTING_MIN_CARDS:
        return _result(cid, key, name, UNKNOWN,
                       f"found {len(cards)} product cards in the raw HTML (need {config.LISTING_MIN_CARDS}). {snap.listing_note}".strip(),
                       [_ev(r, f"{len(cards)} cards")])
    complete = 0
    with_price = 0
    with_stock = 0
    hidden = 0
    notes = []
    for text in cards:
        price = CURRENCY_RE.search(text)
        stock = STOCK_WORDS_RE.search(text)
        sizes = len(set(SIZE_TOKEN_RE.findall(text))) >= 2
        with_price += bool(price)
        with_stock += bool(stock or sizes)
        hidden += bool(_BEHIND_CLICK.search(text)) and not (stock or sizes)
        ok = bool(price and (stock or sizes))
        complete += ok
        if len(notes) < 3:
            notes.append(f"{'OK' if ok else 'MISSING'}: {collapse(text, 110)}")
    share = complete / len(cards)
    status = PASS if share > config.LISTING_PASS_SHARE else FAIL
    reason = (f"{complete} of {len(cards)} product cards show price and stock or sizes in the raw HTML "
              f"({with_price} show a price, {with_stock} show stock or sizes).")
    if hidden:
        reason += (f" On {hidden} cards the sizes sit behind a button such as 'Select Size' or 'Add', "
                   "so a plain agent cannot see them.")
    reason = f"{reason} {snap.listing_note}".strip()
    return _result(cid, key, name, status, reason, [_ev(r, n) for n in notes], pages_passed=complete, pages_checked=len(cards))


# ---------- 8. Phone-OTP checkout signal ----------


def check_otp_signal(snap: Snapshot) -> CheckResult:
    cid, key, name = 8, "otp_signal", "Phone-OTP checkout signal"
    pages = [r for r in [snap.home, *snap.products] if r is not None and r.real_html]
    if not pages:
        return _result(cid, key, name, UNKNOWN, "no page was readable, so no scripts were checked", [])
    found: dict[str, Evidence] = {}
    for r in pages:
        for vendor, snippet in find_otp_markers(r.text):
            found.setdefault(vendor, _ev(r, f"{vendor} marker: {snippet}"))
    if found:
        return _result(cid, key, name, SIGNAL, f"{', '.join(found)} found. {config.OTP_LABEL}", list(found.values()),
                       info={"vendors": list(found)})
    return _result(cid, key, name, NO_SIGNAL, f"no known phone-code checkout widget in the raw HTML of {len(pages)} pages. "
                   "Some checkouts load only on the cart page, which we never request.", [_ev(pages[0], "no marker")])


# ---------- 9. Agent protocol (UCP) signal ----------


def _names(caps) -> list[str]:
    """Capability names from a UCP profile. Newer profiles use a dict, older ones a list of {name}."""
    if isinstance(caps, dict):
        return [str(k) for k in caps]
    if isinstance(caps, list):
        return [str(c.get("name")) for c in caps if isinstance(c, dict) and c.get("name")]
    return []


def check_protocol(snap: Snapshot) -> CheckResult:
    cid, key, name = 9, "agent_protocol", "Agent protocol (UCP) signal"
    r = snap.ucp
    if r is None:
        return _result(cid, key, name, UNKNOWN, f"{config.UCP_PATH} was not requested (home page not read)", [])
    if r.skipped or r.error or r.rate_limited or r.blocked:
        why = RATE_LIMITED if r.rate_limited else (r.block_reason if r.blocked else r.short())
        return _result(cid, key, name, UNKNOWN, f"{config.UCP_PATH} not read: {why}", [_ev(r, why)])
    data = None
    if r.status == 200:
        try:
            data = json.loads(r.text)
        except (json.JSONDecodeError, ValueError):
            data = None
    profile = data.get("ucp") if isinstance(data, dict) else None
    if not isinstance(profile, dict):
        return _result(cid, key, name, NO_SIGNAL, f"no UCP profile at {config.UCP_PATH} ({r.short()}). "
                       "Agents that speak UCP cannot find a checkout API for this store.", [_ev(r, r.short())])
    services = profile.get("services") if isinstance(profile.get("services"), dict) else {}
    transports = sorted({str(s.get("transport")) for v in services.values() if isinstance(v, list)
                         for s in v if isinstance(s, dict) and s.get("transport")})
    caps = _names(profile.get("capabilities"))
    checkout = any(c.endswith(".checkout") for c in caps)
    reason = (f"publishes a UCP profile (version {profile.get('version', '?')}; "
              f"transports: {', '.join(transports) or 'none listed'}; "
              f"{'checkout offered' if checkout else 'no checkout capability'})")
    return _result(cid, key, name, SIGNAL, reason, [_ev(r, collapse(r.text, 200))],
                   info={"transports": transports, "capabilities": caps})


# ---------- run all ----------

CHECKS = [
    (1, "gets_in", "Gets in", check_gets_in),
    (2, "product_schema", "Product schema", check_schema),
    (3, "price_text", "Price is text", check_price),
    (4, "stock_stated", "Stock stated", check_stock),
    (5, "variants_readable", "Variants readable", check_variants),
    (6, "shipping_returns", "Shipping and returns stated", check_policies),
    (7, "listing_facts", "Facts on the search or listing page", check_listing),
    (8, "otp_signal", "Phone-OTP checkout signal", check_otp_signal),
    (9, "agent_protocol", "Agent protocol (UCP) signal", check_protocol),
]


def run_checks(snap: Snapshot) -> list[CheckResult]:
    out = []
    for cid, key, name, fn in CHECKS:
        try:
            out.append(fn(snap))
        except Exception as exc:  # a bug in one check must not lose the whole scan
            out.append(_result(cid, key, name, UNKNOWN, f"check crashed: {type(exc).__name__}: {exc}", []))
    return out

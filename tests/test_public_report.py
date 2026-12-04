"""The public report must never name a store.

The project's own rule: no store is named or ranked in public. The report builder
anonymises only the name column, so a later change that prints a reason, a URL or a
brand into the table would leak silently. This test fails if it ever does.
"""

from __future__ import annotations

import pytest

from agentscan.models import StoreRow
from agentscan.report import Agg, StoreSummary, report_md

BRAND = "Zzyzxbrand"
DOMAIN = "zzyzxbrand-shop.example.in"
URL = f"https://{DOMAIN}"
SECRETS = (BRAND, DOMAIN, "zzyzxbrand")


def _summary() -> StoreSummary:
    row = StoreRow(brand=BRAND, url=URL, category="apparel", round="Series A (Rs 10 Cr)",
                   round_date="2026-05-09", source_url="https://news.example.com/zzyzxbrand-raises")
    s = StoreSummary(row=row, label="Store A", domain=DOMAIN, platform="Shopify")
    for cid in range(1, 10):  # 8 and 9 are the signal checks; the table has a column for each
        s.aggs[cid] = Agg(
            check_id=cid, final="fail", statuses=["fail", "fail", "fail"],
            # Reasons and evidence really do carry the store's own URLs in a private report.
            latest_reason=f"0 of 8 product cards on {URL}/collections/all show stock",
            latest_evidence=f"{URL}/collections/all [200] MISSING",
        )
    s.seconds.append(12.0)
    return s


RUNS = [{"run_id": "20261204T050740Z", "list_name": "pilot", "started_at": "2026-12-04T05:07:40+00:00"}]


@pytest.mark.parametrize("secret", SECRETS)
def test_the_public_report_never_names_the_store(secret: str) -> None:
    text = report_md([_summary()], RUNS, public=True, beta=set())
    assert secret.lower() not in text.lower(), f"public report leaked {secret!r}"


def test_the_public_report_still_uses_the_anonymous_label() -> None:
    text = report_md([_summary()], RUNS, public=True, beta=set())
    assert "Store A" in text


def test_the_private_report_does_name_the_store() -> None:
    """The guard must be specific to public mode, not a blanket strip."""
    text = report_md([_summary()], RUNS, public=False, beta=set())
    assert BRAND in text, "the private report is where the names belong"

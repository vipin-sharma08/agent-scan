"""Plain data classes shared across the package."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any

# Results for checks 1 to 7
PASS, FAIL, UNKNOWN, BLOCKED = "pass", "fail", "unknown", "blocked"
# Results for check 8 (a signal, never a fail)
SIGNAL, NO_SIGNAL = "signal", "no_signal"

SCORED_CHECKS = (1, 2, 3, 4, 5, 6, 7)
SIGNAL_CHECKS = (8, 9)  # reported as signal / no_signal, never scored


@dataclass
class Resp:
    """One fetched page. Built by the fetcher, read by the checks."""

    url: str
    status: int | None = None
    final_url: str = ""
    headers: dict[str, str] = field(default_factory=dict)
    text: str = ""
    content_type: str = ""
    fetched_at: str = ""
    elapsed_s: float = 0.0
    rate_limit_wait_s: float = 0.0  # seconds spent waiting after an HTTP 429 before asking again
    error: str | None = None  # network error text
    skipped: str | None = None  # why we did not request it (robots, never-path)
    block_vendor: str | None = None  # set when the store refused our agent
    block_reason: str | None = None
    cache_file: str | None = None
    memo: dict[str, Any] = field(default_factory=dict, repr=False, compare=False)  # parsed-page cache

    @property
    def blocked(self) -> bool:
        return self.block_reason is not None

    @property
    def rate_limited(self) -> bool:
        """HTTP 429: the store's speed limit, still there after we waited and asked once more."""
        return self.status == 429

    @property
    def is_html(self) -> bool:
        ct = self.content_type.lower()
        return "html" in ct or (not ct and "<html" in self.text[:2000].lower())

    @property
    def real_html(self) -> bool:
        """200, HTML, not a challenge page, and more than a stub."""
        return (
            self.status == 200
            and not self.blocked
            and self.is_html
            and "<body" in self.text.lower()
            and len(self.text) >= 500
        )

    def short(self) -> str:
        if self.skipped:
            return f"not requested ({self.skipped})"
        if self.error:
            return f"network error: {self.error}"
        return f"HTTP {self.status}"


@dataclass
class Evidence:
    url: str
    status: int | None
    note: str  # the exact snippet or the reason

    def flat(self) -> str:
        st = "-" if self.status is None else str(self.status)
        return f"{self.url} [{st}] {self.note}"


@dataclass
class CheckResult:
    check_id: int
    key: str
    name: str
    status: str
    reason: str
    evidence: list[Evidence] = field(default_factory=list)
    pages_passed: int | None = None
    pages_checked: int | None = None
    info: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "CheckResult":
        d = dict(d)
        d["evidence"] = [Evidence(**e) for e in d.get("evidence", [])]
        return cls(**d)


@dataclass
class StoreRow:
    brand: str
    url: str
    category: str = ""
    round: str = ""
    round_date: str = ""
    source_url: str = ""


@dataclass
class StoreScan:
    brand: str
    domain: str
    run_id: str
    platform: str
    started_at: str
    seconds: float
    requests: int
    checks: list[CheckResult]
    product_urls: list[str] = field(default_factory=list)
    listing_url: str = ""
    policy_urls: list[str] = field(default_factory=list)
    ai_robots: dict[str, Any] = field(default_factory=dict)
    notes: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        return d

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "StoreScan":
        d = dict(d)
        d["checks"] = [CheckResult.from_dict(c) for c in d["checks"]]
        return cls(**d)

    def check(self, check_id: int) -> CheckResult:
        for c in self.checks:
            if c.check_id == check_id:
                return c
        raise KeyError(check_id)

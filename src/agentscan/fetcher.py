"""The polite fetcher.

One declared user agent. robots.txt is obeyed. /cart and /checkout are never requested.
At most one request per MIN_GAP_S seconds per host. 15 s timeout, 1 retry on network errors.
On HTTP 429 we wait as long as Retry-After says (up to RATE_LIMIT_MAX_WAIT_S), then ask once more.
Every response is cached in data/raw/<run_id>/<host>/ with its fetch time.
"""

from __future__ import annotations

import json
import re
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Protocol
from urllib.parse import urljoin, urlsplit

import httpx

from . import config
from .detect import classify_block
from .models import Resp
from .robots import Robots


class FetcherLike(Protocol):
    """What the scanner needs. Tests use a fake with the same two methods."""

    request_count: int

    def get(self, url: str) -> Resp: ...

    def robots_for(self, base_url: str) -> tuple[Robots, Resp | None]: ...


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def host_of(url: str) -> str:
    return urlsplit(url).netloc.lower()


def retry_after_s(value: str | None) -> float:
    """Seconds to wait from a Retry-After header. Missing, a date, or unreadable: the default."""
    try:
        wait = float((value or "").strip())
    except ValueError:
        return float(config.RATE_LIMIT_DEFAULT_WAIT_S)
    return wait if wait >= 0 else float(config.RATE_LIMIT_DEFAULT_WAIT_S)


def is_never_path(url: str) -> bool:
    path = urlsplit(url).path.lower()
    return any(path == p or path.startswith(p + "/") for p in config.NEVER_PATHS)


class Fetcher:
    def __init__(
        self,
        run_id: str,
        cache_dir: Path | None = None,
        gap_s: float = config.MIN_GAP_S,
        timeout_s: float = config.TIMEOUT_S,
        transport: httpx.BaseTransport | None = None,
    ):
        self.run_id = run_id
        self.cache_dir = cache_dir
        self.gap_s = gap_s
        self.request_count = 0
        self._last: dict[str, float] = {}
        self._not_before: dict[str, float] = {}  # set by a 429: no request to this host before then
        self.sleep = time.sleep  # tests replace this
        self._locks: dict[str, threading.Lock] = {}
        self._guard = threading.Lock()
        self._robots: dict[str, tuple[Robots, Resp | None]] = {}
        self._n_cached = 0
        self._client = httpx.Client(
            headers={
                "User-Agent": config.USER_AGENT,
                "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,application/json;q=0.8,*/*;q=0.5",
                "Accept-Language": "en-IN,en;q=0.9",
            },
            timeout=httpx.Timeout(timeout_s),
            follow_redirects=False,
            transport=transport,
        )

    def close(self) -> None:
        self._client.close()

    # ---- rate limit ----
    def _lock_for(self, host: str) -> threading.Lock:
        with self._guard:
            return self._locks.setdefault(host, threading.Lock())

    def _wait_turn(self, host: str, gap: float) -> float:
        """Hold the host lock until the gap (and any 429 wait) has passed. Caller must release it.

        Returns the seconds slept because of a 429.
        """
        lock = self._lock_for(host)
        lock.acquire()
        now = time.monotonic()
        last = self._last.get(host)
        gap_until = last + gap if last is not None else now
        rate_until = self._not_before.pop(host, now)
        wait = max(gap_until, rate_until) - now
        if wait > 0:
            self.sleep(wait)
        return max(0.0, rate_until - now)

    def _done(self, host: str) -> None:
        self._last[host] = time.monotonic()
        self._lock_for(host).release()

    # ---- robots ----
    def robots_for(self, base_url: str) -> tuple[Robots, Resp | None]:
        host = host_of(base_url)
        with self._guard:
            cached = self._robots.get(host)
        if cached:
            return cached
        scheme = urlsplit(base_url).scheme or "https"
        resp = self._fetch_one(f"{scheme}://{host}/robots.txt", check_robots=False)
        if resp.error or (resp.status is not None and resp.status >= 500):
            robots = Robots.disallow_all()  # cannot read the rules, so ask nothing of the store
        elif resp.status == 200 and not resp.blocked:
            robots = Robots.parse(resp.text)
        else:
            robots = Robots.allow_all()  # 4xx: no file (RFC 9309)
        result = (robots, resp)
        with self._guard:
            self._robots[host] = result
        return result

    # ---- main entry ----
    def get(self, url: str) -> Resp:
        """GET with redirects followed by hand, so every hop obeys the same rules."""
        current = url
        first: Resp | None = None
        for _ in range(config.MAX_REDIRECTS + 1):
            resp = self._fetch_one(current)
            if first is None:
                first = resp
            if resp.status in (301, 302, 303, 307, 308) and resp.headers.get("location"):
                current = urljoin(current, resp.headers["location"])
                continue
            resp.url = url
            resp.final_url = current
            return resp
        first = first or Resp(url=url)
        first.error = "too many redirects"
        return first

    def _fetch_one(self, url: str, check_robots: bool = True) -> Resp:
        resp = Resp(url=url, final_url=url, fetched_at=now_iso())
        if is_never_path(url):
            resp.skipped = "never request cart, checkout or account paths"
            return resp
        host = host_of(url)
        gap = self.gap_s
        if check_robots:
            robots, _ = self.robots_for(f"{urlsplit(url).scheme}://{host}")
            if not robots.allowed(config.ROBOTS_TOKEN, url):
                resp.skipped = "robots.txt disallows agentscan"
                return resp
            delay = robots.crawl_delay(config.ROBOTS_TOKEN)
            if delay:
                gap = max(gap, delay)

        net_retries = config.RETRIES
        rate_retries = config.RATE_LIMIT_RETRIES
        while True:
            resp.rate_limit_wait_s += self._wait_turn(host, gap)
            started = time.monotonic()
            retry_429 = False
            try:
                r = self._client.get(url)
                self.request_count += 1
                resp.status = r.status_code
                resp.headers = {k.lower(): v for k, v in r.headers.items()}
                resp.content_type = resp.headers.get("content-type", "")
                body = r.content[: config.MAX_BODY_BYTES]
                resp.text = body.decode(r.encoding or "utf-8", errors="replace")
                resp.error = None
                if r.status_code == 429:
                    # The store's speed limit. Wait as asked before the next request to this host.
                    # A wait over the cap means we do not retry and do not hold up the scan.
                    wait = retry_after_s(resp.headers.get("retry-after"))
                    if wait <= config.RATE_LIMIT_MAX_WAIT_S:
                        self._not_before[host] = time.monotonic() + wait
                        retry_429 = rate_retries > 0
            except (httpx.TransportError, httpx.TimeoutException) as exc:
                self.request_count += 1
                resp.error = f"{type(exc).__name__}: {exc}"[:200]
            finally:
                resp.elapsed_s = round(time.monotonic() - started, 2)
                self._done(host)
            if resp.error is not None and net_retries > 0:
                net_retries -= 1
                continue
            if retry_429:
                rate_retries -= 1
                continue
            break
        resp.rate_limit_wait_s = round(resp.rate_limit_wait_s, 2)
        if resp.error is None:
            vendor, reason = classify_block(resp.status, resp.headers, resp.text)
            resp.block_vendor, resp.block_reason = vendor, reason
        self._save(resp)
        return resp

    # ---- cache ----
    def _save(self, resp: Resp) -> None:
        if self.cache_dir is None:
            return
        host = host_of(resp.url)
        folder = self.cache_dir / self.run_id / re.sub(r"[^a-z0-9.-]", "_", host)
        folder.mkdir(parents=True, exist_ok=True)
        with self._guard:
            self._n_cached += 1
            n = self._n_cached
        slug = re.sub(r"[^a-zA-Z0-9]+", "_", urlsplit(resp.url).path.strip("/"))[:60] or "root"
        file = folder / f"{n:04d}_{slug}.html"
        file.write_text(resp.text, encoding="utf-8")
        resp.cache_file = str(file)
        meta = {
            "url": resp.url,
            "status": resp.status,
            "fetched_at": resp.fetched_at,
            "error": resp.error,
            "block": resp.block_reason,
            "rate_limit_wait_s": resp.rate_limit_wait_s,
            "file": file.name,
        }
        with (folder / "_index.jsonl").open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(meta) + "\n")

"""A small robots.txt reader.

Python's urllib.robotparser ignores wildcards, and Shopify's default file uses them.
This follows RFC 9309: the longest matching rule wins, Allow wins a tie, * and $ work.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from urllib.parse import urlsplit


@dataclass
class _Group:
    agents: list[str] = field(default_factory=list)
    rules: list[tuple[bool, str]] = field(default_factory=list)  # (allow, pattern)
    crawl_delay: float | None = None


class Robots:
    def __init__(self, groups: list[_Group], sitemaps: list[str], mode: str = "rules"):
        self.groups = groups
        self.sitemaps = sitemaps
        # mode: "rules" (parsed file), "allow_all" (no file), "disallow_all" (server error)
        self.mode = mode

    # ---- build ----
    @classmethod
    def parse(cls, text: str) -> "Robots":
        groups: list[_Group] = []
        sitemaps: list[str] = []
        current: _Group | None = None
        last_was_agent = False
        for raw in text.splitlines():
            line = raw.split("#", 1)[0].strip()
            if ":" not in line:
                continue
            field_name, _, value = line.partition(":")
            field_name = field_name.strip().lower()
            value = value.strip()
            if field_name == "user-agent":
                if current is None or not last_was_agent:
                    current = _Group()
                    groups.append(current)
                current.agents.append(value.lower())
                last_was_agent = True
                continue
            last_was_agent = False
            if field_name == "sitemap":
                sitemaps.append(value)
            elif current is None:
                continue
            elif field_name in ("allow", "disallow"):
                if value == "" and field_name == "disallow":
                    continue  # empty Disallow means allow everything
                current.rules.append((field_name == "allow", value))
            elif field_name == "crawl-delay":
                try:
                    current.crawl_delay = float(value)
                except ValueError:
                    pass
        return cls(groups, sitemaps)

    @classmethod
    def allow_all(cls) -> "Robots":
        return cls([], [], mode="allow_all")

    @classmethod
    def disallow_all(cls) -> "Robots":
        return cls([], [], mode="disallow_all")

    # ---- query ----
    def _rules_for(self, agent: str) -> list[_Group]:
        token = agent.lower()
        exact = [g for g in self.groups if token in g.agents]
        if exact:
            return exact
        return [g for g in self.groups if "*" in g.agents]

    def allowed(self, agent: str, url_or_path: str) -> bool:
        if self.mode == "allow_all":
            return True
        if self.mode == "disallow_all":
            return False
        path = url_or_path
        if "://" in url_or_path:
            parts = urlsplit(url_or_path)
            path = parts.path or "/"
            if parts.query:
                path += "?" + parts.query
        if not path.startswith("/"):
            path = "/" + path
        best_len = -1
        best_allow = True
        for group in self._rules_for(agent):
            for allow, pattern in group.rules:
                if _matches(pattern, path):
                    length = len(pattern)
                    if length > best_len or (length == best_len and allow):
                        best_len = length
                        best_allow = allow
        return best_allow

    def crawl_delay(self, agent: str) -> float | None:
        for group in self._rules_for(agent):
            if group.crawl_delay is not None:
                return group.crawl_delay
        return None

    def disallowed_rules(self, agent: str) -> list[str]:
        out = []
        for group in self._rules_for(agent):
            out.extend(p for allow, p in group.rules if not allow)
        return out


def _matches(pattern: str, path: str) -> bool:
    if pattern == "":
        return False
    anchored = pattern.endswith("$")
    if anchored:
        pattern = pattern[:-1]
    regex = "".join(".*" if ch == "*" else re.escape(ch) for ch in pattern)
    regex = "^" + regex + ("$" if anchored else "")
    return re.match(regex, path) is not None

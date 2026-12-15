"""Polite HTTP fetching: one user agent, robots.txt respected, a pause between requests to the same host."""

from __future__ import annotations

import gzip
import time
import urllib.error
import urllib.request
import urllib.robotparser
from urllib.parse import urlsplit

USER_AGENT = "ResearchTrackerBot/1.0 (+metadata-only index of public research; respects robots.txt)"
TIMEOUT = 30
MAX_BYTES = 15_000_000
DEFAULT_DELAY = 2.0
MAX_DELAY = 15.0


class FetchError(Exception):
    pass


class BlockedByRobots(FetchError):
    pass


class Fetcher:
    """Fetches text over HTTP. Subclass or replace `_get` in tests."""

    def __init__(self, user_agent: str = USER_AGENT, default_delay: float = DEFAULT_DELAY, sleep=time.sleep):
        self.user_agent = user_agent
        self.default_delay = default_delay
        self._sleep = sleep
        self._robots: dict[str, urllib.robotparser.RobotFileParser | None] = {}
        self._robots_refused: dict[str, int] = {}
        self._last_hit: dict[str, float] = {}
        self.requests = 0

    # ---- public -------------------------------------------------------------------------------------------------
    def allowed(self, url: str) -> bool:
        rp = self._robots_for(url)
        return True if rp is None else rp.can_fetch(self.user_agent, url)

    def get(self, url: str) -> str:
        if not self.allowed(url):
            refused = self._robots_refused.get(self._host(url))
            if refused:
                raise BlockedByRobots(f"the site refused its robots.txt (HTTP {refused}), which rules out the whole site")
            raise BlockedByRobots(f"robots.txt disallows {url}")
        self._wait_turn(url)
        try:
            status, body = self._get(url)
        except FetchError as e:
            if "timed out" not in str(e).lower():
                raise
            # Large sitemaps and slow sites: one more try with double the time.
            self._sleep(self._delay_for(url))
            status, body = self._get(url, timeout=TIMEOUT * 2)
        if status >= 400:
            raise FetchError(f"HTTP {status} for {url}")
        return body

    # ---- internals ----------------------------------------------------------------------------------------------
    def _host(self, url: str) -> str:
        parts = urlsplit(url)
        return f"{parts.scheme}://{parts.netloc}"

    def _robots_for(self, url: str):
        host = self._host(url)
        if host not in self._robots:
            rp = urllib.robotparser.RobotFileParser()
            try:
                self._wait_turn(url)
                status, body = self._get(host + "/robots.txt")
            except FetchError:
                status, body = 0, ""
            if status in (401, 403):
                rp.disallow_all = True
                self._robots_refused[host] = status
            elif 200 <= status < 300 and not body.lstrip().lower().startswith(("<!doctype", "<html")):
                rp.parse(body.splitlines())
            else:
                # No robots.txt (404), an HTML error page, or the host couldn't be reached: nothing is ruled out.
                rp.allow_all = True
            self._robots[host] = rp
        return self._robots[host]

    def _delay_for(self, url: str) -> float:
        rp = self._robots.get(self._host(url))
        cd = None
        if rp is not None:
            try:
                cd = rp.crawl_delay(self.user_agent)
            except Exception:  # robotparser raises on odd files
                cd = None
        return min(MAX_DELAY, max(self.default_delay, float(cd or 0)))

    def _wait_turn(self, url: str) -> None:
        host = self._host(url)
        last = self._last_hit.get(host)
        if last is not None:
            wait = self._delay_for(url) - (time.monotonic() - last)
            if wait > 0:
                self._sleep(wait)
        self._last_hit[host] = time.monotonic()

    def _get(self, url: str, timeout: float = TIMEOUT) -> tuple[int, str]:
        self.requests += 1
        req = urllib.request.Request(
            url,
            headers={
                "User-Agent": self.user_agent,
                "Accept": "text/html,application/xhtml+xml,application/xml,application/rss+xml,*/*;q=0.8",
                "Accept-Encoding": "gzip",
                "Accept-Language": "en",
            },
        )
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                raw = resp.read(MAX_BYTES + 1)
                status = resp.status
                enc = resp.headers.get("Content-Encoding", "")
                charset = resp.headers.get_content_charset() or "utf-8"
        except urllib.error.HTTPError as e:
            return e.code, ""
        except (urllib.error.URLError, TimeoutError, OSError) as e:
            raise FetchError(f"{type(e).__name__}: {e} for {url}") from e
        if len(raw) > MAX_BYTES:
            raise FetchError(f"response too large for {url}")
        if enc == "gzip" or raw[:2] == b"\x1f\x8b":
            raw = gzip.decompress(raw)
        return status, raw.decode(charset, errors="replace")

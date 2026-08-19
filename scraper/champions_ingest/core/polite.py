"""robots.txt compliance and adaptive rate limiting.

Any HTTP source must fetch through this. It is not a formality: it is the
difference between a well-behaved ingestion job and one that gets the project
IP-banned or worse.

Politeness here is *adaptive*, not a flat sleep. A fixed delay sized for the
worst case makes every run slow even when the server is telling you there is
plenty of budget left. So:

  * when a server advertises its limit via `RateLimit` response headers, the
    remaining budget is tracked and requests only slow down as it runs out;
  * otherwise a per-host floor applies, raised to whatever robots.txt asks for
    in `Crawl-delay`;
  * requests to one host can overlap up to `max_workers`, with spacing still
    enforced across threads, so bulk fetches finish in seconds rather than
    minutes without ever bursting past the agreed rate.

This enforces the mechanical parts. It cannot evaluate a site's terms of service
or the copyright status of what you collect — that judgement stays with whoever
enables the source.
"""

from __future__ import annotations

import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import urllib.robotparser
from collections.abc import Iterable, Iterator
from concurrent.futures import ThreadPoolExecutor, as_completed

USER_AGENT = (
    "champions-team-finder/0.1 (+https://github.com/your-org/champions-team-finder; "
    "team aggregation for Pokemon Champions)"
)

#: `RateLimit: "50-in-5min"; r=49; t=300`  ->  remaining=49, reset_in=300s
_REMAINING = re.compile(r"\br=(\d+)")
_RESET = re.compile(r"\bt=(\d+)")

#: Start backing off once this few requests remain in the advertised window.
#: Must exceed the worker count: the budget is only learned from responses, so
#: with N requests in flight the true remaining figure can be N lower than the
#: last one seen. The floor is raised to `max_workers + 2` at construction.
BUDGET_FLOOR = 4

#: Retry policy for a long run. A single 429 or blip must not silently drop a
#: tournament out of the corpus.
MAX_ATTEMPTS = 4
RETRY_STATUSES = {429, 500, 502, 503, 504}


class RobotsDisallowed(RuntimeError):
    pass


def _parse_retry_after(value: str | None) -> float | None:
    """Retry-After is either delta-seconds or an HTTP date."""
    if not value:
        return None
    try:
        return max(0.0, float(value.strip()))
    except ValueError:
        pass
    try:
        from email.utils import parsedate_to_datetime

        target = parsedate_to_datetime(value)
        if target is None:
            return None
        from datetime import datetime, timezone

        now = datetime.now(timezone.utc)
        if target.tzinfo is None:
            target = target.replace(tzinfo=timezone.utc)
        return max(0.0, (target - now).total_seconds())
    except Exception:
        return None


class PoliteClient:
    def __init__(
        self,
        delay_seconds: float = 1.0,
        timeout: int = 30,
        max_workers: int = 1,
    ):
        self.delay_seconds = delay_seconds
        self.timeout = timeout
        self.max_workers = max(1, max_workers)
        self.budget_floor = max(BUDGET_FLOOR, self.max_workers + 2)

        self._robots: dict[str, urllib.robotparser.RobotFileParser] = {}
        # host -> monotonic time at which the next request may start
        self._next_at: dict[str, float] = {}
        # host -> (remaining, monotonic time the window resets)
        self._budget: dict[str, tuple[int, float]] = {}
        self._lock = threading.Lock()

    # ---------------------------------------------------------------- robots

    def _robots_for(self, url: str) -> urllib.robotparser.RobotFileParser:
        parts = urllib.parse.urlsplit(url)
        origin = f"{parts.scheme}://{parts.netloc}"
        with self._lock:
            cached = self._robots.get(origin)
        if cached is not None:
            return cached

        rp = urllib.robotparser.RobotFileParser()
        rp.set_url(f"{origin}/robots.txt")
        try:
            # A 404 is handled inside read() as "allow all", which is correct:
            # a site with no robots.txt has expressed no restriction. Only a
            # genuine failure to reach it fails closed below.
            rp.read()
        except Exception:
            rp.disallow_all = True

        with self._lock:
            self._robots[origin] = rp
        return rp

    def _host_delay(self, url: str) -> float:
        delay = self.delay_seconds
        try:
            crawl_delay = self._robots_for(url).crawl_delay(USER_AGENT)
            if crawl_delay:
                delay = max(delay, float(crawl_delay))
        except Exception:
            pass
        return delay

    # ---------------------------------------------------------- rate limiting

    def _reserve(self, url: str) -> float:
        """Claim the next slot for this host; return seconds to wait for it.

        Reserving under a lock (rather than sleeping under one) is what lets
        several workers overlap while the spacing between requests still holds.
        """
        host = urllib.parse.urlsplit(url).netloc
        delay = self._host_delay(url)

        with self._lock:
            now = time.monotonic()
            start = max(self._next_at.get(host, now), now)

            budget = self._budget.get(host)
            if budget is not None:
                remaining, reset_at = budget
                # Out of advertised budget: wait for the window to roll over
                # rather than spending the last requests on 429s.
                if remaining <= self.budget_floor and reset_at > now:
                    start = max(start, reset_at)

            self._next_at[host] = start + delay

        return max(0.0, start - time.monotonic())

    def _record_budget(self, url: str, headers) -> None:
        raw = headers.get("RateLimit") or headers.get("ratelimit")
        if not raw:
            return
        rem = _REMAINING.search(raw)
        reset = _RESET.search(raw)
        if not rem:
            return
        reset_in = float(reset.group(1)) if reset else 60.0
        host = urllib.parse.urlsplit(url).netloc
        with self._lock:
            self._budget[host] = (int(rem.group(1)), time.monotonic() + reset_in)

    # ---------------------------------------------------------------- fetching

    def get(self, url: str) -> bytes:
        if not self._robots_for(url).can_fetch(USER_AGENT, url):
            raise RobotsDisallowed(f"robots.txt disallows fetching {url}")

        last: Exception | None = None
        for attempt in range(MAX_ATTEMPTS):
            wait = self._reserve(url)
            if wait > 0:
                time.sleep(wait)

            req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
            try:
                with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                    body = resp.read()
                    self._record_budget(url, resp.headers)
                    return body
            except urllib.error.HTTPError as exc:
                self._record_budget(url, exc.headers)
                if exc.code not in RETRY_STATUSES:
                    raise
                last = exc
                # Honour Retry-After when the server sends one; otherwise back
                # off exponentially. Being told to wait is not a failure.
                retry_after = exc.headers.get("Retry-After") if exc.headers else None
                delay = _parse_retry_after(retry_after)
                if delay is None:
                    delay = min(30.0, 2.0 ** attempt)
                time.sleep(delay)
            except (urllib.error.URLError, TimeoutError, OSError) as exc:
                last = exc
                time.sleep(min(15.0, 2.0 ** attempt))

        raise last if last is not None else RuntimeError(f"failed to fetch {url}")

    def get_text(self, url: str, encoding: str = "utf-8") -> str:
        return self.get(url).decode(encoding, errors="replace")

    def get_many(
        self, urls: Iterable[str], workers: int | None = None
    ) -> Iterator[tuple[str, bytes | None, Exception | None]]:
        """Fetch many URLs concurrently, still rate limited per host.

        Yields `(url, body, error)` as each completes, in completion order. A
        failed fetch yields its exception rather than aborting the batch — one
        dead link must not cost the whole run.
        """
        urls = list(urls)
        if not urls:
            return

        n = min(workers or self.max_workers, len(urls))
        if n <= 1:
            for url in urls:
                try:
                    yield url, self.get(url), None
                except Exception as exc:
                    yield url, None, exc
            return

        with ThreadPoolExecutor(max_workers=n) as pool:
            futures = {pool.submit(self.get, url): url for url in urls}
            for future in as_completed(futures):
                url = futures[future]
                try:
                    yield url, future.result(), None
                except Exception as exc:
                    yield url, None, exc

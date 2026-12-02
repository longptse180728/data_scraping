import time
from dataclasses import dataclass
from urllib.parse import urlparse
from urllib.robotparser import RobotFileParser

import httpx


@dataclass(frozen=True)
class FetchResult:
    status: str  # 'ok' | 'challenge' | 'forbidden' | 'robots' | 'failed'
    url: str
    html: str | None = None
    http_status: int | None = None


def is_challenge(html: str) -> bool:
    """Trang kiểm tra bot: rất ngắn, đặt cookie bằng JS rồi tải lại. Không vượt."""
    head = html[:3000].lower()
    return len(html) < 3000 and "document.cookie" in head and "location.reload" in head


class Fetcher:
    def __init__(self, client: httpx.Client, *, user_agent: str, per_domain_delay: float = 1.0,
                 retries: int = 2, backoff=(2, 6), sleep=time.sleep, clock=time.monotonic):
        self.client = client
        self.ua = user_agent
        self.delay = per_domain_delay
        self.retries = retries
        self.backoff = backoff
        self.sleep = sleep
        self.clock = clock
        self._last: dict[str, float] = {}
        self._robots: dict[str, RobotFileParser | None] = {}

    def _wait(self, domain: str) -> None:
        last = self._last.get(domain)
        if last is not None:
            gap = self.clock() - last
            if gap < self.delay:
                self.sleep(self.delay - gap)
        self._last[domain] = self.clock()

    def _allowed(self, url: str) -> bool:
        p = urlparse(url)
        base = f"{p.scheme}://{p.netloc}"
        if base not in self._robots:
            rp: RobotFileParser | None = RobotFileParser()
            try:
                r = self.client.get(base + "/robots.txt")
                if r.status_code >= 400:
                    rp = None
                else:
                    rp.parse(r.text.splitlines())
            except httpx.HTTPError:
                rp = None
            self._robots[base] = rp
        rp = self._robots[base]
        return True if rp is None else rp.can_fetch(self.ua, url)

    def fetch(self, url: str) -> FetchResult:
        if not self._allowed(url):
            return FetchResult("robots", url)
        domain = urlparse(url).netloc
        last_status = None
        for attempt in range(self.retries + 1):
            self._wait(domain)
            try:
                r = self.client.get(url)
            except httpx.HTTPError:
                r = None
            if r is not None:
                last_status = r.status_code
                final = str(r.url)
                if r.status_code in (401, 402, 403, 451):
                    return FetchResult("forbidden", final, None, r.status_code)
                if r.status_code < 400:
                    html = r.text
                    if is_challenge(html):
                        return FetchResult("challenge", final, None, r.status_code)
                    return FetchResult("ok", final, html, r.status_code)
                if r.status_code < 500 and r.status_code != 429:
                    return FetchResult("failed", final, None, r.status_code)
            if attempt < self.retries:
                self.sleep(self.backoff[min(attempt, len(self.backoff) - 1)])
        return FetchResult("failed", url, None, last_status)

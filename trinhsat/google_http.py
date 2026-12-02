import time

import httpx


class GoogleBlocked(Exception):
    """Google đang chặn (429/503/trang 'unusual traffic')."""


def looks_blocked(r: httpx.Response) -> bool:
    if r.status_code in (429, 503):
        return True
    if "/sorry/" in str(r.url):
        return True
    return b"unusual traffic" in r.content[:5000]


def google_get(client: httpx.Client, url: str, waits=(30, 120, 480), sleep=time.sleep) -> httpx.Response:
    for attempt in range(len(waits) + 1):
        r = client.get(url)
        if not looks_blocked(r):
            r.raise_for_status()
            return r
        if attempt < len(waits):
            sleep(waits[attempt])
    raise GoogleBlocked(url)

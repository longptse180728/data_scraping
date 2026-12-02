import re
import time
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from datetime import datetime
from email.utils import parsedate_to_datetime

import httpx

from trinhsat.google_http import google_get
from trinhsat.textnorm import nfc, norm_term

HT = "{https://trends.google.com/trending/rss}"
_TRAFFIC = re.compile(r"(\d+(?:[.,]\d+)*)([KM]?)")


@dataclass(frozen=True)
class TrendNews:
    url: str
    title: str | None
    source: str | None


@dataclass(frozen=True)
class TrendItem:
    term: str
    traffic: int | None
    published: datetime | None
    news: tuple[TrendNews, ...]


def parse_traffic(raw: str | None) -> int | None:
    if not raw:
        return None
    s = raw.strip().upper().replace("+", "").replace(" ", "")
    m = _TRAFFIC.fullmatch(s)
    if not m:
        return None
    num, suffix = m.groups()
    if suffix:
        return int(float(num.replace(",", ".")) * {"K": 1_000, "M": 1_000_000}[suffix])
    return int(num.replace(",", "").replace(".", ""))


def _text(el, tag: str) -> str | None:
    v = el.findtext(tag)
    if v is None:
        return None
    v = nfc(v).strip()
    return v or None


def parse_trends(xml: bytes) -> list[TrendItem]:
    root = ET.fromstring(xml)
    out: list[TrendItem] = []
    for item in root.iter("item"):
        term = norm_term(item.findtext("title") or "")
        if not term:
            continue
        pub = item.findtext("pubDate")
        try:
            published = parsedate_to_datetime(pub) if pub else None
        except (TypeError, ValueError):
            published = None
        news = []
        for n in item.iter(f"{HT}news_item"):
            url = _text(n, f"{HT}news_item_url")
            if url:
                news.append(TrendNews(url, _text(n, f"{HT}news_item_title"), _text(n, f"{HT}news_item_source")))
        out.append(TrendItem(term, parse_traffic(item.findtext(f"{HT}approx_traffic")), published, tuple(news)))
    return out


def fetch_trends(client: httpx.Client, url: str, sleep=time.sleep) -> list[TrendItem]:
    return parse_trends(google_get(client, url, sleep=sleep).content)

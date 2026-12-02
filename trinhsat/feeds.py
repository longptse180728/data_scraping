import time
from dataclasses import dataclass
from urllib.parse import urlencode

import feedparser
import httpx

from trinhsat.config import RssCfg
from trinhsat.google_http import google_get
from trinhsat.textnorm import nfc


@dataclass(frozen=True)
class NewsItem:
    guid: str
    title: str
    google_url: str
    published_raw: str | None
    source_name: str | None
    source_url: str | None
    description: str | None


def build_news_url(term: str, rss: RssCfg) -> str:
    q = urlencode({"q": term, "hl": rss.hl, "gl": rss.gl, "ceid": rss.ceid}, safe=":")
    return f"https://news.google.com/rss/search?{q}"


def parse_news(content: bytes) -> list[NewsItem]:
    out: list[NewsItem] = []
    for e in feedparser.parse(content).entries:
        link = e.get("link")
        guid = e.get("id") or link
        if not link or not guid:
            continue
        src = e.get("source") or {}
        out.append(
            NewsItem(
                guid=guid,
                title=nfc(e.get("title", "")).strip(),
                google_url=link,
                published_raw=e.get("published"),
                source_name=src.get("title"),
                source_url=src.get("href"),
                description=e.get("summary"),
            )
        )
    return out


def fetch_news(client: httpx.Client, term: str, rss: RssCfg, sleep=time.sleep) -> list[NewsItem]:
    return parse_news(google_get(client, build_news_url(term, rss), sleep=sleep).content)

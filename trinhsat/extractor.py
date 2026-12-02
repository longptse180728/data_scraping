import json
import re
from dataclasses import dataclass

import lxml.html
import trafilatura


@dataclass(frozen=True)
class Extracted:
    text: str
    title: str | None
    author: str | None
    date_raw: str | None
    published_meta: str | None
    image: str | None
    canonical: str | None
    sitename: str | None


_JSONLD_DATE = re.compile(r'"datePublished"\s*:\s*"([^"]+)"')

# Thứ tự ưu tiên giờ đăng bài; các báo Việt thường chỉ có JSON-LD hoặc meta "pubdate".
_PUBLISHED_XPATHS = (
    '//meta[@property="article:published_time"]/@content',
    '//meta[@name="article:published_time"]/@content',
    '//meta[@itemprop="datePublished"]/@content',
    '//meta[@name="pubdate"]/@content',
    '//meta[@name="publishdate"]/@content',
)


def _first(doc, xpath: str) -> str | None:
    vals = [v.strip() for v in doc.xpath(xpath) if v and v.strip()]
    return vals[0] if vals else None


def _published(doc) -> str | None:
    for xp in _PUBLISHED_XPATHS:
        v = _first(doc, xp)
        if v:
            return v
    for script in doc.xpath('//script[@type="application/ld+json"]/text()'):
        m = _JSONLD_DATE.search(script)
        if m:
            return m.group(1).strip()
    return _first(doc, "//article//time/@datetime | //time/@datetime")


def extract(html: str, url: str) -> Extracted | None:
    raw = trafilatura.extract(html, url=url, output_format="json", with_metadata=True,
                              include_comments=False, include_tables=False)
    if not raw:
        return None
    j = json.loads(raw)
    text = (j.get("text") or "").strip()
    if not text:
        return None
    try:
        doc = lxml.html.fromstring(html)
        canonical = _first(doc, '//link[@rel="canonical"]/@href')
        published_meta = _published(doc)
    except (ValueError, lxml.etree.ParserError):
        canonical = published_meta = None
    return Extracted(text=text, title=j.get("title"), author=j.get("author"), date_raw=j.get("date"),
                     published_meta=published_meta, image=j.get("image"), canonical=canonical,
                     sitename=j.get("sitename"))

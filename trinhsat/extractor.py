import json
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


def _first(doc, xpath: str) -> str | None:
    vals = [v.strip() for v in doc.xpath(xpath) if v and v.strip()]
    return vals[0] if vals else None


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
        published_meta = _first(doc, '//meta[@property="article:published_time"]/@content') or _first(
            doc, '//meta[@itemprop="datePublished"]/@content')
    except (ValueError, lxml.etree.ParserError):
        canonical = published_meta = None
    return Extracted(text=text, title=j.get("title"), author=j.get("author"), date_raw=j.get("date"),
                     published_meta=published_meta, image=j.get("image"), canonical=canonical,
                     sitename=j.get("sitename"))

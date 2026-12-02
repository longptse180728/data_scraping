from dataclasses import dataclass, field
from datetime import datetime

from trinhsat.cleaning.dates import pick_published
from trinhsat.cleaning.dedup import canonical_url, content_hash, domain_of
from trinhsat.cleaning.quantities import Quantity, extract_quantities
from trinhsat.cleaning.text import clean_text, strip_html, strip_source_suffix
from trinhsat.resolver import is_google_news_url


@dataclass
class CleanArticle:
    url: str
    url_is_google: bool
    title: str
    body: str
    description: str
    source_domain: str | None
    source_name: str | None
    author: str | None
    image_url: str | None
    published_at: datetime
    content_hash: str
    has_fulltext: bool
    quantities: list[Quantity] = field(default_factory=list)


@dataclass(frozen=True)
class Rejected:
    reason: str
    detail: str


def choose_url(raw: dict) -> str | None:
    meta = raw.get("raw_meta") or {}
    final = meta.get("final_url") or raw.get("resolved_url")
    canonical = meta.get("canonical")
    if canonical and final and domain_of(canonical) == domain_of(final):
        path = canonical_url(canonical).split(domain_of(canonical), 1)[1]
        if path not in ("", "/"):
            return canonical
    return final or raw.get("google_url")


def clean_raw(raw: dict, now: datetime, min_fulltext_chars: int = 300) -> CleanArticle | Rejected:
    meta = raw.get("raw_meta") or {}
    src = choose_url(raw)
    if not src:
        return Rejected("missing_required", "url")
    url = canonical_url(src)
    url_is_google = is_google_news_url(url)

    source_name = raw.get("rss_source_name") or meta.get("sitename")
    title = strip_source_suffix(clean_text(meta.get("title") or raw.get("rss_title")), source_name)
    if not title:
        return Rejected("missing_required", "title")

    # Với bài từ Trends, rss_published là thời điểm từ khóa lên hot, không phải giờ đăng bài:
    # chỉ dùng khi không còn nguồn nào khác.
    if raw.get("origin") == "trends":
        candidates = [meta.get("published_meta"), meta.get("date_raw"), raw.get("rss_published")]
    else:
        candidates = [meta.get("published_meta"), raw.get("rss_published"), meta.get("date_raw")]
    published = pick_published(candidates, now)
    if published is None:
        return Rejected("missing_date", str(candidates))

    description = clean_text(strip_html(raw.get("rss_description")))
    full = clean_text(raw.get("raw_text"))
    has_fulltext = len(full) >= min_fulltext_chars
    body = full if has_fulltext else (description or title)

    source_domain = domain_of(raw.get("rss_source_url")) if url_is_google else domain_of(url)
    return CleanArticle(
        url=url,
        url_is_google=url_is_google,
        title=title,
        body=body,
        description=description,
        source_domain=source_domain,
        source_name=source_name or source_domain,
        author=clean_text(meta.get("author")) or None,
        image_url=meta.get("image") or None,
        published_at=published,
        content_hash=content_hash(body),
        has_fulltext=has_fulltext,
        quantities=extract_quantities(body),
    )

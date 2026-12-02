from datetime import datetime, timezone
from decimal import Decimal

from trinhsat.cleaning.pipeline import CleanArticle, Rejected, choose_url, clean_raw

NOW = datetime(2026, 12, 2, 10, 0, tzinfo=timezone.utc)
BODY = "Giá vàng miếng hôm nay lên 92,5 triệu đồng mỗi lượng. " * 8


def raw(**over):
    base = {
        "id": 1, "origin": "news_rss", "google_url": "https://news.google.com/rss/articles/X?oc=5",
        "rss_title": "Giá vàng tăng - VnExpress", "rss_description": '<a href="x">Giá vàng tăng</a>',
        "rss_published": "Wed, 02 Dec 2026 00:26:34 GMT", "rss_source_name": "VnExpress",
        "rss_source_url": "https://vnexpress.net", "resolved_url": "https://vnexpress.net/gia-vang-1.html",
        "raw_text": BODY, "fetch_status": "ok",
        "raw_meta": {"title": "Giá vàng tăng mạnh", "author": "Minh Anh", "published_meta": "2026-12-02T08:30:00+07:00",
                     "date_raw": "2026-12-02", "image": "https://i.vn/1.jpg",
                     "canonical": "https://vnexpress.net/gia-vang-1.html?utm_source=x",
                     "final_url": "https://vnexpress.net/gia-vang-1.html", "sitename": "VnExpress"},
    }
    base.update(over)
    return base


def test_full_article():
    a = clean_raw(raw(), NOW)
    assert isinstance(a, CleanArticle)
    assert a.url == "https://vnexpress.net/gia-vang-1.html"
    assert a.url_is_google is False
    assert a.title == "Giá vàng tăng mạnh"
    assert a.has_fulltext is True
    assert a.published_at == datetime(2026, 12, 2, 1, 30, tzinfo=timezone.utc)
    assert a.source_domain == "vnexpress.net" and a.source_name == "VnExpress"
    assert a.author == "Minh Anh" and a.image_url == "https://i.vn/1.jpg"
    assert a.description == "Giá vàng tăng"
    assert a.quantities[0].value == Decimal("92500000")
    assert len(a.content_hash) == 64


def test_canonical_on_other_domain_is_ignored():
    r = raw()
    r["raw_meta"] = {**r["raw_meta"], "canonical": "https://other.vn/"}
    assert choose_url(r) == "https://vnexpress.net/gia-vang-1.html"


def test_no_fulltext_uses_description():
    a = clean_raw(raw(raw_text=None, fetch_status="no_fulltext", raw_meta={"reason": "challenge"}), NOW)
    assert a.has_fulltext is False
    assert a.body == "Giá vàng tăng"
    assert a.title == "Giá vàng tăng"  # bỏ hậu tố " - VnExpress"
    assert a.published_at == datetime(2026, 12, 2, 0, 26, 34, tzinfo=timezone.utc)


def test_unresolved_keeps_google_url_and_source_domain_from_rss():
    a = clean_raw(raw(resolved_url=None, raw_text=None, fetch_status="unresolved", raw_meta={}), NOW)
    assert a.url == "https://news.google.com/rss/articles/X"
    assert a.url_is_google is True
    assert a.source_domain == "vnexpress.net"


def test_trends_time_is_last_resort():
    # Bài từ Trends: rss_published là thời điểm từ khóa lên hot, không phải giờ đăng bài.
    r = raw(origin="trends", rss_published="2026-12-01T22:10:00-08:00",
            raw_meta={"title": "Cầu Kiev", "date_raw": "2026-12-01", "final_url": "https://vietnamnet.vn/a.html"})
    assert clean_raw(r, NOW).published_at == datetime(2026, 11, 30, 17, 0, tzinfo=timezone.utc)
    r2 = raw(origin="trends", rss_published="2026-12-01T22:10:00-08:00",
             raw_meta={"title": "Cầu Kiev", "final_url": "https://vietnamnet.vn/a.html"})
    assert clean_raw(r2, NOW).published_at == datetime(2026, 12, 2, 6, 10, tzinfo=timezone.utc)


def test_news_rss_date_beats_day_only_date():
    r = raw(raw_meta={"title": "x", "date_raw": "2026-12-01", "final_url": "https://vnexpress.net/a.html"})
    assert clean_raw(r, NOW).published_at == datetime(2026, 12, 2, 0, 26, 34, tzinfo=timezone.utc)


def test_rejections():
    assert clean_raw(raw(rss_title=None, raw_meta={}), NOW) == Rejected("missing_required", "title")
    assert clean_raw(raw(google_url=None, resolved_url=None, raw_meta={}), NOW) == Rejected("missing_required", "url")
    r = clean_raw(raw(rss_published=None, raw_meta={"title": "x"}), NOW)
    assert isinstance(r, Rejected) and r.reason == "missing_date"

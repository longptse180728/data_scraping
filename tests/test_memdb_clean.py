from dataclasses import replace
from datetime import datetime, timezone
from decimal import Decimal

from trinhsat.cleaning.pipeline import CleanArticle
from trinhsat.cleaning.quantities import Quantity
from trinhsat.feeds import NewsItem
from trinhsat.memdb import MemoryDb

T0 = datetime(2026, 12, 2, tzinfo=timezone.utc)
ART = CleanArticle(url="https://vnexpress.net/a", url_is_google=False, title="A", body="nội dung " * 50,
                   description="A", source_domain="vnexpress.net", source_name="VnExpress", author=None,
                   image_url=None, published_at=T0, content_hash="h1", has_fulltext=True,
                   quantities=[Quantity("money", Decimal("5"), None, "VND", "5 đồng")])


def setup():
    db = MemoryDb()
    k = db.upsert_trend("uefa", None, T0)
    for i in range(3):
        db.insert_raw_news(k, NewsItem(f"g{i}", "t", f"https://news.google.com/{i}", None, None, None, None))
        db.save_fetch(i + 1, status="ok")
    return db


def test_raws_to_clean_and_mark():
    db = setup()
    assert [r["id"] for r in db.raws_to_clean(10)] == [1, 2, 3]
    db.mark_cleaned(1)
    assert [r["id"] for r in db.raws_to_clean(10)] == [2, 3]
    db.save_fetch(1, status="ok")  # tải lại sau khi đã làm sạch
    assert [r["id"] for r in db.raws_to_clean(10)] == [1, 2, 3]


def test_save_article_outcomes():
    db = setup()
    assert db.save_article(1, ART) == "new"
    assert db.save_article(1, replace(ART, title="A2")) == "updated"
    assert db.save_article(2, ART) == "dup_url"
    assert db.save_article(3, replace(ART, url="https://kenh14.vn/b")) == "dup_hash"
    arts = {a["raw_id"]: a for a in db.articles.values()}
    assert arts[1]["title"] == "A2"
    assert arts[3]["duplicate_of"] == arts[1]["id"]
    assert len(db.quantities[arts[1]["id"]]) == 1


def test_quarantine():
    db = setup()
    db.quarantine(1, "clean", "missing_date", "x")
    assert db.quarantined == [{"raw_id": 1, "stage": "clean", "reason": "missing_date", "detail": "x"}]

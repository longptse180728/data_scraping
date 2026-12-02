from dataclasses import replace
from datetime import datetime, timezone
from decimal import Decimal

import pytest

from trinhsat.cleaning.pipeline import CleanArticle
from trinhsat.cleaning.quantities import Quantity
from trinhsat.db import Db
from trinhsat.feeds import NewsItem

pytestmark = pytest.mark.db
T0 = datetime(2026, 12, 2, tzinfo=timezone.utc)
ART = CleanArticle(url="https://vnexpress.net/a", url_is_google=False, title="A", body="nội dung " * 50,
                   description="A", source_domain="vnexpress.net", source_name="VnExpress", author=None,
                   image_url=None, published_at=T0, content_hash="h1", has_fulltext=True,
                   quantities=[Quantity("money", Decimal("15000000000"), None, "VND", "15 tỷ đồng")])


def setup(pg):
    db = Db(pg)
    k = db.upsert_trend("uefa", None, T0)
    for i in range(3):
        db.insert_raw_news(k, NewsItem(f"g{i}", "t", f"https://news.google.com/{i}", None, None, None, None))
    ids = [r["id"] for r in db.pending_raw(10)]
    for rid in ids:
        db.save_fetch(rid, status="ok")
    return db, ids


def test_clean_cycle(pg):
    db, ids = setup(pg)
    assert [r["id"] for r in db.raws_to_clean(10)] == ids
    assert db.save_article(ids[0], ART) == "new"
    assert db.save_article(ids[0], replace(ART, title="A2")) == "updated"
    assert db.save_article(ids[1], ART) == "dup_url"
    assert db.save_article(ids[2], replace(ART, url="https://kenh14.vn/b")) == "dup_hash"
    for rid in ids:
        db.mark_cleaned(rid)
    assert db.raws_to_clean(10) == []
    db.save_fetch(ids[0], status="ok")
    assert [r["id"] for r in db.raws_to_clean(10)] == [ids[0]]
    rows = pg.execute("SELECT raw_id, title, duplicate_of, id FROM articles ORDER BY created_at").fetchall()
    assert rows[0]["title"] == "A2" and rows[1]["duplicate_of"] == rows[0]["id"]
    q = pg.execute("SELECT value, currency FROM quantities").fetchall()
    assert len(q) == 2 and q[0]["value"] == Decimal("15000000000")


def test_quarantine(pg):
    db, ids = setup(pg)
    db.quarantine(ids[0], "clean", "missing_date", "x")
    assert pg.execute("SELECT reason FROM quarantine").fetchone()["reason"] == "missing_date"

from datetime import datetime, timezone

from trinhsat.config import Config
from trinhsat.extractor import Extracted
from trinhsat.feeds import NewsItem
from trinhsat.fetcher import FetchResult
from trinhsat.memdb import MemoryDb
from trinhsat.run import Pipeline
from trinhsat.trends import TrendItem

T0 = datetime(2026, 12, 2, 10, 0, tzinfo=timezone.utc)
LONG = "Giá vàng hôm nay tăng thêm 500.000 đồng mỗi lượng. " * 10


class F:
    def fetch(self, url):
        return FetchResult("ok", url, "<html/>", 200)


def make(news_items, extractor):
    db = MemoryDb()
    p = Pipeline(db=db, cfg=Config(), trends_fetch=lambda: [TrendItem("vàng", 100, T0, ())],
                 news_fetch=lambda term: news_items, resolver=lambda u: u.replace("news.google.com", "vnexpress.net"),
                 fetcher=F(), extractor=extractor, sleep=lambda s: None, now=lambda: T0, rand=lambda a, b: a)
    return p, db


def ex(html, url):
    return Extracted(LONG, "Giá vàng tăng", None, None, "2026-12-02T08:30:00+07:00", None, None, None)


def item(i, published="Wed, 02 Dec 2026 00:26:34 GMT"):
    return NewsItem(f"g{i}", f"Tin {i} - VnExpress", f"https://news.google.com/a{i}", published, "VnExpress",
                    "https://vnexpress.net", None)


def test_clean_after_fetch():
    p, db = make([item(1), item(2)], ex)
    assert p.run() == "ok"
    assert p.stats["articles_new"] == 1
    assert p.stats["dup_hash"] == 1
    assert len(db.articles) == 2
    assert all(r.get("cleaned_at") for r in db.raw.values())


def test_second_run_does_not_reclean():
    p, db = make([item(1)], ex)
    p.run()
    p.run()
    assert p.stats["articles_new"] == 0 and p.stats["articles_updated"] == 0


def test_missing_date_goes_to_quarantine():
    no_date = lambda html, url: Extracted(LONG, "Giá vàng", None, None, None, None, None, None)
    p, db = make([item(1, published=None)], no_date)
    p.run()
    assert p.stats["quarantined"] == 1
    assert db.quarantined[0]["reason"] == "missing_date"
    assert db.articles == {}


def test_exception_in_clean_is_quarantined(monkeypatch):
    import trinhsat.run as run_mod

    def boom(raw, now, min_chars):
        raise ValueError("x")

    monkeypatch.setattr(run_mod, "clean_raw", boom)
    p, db = make([item(1)], ex)
    assert p.run() == "ok"
    assert db.quarantined[0]["reason"] == "exception"
    assert "ValueError" in db.quarantined[0]["detail"]

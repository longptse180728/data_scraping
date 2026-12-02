from datetime import datetime, timedelta, timezone

import pytest

from trinhsat.db import Db
from trinhsat.feeds import NewsItem
from trinhsat.trends import TrendNews

pytestmark = pytest.mark.db
T0 = datetime(2026, 12, 2, tzinfo=timezone.utc)
ITEM = NewsItem("g1", "Tiêu đề", "https://news.google.com/rss/articles/g1", "Wed, 02 Dec 2026 00:26:34 GMT",
                "VnExpress", "https://vnexpress.net", "<a>x</a>")


def test_migrations_idempotent(pg):
    from trinhsat.migrate import apply_migrations
    assert apply_migrations(pg) == []


def test_trend_upsert_snapshot_and_root_traffic(pg):
    db = Db(pg)
    a = db.upsert_trend("uefa", 200, T0)
    b = db.upsert_trend("uefa", 500, T0 + timedelta(hours=2))
    assert a == b
    pg.execute("INSERT INTO keywords(term, depth, parent_id, origin) VALUES ('real madrid', 1, %s, 'auto')", (a,))
    rows = {r["term"]: r for r in db.active_keyword_rows()}
    assert rows["uefa"]["root_traffic"] == 500
    assert rows["real madrid"]["root_traffic"] == 500


def test_sync_manual_and_lifecycle(pg):
    db = Db(pg)
    db.upsert_trend("xe điện", 100, T0 - timedelta(days=5))
    db.upsert_trend("cũ", 100, T0 - timedelta(days=5))
    db.sync_manual(["xe điện", "bất động sản"])
    db.apply_trend_lifecycle(T0, 3)
    rows = {r["term"]: r for r in pg.execute("SELECT term, origin, active, pinned_manual FROM keywords").fetchall()}
    assert rows["xe điện"] == {"term": "xe điện", "origin": "trend", "active": True, "pinned_manual": True}
    assert rows["bất động sản"]["origin"] == "manual"
    assert rows["cũ"]["active"] is False
    db.sync_manual([])
    rows = {r["term"]: r for r in pg.execute("SELECT term, active, pinned_manual FROM keywords").fetchall()}
    assert rows["bất động sản"]["active"] is False
    assert rows["xe điện"]["pinned_manual"] is False


def test_raw_flow(pg):
    db = Db(pg)
    k = db.upsert_trend("uefa", None, T0)
    assert db.insert_raw_news(k, ITEM) is True
    assert db.insert_raw_news(k, ITEM) is False
    assert db.insert_raw_trend_news(k, TrendNews("https://kenh14.vn/b.chn", "B", "Kenh14.vn")) is True
    pending = db.pending_raw(10)
    assert {p["resolved_url"] for p in pending} == {None, "https://kenh14.vn/b.chn"}
    rid = next(p["id"] for p in pending if p["resolved_url"] is None)
    db.save_fetch(rid, status="ok", resolved_url="https://vnexpress.net/a", raw_text="nội dung", meta={"title": "A"})
    db.save_fetch(rid, status="ok", meta={"author": "B"})
    r = pg.execute("SELECT fetch_status, attempts, resolved_url, raw_meta FROM raw_articles WHERE id=%s", (rid,)).fetchone()
    assert r["fetch_status"] == "ok" and r["attempts"] == 2
    assert r["resolved_url"] == "https://vnexpress.net/a"
    assert r["raw_meta"] == {"title": "A", "author": "B"}
    db.mark_called(k, T0, True)
    assert pg.execute("SELECT last_new_article_at FROM keywords WHERE id=%s", (k,)).fetchone()["last_new_article_at"] == T0


def test_runs_and_size(pg):
    db = Db(pg)
    rid = db.start_run(T0)
    db.finish_run(rid, "partial", {"news_new": 3}, ["trends_error:X"], 123)
    r = pg.execute("SELECT status, stats, warnings, db_size_bytes, finished_at FROM runs WHERE id=%s", (rid,)).fetchone()
    assert (r["status"], r["stats"], r["warnings"], r["db_size_bytes"]) == ("partial", {"news_new": 3}, ["trends_error:X"], 123)
    assert r["finished_at"] is not None
    assert db.db_size_bytes() > 0

from datetime import datetime, timedelta, timezone

from trinhsat.feeds import NewsItem
from trinhsat.memdb import MemoryDb
from trinhsat.trends import TrendNews

T0 = datetime(2026, 12, 2, tzinfo=timezone.utc)
ITEM = NewsItem("g1", "Tiêu đề", "https://news.google.com/rss/articles/g1", None, "VnExpress", "https://vnexpress.net", None)


def test_trend_upsert_and_snapshot():
    db = MemoryDb()
    a = db.upsert_trend("uefa", 200, T0)
    b = db.upsert_trend("uefa", 500, T0 + timedelta(hours=2))
    assert a == b
    assert db.keywords[a]["trend_first_seen_at"] == T0
    assert [s["approx_traffic"] for s in db.snapshots] == [200, 500]
    assert db.active_keyword_rows()[0]["root_traffic"] == 500


def test_sync_manual():
    db = MemoryDb()
    t = db.upsert_trend("xe điện", 100, T0)
    db.sync_manual(["xe điện", "bất động sản"])
    by_term = {k["term"]: k for k in db.keywords.values()}
    assert by_term["xe điện"]["origin"] == "trend" and by_term["xe điện"]["pinned_manual"]
    assert by_term["bất động sản"]["origin"] == "manual"
    db.sync_manual([])
    assert not by_term["bất động sản"]["active"]
    assert db.keywords[t]["active"] and not db.keywords[t]["pinned_manual"]


def test_trend_lifecycle():
    db = MemoryDb()
    old = db.upsert_trend("cũ", None, T0 - timedelta(days=4))
    pinned = db.upsert_trend("ghim", None, T0 - timedelta(days=4))
    db.sync_manual(["ghim"])
    new = db.upsert_trend("mới", None, T0)
    db.apply_trend_lifecycle(T0, 3)
    assert not db.keywords[old]["active"]
    assert db.keywords[pinned]["active"]
    assert db.keywords[new]["active"]


def test_raw_insert_pending_and_save():
    db = MemoryDb()
    k = db.upsert_trend("uefa", None, T0)
    assert db.insert_raw_news(k, ITEM) is True
    assert db.insert_raw_news(k, ITEM) is False
    assert db.insert_raw_trend_news(k, TrendNews("https://kenh14.vn/b.chn", "B", "Kenh14.vn"), T0) is True
    assert db.raw[2]["rss_published"] == "2026-12-02T00:00:00+00:00"
    pending = db.pending_raw(10)
    assert len(pending) == 2
    rid = pending[0]["id"]
    db.save_fetch(rid, status="ok", resolved_url="https://vnexpress.net/a", raw_text="nội dung", meta={"title": "A"})
    r = db.raw[rid]
    assert (r["fetch_status"], r["attempts"], r["raw_meta"]["title"]) == ("ok", 1, "A")
    assert len(db.pending_raw(10)) == 1


def test_pending_stops_after_4_attempts():
    db = MemoryDb()
    k = db.upsert_trend("uefa", None, T0)
    db.insert_raw_news(k, ITEM)
    rid = db.pending_raw(1)[0]["id"]
    for _ in range(4):
        db.save_fetch(rid, status="unresolved")
    assert db.pending_raw(10) == []


def test_runs():
    db = MemoryDb()
    rid = db.start_run(T0)
    db.finish_run(rid, "ok", {"x": 1}, [], None)
    assert db.runs[rid]["status"] == "ok"

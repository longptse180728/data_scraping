from datetime import datetime, timezone

import pytest

from trinhsat.config import Config
from trinhsat.extractor import Extracted
from trinhsat.feeds import NewsItem
from trinhsat.fetcher import FetchResult
from trinhsat.google_http import GoogleBlocked
from trinhsat.memdb import MemoryDb
from trinhsat.run import LockHeld, Pipeline, run_lock
from trinhsat.trends import TrendItem, TrendNews

T0 = datetime(2026, 12, 2, tzinfo=timezone.utc)
LONG = "Nội dung bài báo rất dài. " * 30


def news(n, term):
    return [NewsItem(f"{term}-{i}", f"Tin {i}", f"https://news.google.com/rss/articles/{term}-{i}", None,
                     "VnExpress", "https://vnexpress.net", None) for i in range(n)]


class FakeFetcher:
    def __init__(self, by_url=None):
        self.by_url = by_url or {}
        self.calls = []

    def fetch(self, url):
        self.calls.append(url)
        r = self.by_url.get(url, "ok")
        if isinstance(r, Exception):
            raise r
        return FetchResult(r, url, "<html>x</html>" if r == "ok" else None, 200)


def extractor(html, url):
    return Extracted(LONG, "Tiêu đề", None, "2026-12-02", None, None, None, None)


def make(*, trends=None, news_fn=None, resolver=None, fetcher=None, cfg=None, extract=extractor):
    db = MemoryDb()
    slept = []
    p = Pipeline(
        db=db,
        cfg=cfg or Config(),
        trends_fetch=trends or (lambda: [TrendItem("uefa", 500, T0, (TrendNews("https://kenh14.vn/b.chn", "B", "Kenh14.vn"),))]),
        news_fetch=news_fn or (lambda term: news(2, term)),
        resolver=resolver or (lambda u: u.replace("news.google.com/rss/articles", "vnexpress.net")),
        fetcher=fetcher or FakeFetcher(),
        extractor=extract,
        sleep=slept.append,
        now=lambda: T0,
        rand=lambda a, b: a,
    )
    return p, db, slept


def test_happy_path():
    p, db, slept = make()
    assert p.run() == "ok"
    assert p.stats["trends"] == 1
    assert p.stats["trend_news_new"] == 1
    assert p.stats["keywords_called"] == 1
    assert p.stats["news_new"] == 2
    assert p.stats["fetched_ok"] == 3
    assert all(r["fetch_status"] == "ok" for r in db.raw.values())
    assert db.runs[1]["status"] == "ok"


def test_manual_called_first_and_delay_between_calls():
    calls = []
    cfg = Config(manual_keywords=["xe điện"])
    p, db, slept = make(cfg=cfg, news_fn=lambda term: calls.append(term) or [])
    p.run()
    assert calls == ["xe điện", "uefa"]
    assert slept.count(3.0) == 1


def test_limit_and_max_keywords():
    p, db, _ = make(news_fn=lambda term: news(10, term), cfg=Config(manual_keywords=["a", "b"]))
    p.run(max_keywords=2, limit=3)
    assert p.stats["keywords_called"] == 2
    assert p.stats["news_new"] == 6


def test_news_blocked_stops_and_marks_blocked():
    calls = []

    def blocked(term):
        calls.append(term)
        raise GoogleBlocked(term)

    p, db, _ = make(news_fn=blocked, cfg=Config(manual_keywords=["a", "b"]))
    assert p.run() == "blocked"
    assert calls == ["a"]
    assert "news_blocked" in p.warnings


def test_trends_error_is_warning_only():
    def boom():
        raise RuntimeError("x")

    p, db, _ = make(trends=boom, cfg=Config(manual_keywords=["xe điện"]))
    assert p.run() == "partial"
    assert p.warnings == ["trends_error:RuntimeError"]
    assert p.stats["keywords_called"] == 1


def test_unresolved_and_no_fulltext_reasons():
    fetcher = FakeFetcher({"https://vnexpress.net/uefa-1": "challenge", "https://kenh14.vn/b.chn": "robots"})
    p, db, _ = make(fetcher=fetcher, resolver=lambda u: None if u.endswith("-0") else u.replace("news.google.com/rss/articles", "vnexpress.net"))
    p.run()
    st = {r["google_guid"]: (r["fetch_status"], r["raw_meta"].get("reason")) for r in db.raw.values()}
    assert st["uefa-0"] == ("unresolved", None)
    assert st["uefa-1"] == ("no_fulltext", "challenge")
    assert st["trend:https://kenh14.vn/b.chn"] == ("no_fulltext", "robots")


def test_short_text_is_no_fulltext():
    short = lambda html, url: Extracted("ngắn", None, None, None, None, None, None, None)
    p, db, _ = make(extract=short)
    p.run()
    assert {(r["fetch_status"], r["raw_meta"]["reason"]) for r in db.raw.values()} == {("no_fulltext", "short")}


def test_per_article_exception_does_not_stop_run():
    fetcher = FakeFetcher({"https://vnexpress.net/uefa-0": ValueError("boom")})
    p, db, _ = make(fetcher=fetcher)
    assert p.run() == "ok"
    st = {r["google_guid"]: r for r in db.raw.values()}
    assert st["uefa-0"]["fetch_status"] == "failed"
    assert st["uefa-0"]["raw_meta"]["reason"] == "exception:ValueError"
    assert st["uefa-1"]["fetch_status"] == "ok"


def test_db_failure_marks_failed_and_reraises():
    p, db, _ = make()

    def broken(limit):
        raise ConnectionError("db down")

    db.pending_raw = broken
    with pytest.raises(ConnectionError):
        p.run()
    assert db.runs[1]["status"] == "failed"


def test_db_size_warning():
    p, db, _ = make()
    db.db_size_bytes = lambda: 450_000_000
    assert p.run() == "partial"
    assert "db_size_over_80pct" in p.warnings


def test_run_lock(tmp_path):
    lock = tmp_path / "run.lock"
    with run_lock(lock):
        assert lock.exists()
        with pytest.raises(LockHeld):
            with run_lock(lock):
                pass
    assert not lock.exists()


def test_run_lock_removes_stale(tmp_path):
    lock = tmp_path / "run.lock"
    lock.write_text("123")
    import os
    os.utime(lock, (0, 0))
    with run_lock(lock):
        pass


def test_setup_logging_without_console(tmp_path, monkeypatch):
    # pythonw.exe (tác vụ chạy nền, không cửa sổ) có sys.stdout / sys.stderr = None.
    import logging
    import sys

    from trinhsat.run import setup_logging

    monkeypatch.setattr(sys, "stdout", None)
    monkeypatch.setattr(sys, "stderr", None)
    root = logging.getLogger()
    saved = root.handlers[:]
    try:
        setup_logging(tmp_path / "logs")
        assert [type(h).__name__ for h in root.handlers] == ["RotatingFileHandler"]
        logging.getLogger("trinhsat").warning("chạy nền không cửa sổ")
        for h in root.handlers:
            h.flush()
        assert "chạy nền không cửa sổ" in (tmp_path / "logs" / "trinhsat.log").read_text(encoding="utf-8")
    finally:
        for h in root.handlers:
            h.close()
        root.handlers[:] = saved

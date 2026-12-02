import argparse
import json
import logging
import logging.handlers
import os
import random
import sys
import time
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

import httpx
from dotenv import load_dotenv

from trinhsat.config import Config, load_config
from trinhsat.google_http import GoogleBlocked
from trinhsat.keywords import order_keywords
import traceback

from trinhsat.cleaning.pipeline import Rejected, clean_raw

log = logging.getLogger("trinhsat")

STAT_KEYS = ["trends", "trend_news_new", "keywords_called", "news_new", "fetched_ok", "no_fulltext",
             "unresolved", "failed", "articles_new", "articles_updated", "dup_url", "dup_hash", "quarantined"]


class LockHeld(Exception):
    pass


@contextmanager
def run_lock(path: Path, stale_seconds: int = 3 * 3600, now=time.time):
    path = Path(path)
    if path.exists():
        if now() - path.stat().st_mtime < stale_seconds:
            raise LockHeld(str(path))
        path.unlink()
    fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    os.write(fd, str(os.getpid()).encode())
    os.close(fd)
    try:
        yield
    finally:
        path.unlink(missing_ok=True)


class Pipeline:
    def __init__(self, *, db, cfg: Config, trends_fetch, news_fetch, resolver, fetcher, extractor,
                 sleep=time.sleep, now=lambda: datetime.now(timezone.utc), rand=random.uniform):
        self.db = db
        self.cfg = cfg
        self.trends_fetch = trends_fetch
        self.news_fetch = news_fetch
        self.resolver = resolver
        self.fetcher = fetcher
        self.extractor = extractor
        self.sleep = sleep
        self.now = now
        self.rand = rand
        self.stats: dict[str, int] = {}
        self.warnings: list[str] = []
        self.blocked = False

    def warn(self, code: str) -> None:
        log.warning("cảnh báo: %s", code)
        self.warnings.append(code)

    # --- các bước ---
    def step_keywords(self) -> None:
        now = self.now()
        self.db.sync_manual(self.cfg.manual_keywords)
        try:
            items = self.trends_fetch()
        except Exception as e:  # GoogleBlocked cũng chỉ là cảnh báo ở bước này
            log.exception("Không lấy được Google Trends")
            self.warn(f"trends_error:{type(e).__name__}")
            items = []
        for it in items:
            kid = self.db.upsert_trend(it.term, it.traffic, now)
            for n in it.news:
                if self.db.insert_raw_trend_news(kid, n, it.published):
                    self.stats["trend_news_new"] += 1
        self.stats["trends"] = len(items)
        self.db.apply_trend_lifecycle(now, self.cfg.trends.inactive_after_days)

    def step_news(self, max_keywords: int | None, limit: int | None) -> None:
        cap = self.cfg.crawl.max_news_calls_per_run
        if max_keywords is not None:
            cap = min(cap, max_keywords)
        for i, kw in enumerate(order_keywords(self.db.active_keyword_rows(), cap)):
            if i:
                self.sleep(self.rand(*self.cfg.rss.delay_seconds))
            try:
                items = self.news_fetch(kw["term"])
            except GoogleBlocked:
                self.blocked = True
                self.warn("news_blocked")
                break
            except Exception as e:
                log.exception("Lỗi RSS cho từ khóa %s", kw["term"])
                self.warn(f"news_error:{type(e).__name__}")
                continue
            if limit is not None:
                items = items[:limit]
            new = sum(1 for it in items if self.db.insert_raw_news(kw["id"], it))
            self.db.mark_called(kw["id"], self.now(), new > 0)
            self.stats["keywords_called"] += 1
            self.stats["news_new"] += new

    def _fetch_one(self, row: dict) -> None:
        url = row["resolved_url"] or (self.resolver(row["google_url"]) if row["google_url"] else None)
        if not url:
            self.db.save_fetch(row["id"], status="unresolved")
            self.stats["unresolved"] += 1
            return
        res = self.fetcher.fetch(url)
        if res.status == "ok":
            ex = self.extractor(res.html, res.url)
            if ex is not None and len(ex.text) >= self.cfg.fetch.min_fulltext_chars:
                meta = {"title": ex.title, "author": ex.author, "date_raw": ex.date_raw,
                        "published_meta": ex.published_meta, "image": ex.image, "canonical": ex.canonical,
                        "sitename": ex.sitename, "final_url": res.url}
                self.db.save_fetch(row["id"], status="ok", resolved_url=url, raw_text=ex.text, meta=meta)
                self.stats["fetched_ok"] += 1
                return
            reason = "short"
        elif res.status == "failed":
            self.db.save_fetch(row["id"], status="failed", resolved_url=url,
                               meta={"reason": f"http:{res.http_status}", "final_url": res.url})
            self.stats["failed"] += 1
            return
        else:
            reason = res.status
        self.db.save_fetch(row["id"], status="no_fulltext", resolved_url=url,
                           meta={"reason": reason, "final_url": res.url})
        self.stats["no_fulltext"] += 1

    def step_fetch(self) -> None:
        for row in self.db.pending_raw(self.cfg.crawl.max_fetch_per_run):
            try:
                self._fetch_one(row)
            except Exception as e:
                if type(e).__module__.startswith("psycopg"):
                    raise  # lỗi DB là lỗi hệ thống: dừng lượt
                self._fail_row(row, e)

    def _fail_row(self, row: dict, e: Exception) -> None:
        log.exception("Lỗi khi tải bài %s", row["id"])
        self.db.save_fetch(row["id"], status="failed", meta={"reason": f"exception:{type(e).__name__}"})
        self.stats["failed"] += 1

    def step_clean(self) -> None:
        now = self.now()
        outcome_key = {"new": "articles_new", "updated": "articles_updated", "dup_url": "dup_url",
                       "dup_hash": "dup_hash"}
        for raw in self.db.raws_to_clean(self.cfg.crawl.max_fetch_per_run):
            try:
                out = clean_raw(raw, now, self.cfg.fetch.min_fulltext_chars)
                if isinstance(out, Rejected):
                    self.db.quarantine(raw["id"], "clean", out.reason, out.detail)
                    self.stats["quarantined"] += 1
                else:
                    self.stats[outcome_key[self.db.save_article(raw["id"], out)]] += 1
            except Exception as e:
                if type(e).__module__.startswith("psycopg"):
                    raise
                log.exception("Lỗi khi làm sạch bài %s", raw["id"])
                self.db.quarantine(raw["id"], "clean", "exception", traceback.format_exc(limit=5)[-2000:])
                self.stats["quarantined"] += 1
            self.db.mark_cleaned(raw["id"])

    def _check_size(self) -> int | None:
        size = self.db.db_size_bytes()
        st = self.cfg.storage
        if size is not None and size > st.db_warn_ratio * st.db_limit_bytes:
            self.warn("db_size_over_80pct")
        return size

    def run(self, *, max_keywords: int | None = None, limit: int | None = None) -> str:
        self.stats = {k: 0 for k in STAT_KEYS}
        self.warnings = []
        self.blocked = False
        run_id = self.db.start_run(self.now())
        status, size = "failed", None
        try:
            self.step_keywords()
            self.step_news(max_keywords, limit)
            self.step_fetch()
            self.step_clean()
            size = self._check_size()
            status = "blocked" if self.blocked else ("partial" if self.warnings else "ok")
            return status
        finally:
            try:
                self.db.finish_run(run_id, status, self.stats, self.warnings, size)
            except Exception:
                log.exception("Không ghi được kết quả lượt chạy")


def setup_logging(log_dir: Path = Path("logs")) -> None:
    log_dir.mkdir(exist_ok=True)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    fmt = logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s")
    fh = logging.handlers.RotatingFileHandler(log_dir / "trinhsat.log", maxBytes=5 * 1024 * 1024,
                                              backupCount=5, encoding="utf-8")
    fh.setFormatter(fmt)
    sh = logging.StreamHandler()
    sh.setFormatter(fmt)
    root = logging.getLogger()
    root.setLevel(logging.INFO)
    root.handlers[:] = [fh, sh]


def parse_args(argv=None):
    ap = argparse.ArgumentParser(prog="python -m trinhsat.run")
    ap.add_argument("--config", default="config.yaml")
    ap.add_argument("--dry-run", action="store_true", help="chạy thật trên mạng nhưng không ghi DB")
    ap.add_argument("--max-keywords", type=int, default=None)
    ap.add_argument("--limit", type=int, default=None, help="số tin tối đa mỗi từ khóa")
    return ap.parse_args(argv)


def build_pipeline(cfg: Config, client: httpx.Client, db) -> Pipeline:
    from trinhsat.extractor import extract
    from trinhsat.feeds import fetch_news
    from trinhsat.fetcher import Fetcher
    from trinhsat.resolver import resolve
    from trinhsat.trends import fetch_trends

    fetcher = Fetcher(client, user_agent=cfg.fetch.user_agent, per_domain_delay=cfg.fetch.per_domain_delay_seconds,
                      retries=cfg.fetch.retries)
    return Pipeline(db=db, cfg=cfg,
                    trends_fetch=lambda: fetch_trends(client, cfg.trends.url),
                    news_fetch=lambda term: fetch_news(client, term, cfg.rss),
                    resolver=resolve, fetcher=fetcher, extractor=extract)


def main(argv=None) -> int:
    args = parse_args(argv)
    setup_logging()
    load_dotenv()
    cfg = load_config(args.config)
    try:
        with run_lock(Path("run.lock")):
            headers = {"User-Agent": cfg.fetch.user_agent, "Accept-Language": "vi,en;q=0.5"}
            with httpx.Client(headers=headers, timeout=cfg.fetch.timeout_seconds, follow_redirects=True) as client:
                if args.dry_run:
                    from trinhsat.memdb import MemoryDb
                    db = MemoryDb()
                else:
                    from trinhsat.db import Db
                    db = Db.connect(os.environ["SUPABASE_DB_URL"])
                p = build_pipeline(cfg, client, db)
                status = p.run(max_keywords=args.max_keywords, limit=args.limit)
                log.info("Kết thúc lượt chạy: %s %s", status, json.dumps(p.stats, ensure_ascii=False))
                if args.dry_run:
                    print(json.dumps({"status": status, "stats": p.stats, "warnings": p.warnings},
                                     ensure_ascii=False, indent=2))
                return 0
    except LockHeld:
        log.warning("Đang có lượt chạy khác, bỏ qua.")
        return 2
    except Exception:
        log.exception("Lượt chạy thất bại")
        return 1


if __name__ == "__main__":
    sys.exit(main())

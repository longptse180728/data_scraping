import itertools
from datetime import datetime, timedelta


class MemoryDb:
    """DB trong bộ nhớ, cùng giao diện với trinhsat.db.Db. Dùng cho test và --dry-run."""

    def __init__(self):
        self.keywords: dict[int, dict] = {}
        self.snapshots: list[dict] = []
        self.raw: dict[int, dict] = {}
        self.runs: dict[int, dict] = {}
        self._kid = itertools.count(1)
        self._rid = itertools.count(1)
        self._runid = itertools.count(1)
        self._clock = itertools.count(1)  # "thời điểm" tăng dần cho fetched_at / cleaned_at
        self.articles: dict[int, dict] = {}
        self.quarantined: list[dict] = []
        self.quantities: dict[int, list] = {}
        self._aid = itertools.count(1)

    # --- runs ---
    def start_run(self, now: datetime) -> int:
        rid = next(self._runid)
        self.runs[rid] = {"id": rid, "started_at": now, "status": "running"}
        return rid

    def finish_run(self, run_id, status, stats, warnings, db_size) -> None:
        self.runs[run_id].update(status=status, stats=dict(stats), warnings=list(warnings), db_size_bytes=db_size)

    def db_size_bytes(self):
        return None

    # --- keywords ---
    def _by_term(self, term: str) -> dict | None:
        return next((k for k in self.keywords.values() if k["term"] == term), None)

    def _new_keyword(self, **kw) -> dict:
        kid = next(self._kid)
        row = {"id": kid, "depth": 0, "parent_id": None, "active": True, "pinned_manual": False,
               "trend_first_seen_at": None, "trend_last_seen_at": None, "last_called_at": None,
               "last_new_article_at": None, **kw}
        self.keywords[kid] = row
        return row

    def sync_manual(self, terms: list[str]) -> None:
        for term in terms:
            k = self._by_term(term)
            if k is None:
                self._new_keyword(term=term, origin="manual", pinned_manual=True)
            else:
                k.update(pinned_manual=True, active=True, depth=0, parent_id=None)
                if k["origin"] != "trend":
                    k["origin"] = "manual"
        for k in self.keywords.values():
            if k["pinned_manual"] and k["term"] not in terms:
                k["pinned_manual"] = False
                if k["origin"] == "manual":
                    k["active"] = False

    def upsert_trend(self, term, traffic, seen_at) -> int:
        k = self._by_term(term)
        if k is None:
            k = self._new_keyword(term=term, origin="trend", trend_first_seen_at=seen_at)
        k.update(origin="trend", depth=0, parent_id=None, active=True, trend_last_seen_at=seen_at)
        if k["trend_first_seen_at"] is None:
            k["trend_first_seen_at"] = seen_at
        if traffic is not None:
            self.snapshots.append({"keyword_id": k["id"], "seen_at": seen_at, "approx_traffic": traffic})
        return k["id"]

    def apply_trend_lifecycle(self, now, inactive_after_days) -> None:
        cutoff = now - timedelta(days=inactive_after_days)
        for k in self.keywords.values():
            if (k["origin"] == "trend" and k["active"] and not k["pinned_manual"]
                    and k["trend_last_seen_at"] is not None and k["trend_last_seen_at"] < cutoff):
                k["active"] = False

    def _root(self, k: dict) -> dict:
        hops = 0
        while k["parent_id"] is not None and hops < 5:
            k = self.keywords[k["parent_id"]]
            hops += 1
        return k

    def _latest_traffic(self, keyword_id: int):
        snaps = [s for s in self.snapshots if s["keyword_id"] == keyword_id]
        return max(snaps, key=lambda s: s["seen_at"])["approx_traffic"] if snaps else None

    def active_keyword_rows(self) -> list[dict]:
        out = []
        for k in self.keywords.values():
            if k["active"]:
                out.append({"id": k["id"], "term": k["term"], "depth": k["depth"], "origin": k["origin"],
                            "pinned_manual": k["pinned_manual"],
                            "root_traffic": self._latest_traffic(self._root(k)["id"]),
                            "last_called_at": k["last_called_at"]})
        return out

    def mark_called(self, keyword_id, now, got_new) -> None:
        k = self.keywords[keyword_id]
        k["last_called_at"] = now
        if got_new:
            k["last_new_article_at"] = now

    # --- raw_articles ---
    def _guid_exists(self, guid: str) -> bool:
        return any(r["google_guid"] == guid for r in self.raw.values())

    def _insert_raw(self, **row) -> bool:
        if self._guid_exists(row["google_guid"]):
            return False
        rid = next(self._rid)
        self.raw[rid] = {"id": rid, "resolved_url": None, "raw_text": None, "raw_meta": {},
                         "fetch_status": "pending", "attempts": 0, "fetched_at": None, **row}
        return True

    def insert_raw_news(self, keyword_id, item) -> bool:
        return self._insert_raw(origin="news_rss", google_guid=item.guid, google_url=item.google_url,
                                keyword_id=keyword_id, rss_title=item.title, rss_description=item.description,
                                rss_published=item.published_raw, rss_source_name=item.source_name,
                                rss_source_url=item.source_url)

    def insert_raw_trend_news(self, keyword_id, news, published=None) -> bool:
        return self._insert_raw(origin="trends", google_guid="trend:" + news.url, google_url=None,
                                keyword_id=keyword_id, rss_title=news.title, rss_description=None,
                                rss_published=published.isoformat() if published else None,
                                rss_source_name=news.source, rss_source_url=None, resolved_url_hint=news.url)

    def pending_raw(self, limit: int) -> list[dict]:
        rows = [r for r in self.raw.values()
                if r["fetch_status"] in ("pending", "unresolved", "no_fulltext", "failed") and r["attempts"] < 4]
        rows.sort(key=lambda r: r["id"])
        return [{"id": r["id"], "google_url": r["google_url"],
                 "resolved_url": r["resolved_url"] or r.get("resolved_url_hint"),
                 "attempts": r["attempts"], "fetch_status": r["fetch_status"]} for r in rows[:limit]]

    def save_fetch(self, raw_id, *, status, resolved_url=None, raw_text=None, meta=None) -> None:
        r = self.raw[raw_id]
        r["fetch_status"] = status
        if resolved_url is not None:
            r["resolved_url"] = resolved_url
        if raw_text is not None:
            r["raw_text"] = raw_text
        r["raw_meta"] = {**r["raw_meta"], **(meta or {})}
        r["attempts"] += 1
        r["fetched_at"] = next(self._clock)

    # --- articles (Kế hoạch 2) ---
    def raws_to_clean(self, limit: int) -> list[dict]:
        rows = [r for r in self.raw.values()
                if r["fetch_status"] != "pending"
                and (r.get("cleaned_at") is None or (r["fetched_at"] or 0) > r["cleaned_at"])]
        rows.sort(key=lambda r: r["id"])
        return [dict(r) for r in rows[:limit]]

    def mark_cleaned(self, raw_id) -> None:
        self.raw[raw_id]["cleaned_at"] = next(self._clock)

    def quarantine(self, raw_id, stage, reason, detail) -> None:
        self.quarantined.append({"raw_id": raw_id, "stage": stage, "reason": reason, "detail": detail})

    def save_article(self, raw_id, art) -> str:
        other = next((a for a in self.articles.values() if a["url"] == art.url), None)
        if other is not None and other["raw_id"] != raw_id:
            return "dup_url"
        mine = next((a for a in self.articles.values() if a["raw_id"] == raw_id), None)
        fields = {k: v for k, v in vars(art).items() if k != "quantities"}
        if mine is None:
            aid = next(self._aid)
            mine = {"id": aid, "raw_id": raw_id, "duplicate_of": None, "near_dup_score": None,
                    "ai_status": "none", "created_order": aid}
            self.articles[aid] = mine
            outcome = "new"
        else:
            outcome = "updated"
        mine.update(fields, status="cleaned")
        dup = None
        if art.has_fulltext:
            cands = [a for a in self.articles.values()
                     if a["id"] != mine["id"] and a["content_hash"] == art.content_hash
                     and a["has_fulltext"] and a["duplicate_of"] is None]
            if cands:
                dup = min(cands, key=lambda a: (a["published_at"], a["created_order"]))["id"]
        mine["duplicate_of"] = dup
        self.quantities[mine["id"]] = list(art.quantities)
        return "dup_hash" if dup else outcome

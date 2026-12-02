from datetime import datetime

import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb


def connect(dsn: str) -> psycopg.Connection:
    # prepare_threshold=None: tương thích pooler của Supabase.
    return psycopg.connect(dsn, autocommit=True, row_factory=dict_row, prepare_threshold=None)


class Db:
    def __init__(self, conn: psycopg.Connection):
        self.conn = conn

    @classmethod
    def connect(cls, dsn: str) -> "Db":
        conn = connect(dsn)
        conn.execute("SET search_path TO public, extensions")
        return cls(conn)

    def _one(self, sql, params=()):
        return self.conn.execute(sql, params).fetchone()

    def _all(self, sql, params=()):
        return self.conn.execute(sql, params).fetchall()

    # --- runs ---
    def start_run(self, now: datetime) -> int:
        return self._one("INSERT INTO runs(started_at, status) VALUES (%s, 'running') RETURNING id", (now,))["id"]

    def finish_run(self, run_id, status, stats, warnings, db_size) -> None:
        self.conn.execute(
            "UPDATE runs SET finished_at = now(), status = %s, stats = %s, warnings = %s, db_size_bytes = %s"
            " WHERE id = %s",
            (status, Jsonb(dict(stats)), list(warnings), db_size, run_id),
        )

    def db_size_bytes(self) -> int:
        return self._one("SELECT pg_database_size(current_database()) AS n")["n"]

    # --- keywords ---
    def sync_manual(self, terms: list[str]) -> None:
        with self.conn.transaction():
            for term in terms:
                self.conn.execute(
                    "INSERT INTO keywords(term, depth, origin, active, pinned_manual)"
                    " VALUES (%s, 0, 'manual', true, true)"
                    " ON CONFLICT (term) DO UPDATE SET pinned_manual = true, active = true, depth = 0,"
                    " parent_id = NULL,"
                    " origin = CASE WHEN keywords.origin = 'trend' THEN 'trend' ELSE 'manual' END",
                    (term,),
                )
            self.conn.execute(
                "UPDATE keywords SET pinned_manual = false,"
                " active = CASE WHEN origin = 'manual' THEN false ELSE active END"
                " WHERE pinned_manual AND NOT (term = ANY(%s))",
                (list(terms),),
            )

    def upsert_trend(self, term, traffic, seen_at) -> int:
        with self.conn.transaction():
            kid = self._one(
                "INSERT INTO keywords(term, depth, origin, active, trend_first_seen_at, trend_last_seen_at)"
                " VALUES (%s, 0, 'trend', true, %s, %s)"
                " ON CONFLICT (term) DO UPDATE SET origin = 'trend', depth = 0, parent_id = NULL, active = true,"
                " trend_first_seen_at = COALESCE(keywords.trend_first_seen_at, EXCLUDED.trend_first_seen_at),"
                " trend_last_seen_at = EXCLUDED.trend_last_seen_at"
                " RETURNING id",
                (term, seen_at, seen_at),
            )["id"]
            if traffic is not None:
                self.conn.execute(
                    "INSERT INTO trend_snapshots(keyword_id, seen_at, approx_traffic) VALUES (%s, %s, %s)"
                    " ON CONFLICT DO NOTHING",
                    (kid, seen_at, traffic),
                )
        return kid

    def apply_trend_lifecycle(self, now, inactive_after_days) -> None:
        self.conn.execute(
            "UPDATE keywords SET active = false"
            " WHERE origin = 'trend' AND active AND NOT pinned_manual"
            " AND trend_last_seen_at < %s - make_interval(days => %s)",
            (now, inactive_after_days),
        )

    def active_keyword_rows(self) -> list[dict]:
        return self._all(
            """
            WITH RECURSIVE chain AS (
              SELECT id, id AS root_id, parent_id, 0 AS hops FROM keywords WHERE active
              UNION ALL
              SELECT c.id, p.id, p.parent_id, c.hops + 1
              FROM chain c JOIN keywords p ON p.id = c.parent_id
              WHERE c.hops < 5
            ),
            roots AS (SELECT DISTINCT ON (id) id, root_id FROM chain ORDER BY id, hops DESC),
            traffic AS (
              SELECT DISTINCT ON (keyword_id) keyword_id, approx_traffic
              FROM trend_snapshots ORDER BY keyword_id, seen_at DESC
            )
            SELECT k.id, k.term, k.depth, k.origin, k.pinned_manual,
                   t.approx_traffic AS root_traffic, k.last_called_at
            FROM keywords k
            JOIN roots r ON r.id = k.id
            LEFT JOIN traffic t ON t.keyword_id = r.root_id
            WHERE k.active
            """
        )

    def mark_called(self, keyword_id, now, got_new) -> None:
        self.conn.execute(
            "UPDATE keywords SET last_called_at = %s,"
            " last_new_article_at = CASE WHEN %s THEN %s ELSE last_new_article_at END WHERE id = %s",
            (now, got_new, now, keyword_id),
        )

    # --- raw_articles ---
    def insert_raw_news(self, keyword_id, item) -> bool:
        row = self._one(
            "INSERT INTO raw_articles(origin, google_guid, google_url, keyword_id, rss_title, rss_description,"
            " rss_published, rss_source_name, rss_source_url)"
            " VALUES ('news_rss', %s, %s, %s, %s, %s, %s, %s, %s)"
            " ON CONFLICT (google_guid) DO NOTHING RETURNING id",
            (item.guid, item.google_url, keyword_id, item.title, item.description, item.published_raw,
             item.source_name, item.source_url),
        )
        return row is not None

    def insert_raw_trend_news(self, keyword_id, news, published=None) -> bool:
        row = self._one(
            "INSERT INTO raw_articles(origin, google_guid, google_url, keyword_id, rss_title, rss_source_name,"
            " resolved_url, rss_published)"
            " VALUES ('trends', %s, NULL, %s, %s, %s, %s, %s)"
            " ON CONFLICT (google_guid) DO NOTHING RETURNING id",
            ("trend:" + news.url, keyword_id, news.title, news.source, news.url,
             published.isoformat() if published else None),
        )
        return row is not None

    def pending_raw(self, limit: int) -> list[dict]:
        return self._all(
            "SELECT id, google_url, resolved_url, attempts, fetch_status FROM raw_articles"
            " WHERE fetch_status IN ('pending', 'unresolved', 'no_fulltext', 'failed') AND attempts < 4"
            " ORDER BY created_at, id LIMIT %s",
            (limit,),
        )

    def save_fetch(self, raw_id, *, status, resolved_url=None, raw_text=None, meta=None) -> None:
        self.conn.execute(
            "UPDATE raw_articles SET fetch_status = %s, resolved_url = COALESCE(%s, resolved_url),"
            " raw_text = COALESCE(%s, raw_text), raw_meta = raw_meta || %s,"
            " attempts = attempts + 1, fetched_at = now() WHERE id = %s",
            (status, resolved_url, raw_text, Jsonb(meta or {}), raw_id),
        )

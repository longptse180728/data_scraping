from datetime import datetime

import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from trinhsat.embeddings import parse_pgvector, to_pgvector
from trinhsat.entities.canonical import alias_norm
from trinhsat.graph import idf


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

    # --- articles (Kế hoạch 2) ---
    def raws_to_clean(self, limit: int) -> list[dict]:
        return self._all(
            "SELECT * FROM raw_articles WHERE fetch_status <> 'pending'"
            " AND (cleaned_at IS NULL OR fetched_at > cleaned_at)"
            " ORDER BY created_at, id LIMIT %s",
            (limit,),
        )

    def mark_cleaned(self, raw_id) -> None:
        self.conn.execute("UPDATE raw_articles SET cleaned_at = clock_timestamp() WHERE id = %s", (raw_id,))

    def quarantine(self, raw_id, stage, reason, detail) -> None:
        self.conn.execute(
            "INSERT INTO quarantine(raw_id, stage, reason, detail) VALUES (%s, %s, %s, %s)",
            (raw_id, stage, reason, detail),
        )

    def save_article(self, raw_id, art) -> str:
        with self.conn.transaction():
            other = self._one("SELECT raw_id FROM articles WHERE url = %s", (art.url,))
            if other is not None and other["raw_id"] != raw_id:
                return "dup_url"
            existed = self._one("SELECT id FROM articles WHERE raw_id = %s", (raw_id,)) is not None
            aid = self._one(
                "INSERT INTO articles(raw_id, url, url_is_google, title, body, description, source_domain,"
                " source_name, author, image_url, published_at, content_hash, has_fulltext, status)"
                " VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, 'cleaned')"
                " ON CONFLICT (raw_id) DO UPDATE SET url = EXCLUDED.url, url_is_google = EXCLUDED.url_is_google,"
                " title = EXCLUDED.title, body = EXCLUDED.body, description = EXCLUDED.description,"
                " source_domain = EXCLUDED.source_domain, source_name = EXCLUDED.source_name,"
                " author = EXCLUDED.author, image_url = EXCLUDED.image_url, published_at = EXCLUDED.published_at,"
                " content_hash = EXCLUDED.content_hash, has_fulltext = EXCLUDED.has_fulltext,"
                " status = 'cleaned', updated_at = now()"
                " RETURNING id",
                (raw_id, art.url, art.url_is_google, art.title, art.body, art.description, art.source_domain,
                 art.source_name, art.author, art.image_url, art.published_at, art.content_hash, art.has_fulltext),
            )["id"]
            dup = None
            if art.has_fulltext:
                row = self._one(
                    "SELECT id FROM articles WHERE content_hash = %s AND has_fulltext AND id <> %s"
                    " AND duplicate_of IS NULL ORDER BY published_at, created_at LIMIT 1",
                    (art.content_hash, aid),
                )
                dup = row["id"] if row else None
            self.conn.execute("UPDATE articles SET duplicate_of = %s WHERE id = %s", (dup, aid))
            self.conn.execute("DELETE FROM quantities WHERE article_id = %s", (aid,))
            for q in art.quantities:
                self.conn.execute(
                    "INSERT INTO quantities(article_id, raw_text, kind, value, unit, currency)"
                    " VALUES (%s, %s, %s, %s, %s, %s)",
                    (aid, q.raw_text, q.kind, q.value, q.unit, q.currency),
                )
        return "dup_hash" if dup else ("updated" if existed else "new")

    # --- đồ thị (Kế hoạch 3) ---
    def articles_to_enrich(self, limit: int) -> list[dict]:
        return self._all(
            "SELECT id, title, body, published_at, duplicate_of FROM articles WHERE status = 'cleaned'"
            " ORDER BY published_at, created_at LIMIT %s",
            (limit,),
        )

    def set_embedding(self, aid, vec) -> None:
        self.conn.execute("UPDATE articles SET embedding = %s::vector WHERE id = %s", (to_pgvector(vec), aid))

    def nearest_original(self, aid, vec, published_at, window_days: int):
        row = self._one(
            "SELECT id, 1 - (embedding <=> %(v)s::vector) AS cos FROM articles"
            " WHERE id <> %(id)s AND duplicate_of IS NULL AND embedding IS NOT NULL"
            " AND published_at BETWEEN %(p)s - make_interval(days => %(d)s) AND %(p)s"
            " ORDER BY embedding <=> %(v)s::vector LIMIT 1",
            {"v": to_pgvector(vec), "id": aid, "p": published_at, "d": window_days},
        )
        return (row["id"], float(row["cos"])) if row else None

    def set_near_duplicate(self, aid, orig_id, score) -> None:
        self.conn.execute("UPDATE articles SET duplicate_of = %s, near_dup_score = %s WHERE id = %s",
                          (orig_id, score, aid))

    def resolve_entity(self, name: str, type_: str) -> int:
        key = alias_norm(name)
        row = self._one("SELECT entity_id FROM entity_aliases WHERE alias_norm = %s", (key,))
        if row:
            return row["entity_id"]
        status = "done" if type_ in ("TOPIC", "EVENT") else "pending"
        eid = self._one(
            "INSERT INTO entities(name, type, canonical_status) VALUES (%s, %s, %s)"
            " ON CONFLICT (name, type) DO UPDATE SET name = EXCLUDED.name RETURNING id",
            (name, type_, status),
        )["id"]
        self.conn.execute("INSERT INTO entity_aliases(alias_norm, entity_id) VALUES (%s, %s) ON CONFLICT DO NOTHING",
                          (key, eid))
        return eid

    def _upsert_mention(self, aid, eid, count, source, confidence) -> None:
        self.conn.execute(
            "INSERT INTO mentions(article_id, entity_id, count, source, confidence) VALUES (%s, %s, %s, %s, %s)"
            " ON CONFLICT (article_id, entity_id) DO UPDATE SET count = mentions.count + EXCLUDED.count,"
            " source = CASE WHEN EXCLUDED.source = 'llm' THEN 'llm' ELSE mentions.source END,"
            " confidence = greatest(mentions.confidence, EXCLUDED.confidence)",
            (aid, eid, count, source, confidence),
        )

    def replace_ner_mentions(self, aid, counts) -> None:
        with self.conn.transaction():
            self.conn.execute("DELETE FROM mentions WHERE article_id = %s AND source = 'ner'", (aid,))
            for (name, type_), n in counts.items():
                self._upsert_mention(aid, self.resolve_entity(name, type_), min(n, 32767), "ner", 0.6)

    def clear_mentions(self, aid) -> None:
        self.conn.execute("DELETE FROM mentions WHERE article_id = %s", (aid,))

    def add_llm_mentions(self, aid, items) -> None:
        with self.conn.transaction():
            for name, type_ in items:
                if name and name.strip():
                    self._upsert_mention(aid, self.resolve_entity(name.strip(), type_), 1, "llm", 0.9)

    def set_article_status(self, aid, status: str) -> None:
        self.conn.execute("UPDATE articles SET status = %s, updated_at = now() WHERE id = %s", (status, aid))

    def set_ai_status(self, aid, status: str) -> None:
        # Bài đã có kết quả AI → đưa về 'enriched' để bước liên kết tính lại với thực thể mới.
        self.conn.execute(
            "UPDATE articles SET ai_status = %s,"
            " status = CASE WHEN %s = 'done' AND status = 'linked' THEN 'enriched' ELSE status END WHERE id = %s",
            (status, status, aid),
        )

    def pending_entities(self, limit: int) -> list[dict]:
        return self._all(
            "SELECT id, name, type FROM entities WHERE canonical_status = 'pending'"
            " AND type IN ('PERSON', 'ORG', 'LOC') ORDER BY id LIMIT %s",
            (limit,),
        )

    def _merge_entity(self, src_id: int, dst_id: int) -> None:
        """Chuyển mọi mention và bí danh của src sang dst rồi xóa src (gọi trong một transaction)."""
        self.conn.execute(
            "INSERT INTO mentions(article_id, entity_id, count, source, confidence)"
            " SELECT article_id, %s, count, source, confidence FROM mentions WHERE entity_id = %s"
            " ON CONFLICT (article_id, entity_id) DO UPDATE SET count = mentions.count + EXCLUDED.count,"
            " confidence = greatest(mentions.confidence, EXCLUDED.confidence)",
            (dst_id, src_id),
        )
        self.conn.execute("DELETE FROM mentions WHERE entity_id = %s", (src_id,))
        self.conn.execute("UPDATE entity_aliases SET entity_id = %s WHERE entity_id = %s", (dst_id, src_id))
        self.conn.execute("DELETE FROM entities WHERE id = %s", (src_id,))

    def merge_duplicate_names(self) -> int:
        """Gộp các thực thể trùng tên khác loại (vd. "Nga"/PERSON và "Nga"/LOC) vào bản được nhiều bài nhắc nhất."""
        groups = self._all(
            "SELECT e.name, array_agg(e.id ORDER BY (SELECT count(*) FROM mentions m WHERE m.entity_id = e.id) DESC, e.id)"
            " AS ids FROM entities e GROUP BY e.name HAVING count(*) > 1"
        )
        with self.conn.transaction():
            for g in groups:
                keep, *rest = g["ids"]
                for src in rest:
                    self._merge_entity(src, keep)
        return len(groups)

    def apply_canonical(self, entity_id: int, name: str, type_: str) -> int:
        with self.conn.transaction():
            # Tìm theo bí danh trước (bất kể loại), rồi mới theo cặp tên + loại: tránh tạo "Nga"/PERSON
            # bên cạnh "Nga"/LOC đã có.
            target = self._one("SELECT entity_id AS id FROM entity_aliases WHERE alias_norm = %s", (alias_norm(name),)) \
                or self._one("SELECT id FROM entities WHERE name = %s AND type = %s", (name, type_))
            if target and target["id"] != entity_id:
                final = target["id"]
                self._merge_entity(entity_id, final)
                self.conn.execute("UPDATE entities SET canonical_status = 'done' WHERE id = %s", (final,))
            else:
                final = entity_id
                self.conn.execute("UPDATE entities SET name = %s, type = %s, canonical_status = 'done' WHERE id = %s",
                                  (name, type_, entity_id))
            self.conn.execute(
                "INSERT INTO entity_aliases(alias_norm, entity_id) VALUES (%s, %s)"
                " ON CONFLICT (alias_norm) DO UPDATE SET entity_id = EXCLUDED.entity_id",
                (alias_norm(name), final),
            )
        return final

    def mark_entities_done(self, ids) -> None:
        self.conn.execute("UPDATE entities SET canonical_status = 'done' WHERE id = ANY(%s)", (list(ids),))

    def ai_calls_today(self, day) -> int:
        row = self._one("SELECT calls FROM ai_calls_daily WHERE day = %s", (day,))
        return row["calls"] if row else 0

    def add_ai_call(self, day) -> None:
        self.conn.execute("INSERT INTO ai_calls_daily(day, calls) VALUES (%s, 1)"
                          " ON CONFLICT (day) DO UPDATE SET calls = ai_calls_daily.calls + 1", (day,))

    def articles_for_ai(self, limit: int) -> list[dict]:
        rows = self._all(
            "SELECT id, title, body, embedding::text AS embedding FROM articles"
            " WHERE status IN ('enriched', 'linked') AND ai_status IN ('none', 'queued')"
            " AND duplicate_of IS NULL AND embedding IS NOT NULL ORDER BY published_at DESC LIMIT %s",
            (limit,),
        )
        return [{**r, "embedding": parse_pgvector(r["embedding"])} for r in rows]

    def keywords_missing_embedding(self) -> list[dict]:
        return self._all("SELECT id, term FROM keywords WHERE active AND depth = 0 AND embedding IS NULL ORDER BY id")

    def set_keyword_embedding(self, kid, vec) -> None:
        self.conn.execute("UPDATE keywords SET embedding = %s::vector WHERE id = %s", (to_pgvector(vec), kid))

    def seed_embeddings(self) -> list[list[float]]:
        rows = self._all("SELECT embedding::text AS e FROM keywords WHERE active AND depth = 0 AND embedding IS NOT NULL")
        return [parse_pgvector(r["e"]) for r in rows]

    def articles_to_link(self, limit: int) -> list[dict]:
        return self._all("SELECT id, duplicate_of FROM articles WHERE status = 'enriched'"
                         " ORDER BY published_at, created_at LIMIT %s", (limit,))

    def semantic_neighbors(self, aid, top_k: int) -> dict:
        rows = self._all(
            "SELECT b.id, 1 - (b.embedding <=> a.embedding) AS cos FROM articles a,"
            " LATERAL (SELECT id, embedding FROM articles b WHERE b.id <> a.id AND b.duplicate_of IS NULL"
            "          AND b.embedding IS NOT NULL ORDER BY b.embedding <=> a.embedding LIMIT %s) b"
            " WHERE a.id = %s",
            (top_k, aid),
        )
        return {r["id"]: float(r["cos"]) for r in rows}

    def entity_neighbors(self, aid, limit: int = 50) -> list:
        rows = self._all(
            "SELECT m2.article_id AS id, count(*) AS shared FROM mentions m1"
            " JOIN mentions m2 ON m2.entity_id = m1.entity_id AND m2.article_id <> m1.article_id"
            " JOIN articles b ON b.id = m2.article_id AND b.duplicate_of IS NULL"
            " WHERE m1.article_id = %s GROUP BY m2.article_id ORDER BY shared DESC, m2.article_id LIMIT %s",
            (aid, limit),
        )
        return [r["id"] for r in rows]

    def entity_weights(self, ids) -> dict:
        ids = list(ids)
        n = self._one("SELECT count(*) AS n FROM articles WHERE duplicate_of IS NULL")["n"]
        rows = self._all(
            "WITH df AS ("
            "  SELECT m.entity_id, count(DISTINCT m.article_id) AS df FROM mentions m"
            "  JOIN articles a ON a.id = m.article_id AND a.duplicate_of IS NULL"
            "  WHERE m.entity_id IN (SELECT entity_id FROM mentions WHERE article_id = ANY(%s))"
            "  GROUP BY m.entity_id)"
            " SELECT m.article_id, m.entity_id, df.df FROM mentions m JOIN df USING (entity_id)"
            " WHERE m.article_id = ANY(%s)",
            (ids, ids),
        )
        out: dict = {}
        for r in rows:
            out.setdefault(r["article_id"], {})[r["entity_id"]] = idf(n, r["df"])
        return out

    def replace_article_links(self, aid, links) -> None:
        with self.conn.transaction():
            self.conn.execute("DELETE FROM article_links WHERE a_id = %s OR b_id = %s", (aid, aid))
            for l in links:
                a, b = (aid, l.other_id) if aid < l.other_id else (l.other_id, aid)
                self.conn.execute(
                    "INSERT INTO article_links(a_id, b_id, entity_score, semantic_score, strength)"
                    " VALUES (%s, %s, %s, %s, %s) ON CONFLICT (a_id, b_id) DO UPDATE SET"
                    " entity_score = EXCLUDED.entity_score, semantic_score = EXCLUDED.semantic_score,"
                    " strength = EXCLUDED.strength",
                    (a, b, l.entity_score, l.semantic_score, l.strength),
                )

    def refresh_graph_views(self) -> None:
        for view in ("entity_links", "hotness", "search_hotness"):
            self.conn.execute(f"REFRESH MATERIALIZED VIEW {view}")

    def expansion_candidates(self, limit: int = 200) -> list[dict]:
        # n_roots: số từ khóa gốc (độ sâu 0, lần ngược tối đa 2 bậc) khác nhau mà thực thể xuất hiện cùng
        return self._all(
            "WITH roots AS ("
            "  SELECT m.entity_id, count(DISTINCT coalesce(gp.id, p.id, kk.id)) AS n_roots FROM mentions m"
            "  JOIN articles a ON a.id = m.article_id AND a.duplicate_of IS NULL"
            "  JOIN raw_articles r ON r.id = a.raw_id"
            "  JOIN keywords kk ON kk.id = r.keyword_id"
            "  LEFT JOIN keywords p ON p.id = kk.parent_id"
            "  LEFT JOIN keywords gp ON gp.id = p.parent_id"
            "  GROUP BY m.entity_id)"
            " SELECT e.id AS entity_id, e.name, h.score, k.id AS keyword_id, k.depth AS keyword_depth, ro.n_roots"
            " FROM hotness h"
            " JOIN roots ro ON ro.entity_id = h.entity_id"
            " JOIN entities e ON e.id = h.entity_id"
            " JOIN mentions m ON m.entity_id = e.id"
            " JOIN articles a ON a.id = m.article_id AND a.duplicate_of IS NULL"
            " JOIN raw_articles r ON r.id = a.raw_id"
            " JOIN keywords k ON k.id = r.keyword_id AND k.active"
            " WHERE h.time_window = '24h'"
            " GROUP BY e.id, e.name, h.score, k.id, k.depth, ro.n_roots"
            " ORDER BY h.score DESC, e.id, k.depth LIMIT %s",
            (limit,),
        )

    def keyword_terms(self) -> set[str]:
        return {r["term"] for r in self._all("SELECT term FROM keywords")}

    def auto_created_on(self, day) -> int:
        return self._one("SELECT count(*) AS n FROM keywords WHERE origin = 'auto'"
                         " AND created_at >= %s::date AND created_at < %s::date + 1", (day, day))["n"]

    def add_auto_keyword(self, term: str, parent_id: int, depth: int) -> bool:
        row = self._one("INSERT INTO keywords(term, depth, parent_id, origin) VALUES (%s, %s, %s, 'auto')"
                        " ON CONFLICT (term) DO NOTHING RETURNING id", (term, depth, parent_id))
        return row is not None

    def apply_auto_lifecycle(self, now, inactive_days: int) -> None:
        self.conn.execute(
            "UPDATE keywords SET active = false WHERE origin = 'auto' AND active"
            " AND coalesce(last_new_article_at, created_at) < %s - make_interval(days => %s)",
            (now, inactive_days),
        )
        for _ in range(2):  # độ sâu tối đa 2: lan truyền hai lần
            self.conn.execute(
                "UPDATE keywords k SET active = false FROM keywords p"
                " WHERE k.origin = 'auto' AND k.active AND k.parent_id = p.id AND NOT p.active"
            )

    def deactivate_keywords(self, ids) -> None:
        self.conn.execute("UPDATE keywords SET active = false WHERE id = ANY(%s)", (list(ids),))

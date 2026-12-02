from collections import Counter
from datetime import datetime, timedelta, timezone

import pytest

from trinhsat.cleaning.pipeline import CleanArticle
from trinhsat.db import Db
from trinhsat.feeds import NewsItem
from trinhsat.graph import LinkCandidate

pytestmark = pytest.mark.db
NOW = datetime.now(timezone.utc)


def vec(*head):
    v = [0.0] * 1024
    for i, x in enumerate(head):
        v[i] = x
    return v


def make_articles(db, n):
    k = db.upsert_trend("vàng", 500, NOW)
    for i in range(n):
        db.insert_raw_news(k, NewsItem(f"g{i}", "t", f"https://news.google.com/{i}", None, None, None, None))
    ids = []
    for i, r in enumerate(db.pending_raw(100)):
        db.save_fetch(r["id"], status="ok")
        art = CleanArticle(url=f"https://s{i}.vn/a", url_is_google=False, title=f"T{i}", body=f"nội dung {i} " * 40,
                           description="", source_domain=f"s{i}.vn", source_name=f"S{i}", author=None,
                           image_url=None, published_at=NOW - timedelta(hours=n - i), content_hash=f"h{i}",
                           has_fulltext=True)
        db.save_article(r["id"], art)
    for row in db.articles_to_enrich(100):
        ids.append(row["id"])
    return k, ids


def test_embedding_and_near_duplicate(pg):
    db = Db(pg)
    _, (a, b, c) = make_articles(db, 3)
    db.set_embedding(a, vec(1.0))
    db.set_embedding(b, vec(0.0, 1.0))
    near = db.nearest_original(c, vec(1.0), NOW, 7)
    assert near[0] == a and near[1] == pytest.approx(1.0)
    db.set_near_duplicate(c, a, near[1])
    assert pg.execute("SELECT duplicate_of FROM articles WHERE id=%s", (c,)).fetchone()["duplicate_of"] == a


def test_entities_mentions_and_canonical_merge(pg):
    db = Db(pg)
    _, (a, b) = make_articles(db, 2)
    db.replace_ner_mentions(a, Counter({("TPHCM", "LOC"): 2, ("VinFast", "ORG"): 1}))
    db.replace_ner_mentions(b, Counter({("Thành phố Hồ Chí Minh", "LOC"): 1}))
    pending = {p["name"]: p["id"] for p in db.pending_entities(10)}
    assert set(pending) == {"TPHCM", "VinFast", "Thành phố Hồ Chí Minh"}
    final = db.apply_canonical(pending["TPHCM"], "Thành phố Hồ Chí Minh", "LOC")
    assert final == pending["Thành phố Hồ Chí Minh"]
    db.mark_entities_done(list(pending.values()))
    assert db.pending_entities(10) == []
    assert db.resolve_entity("TP.HCM", "LOC") == final
    m = pg.execute("SELECT article_id, count FROM mentions WHERE entity_id=%s ORDER BY count", (final,)).fetchall()
    assert [r["count"] for r in m] == [1, 2]
    db.add_llm_mentions(a, [("Giá vàng", "TOPIC"), ("VinFast", "ORG")])
    rows = pg.execute("SELECT e.name, m.source FROM mentions m JOIN entities e ON e.id=m.entity_id"
                      " WHERE m.article_id=%s ORDER BY e.name", (a,)).fetchall()
    assert [(r["name"], r["source"]) for r in rows] == [("Giá vàng", "llm"), ("Thành phố Hồ Chí Minh", "ner"),
                                                         ("VinFast", "llm")]


def test_links_weights_and_views(pg):
    db = Db(pg)
    k, (a, b, c) = make_articles(db, 3)
    for aid, v in ((a, vec(1.0)), (b, vec(0.9, 0.1)), (c, vec(0.0, 1.0))):
        db.set_embedding(aid, v)
    for aid in (a, b):
        db.replace_ner_mentions(aid, Counter({("SJC", "ORG"): 1, ("Hà Nội", "LOC"): 1}))
    db.replace_ner_mentions(c, Counter({("Chợ Rẫy", "LOC"): 1}))
    sem = db.semantic_neighbors(a, 10)
    assert sem[b] > 0.99 and sem[c] < 0.01
    assert db.entity_neighbors(a) == [b]
    w = db.entity_weights([a, b])
    assert set(w[a]) == set(w[b]) and len(w[a]) == 2
    db.replace_article_links(a, [LinkCandidate(b, 0.0, sem[b])])
    db.replace_article_links(b, [LinkCandidate(a, 0.1, sem[b])])
    rows = pg.execute("SELECT a_id, b_id, entity_score FROM article_links").fetchall()
    assert len(rows) == 1 and rows[0]["entity_score"] == pytest.approx(0.1)
    db.refresh_graph_views()
    hot = pg.execute("SELECT e.name, h.n_articles, h.n_sources, h.score_norm FROM hotness h"
                     " JOIN entities e ON e.id=h.entity_id WHERE time_window='24h' ORDER BY e.name").fetchall()
    assert [(r["name"], r["n_articles"], r["n_sources"]) for r in hot] == [("Chợ Rẫy", 1, 1), ("Hà Nội", 2, 2), ("SJC", 2, 2)]
    assert max(r["score_norm"] for r in hot) == pytest.approx(1.0)
    assert pg.execute("SELECT co_articles FROM entity_links").fetchone()["co_articles"] == 2
    sh = pg.execute("SELECT max_traffic, score_norm FROM search_hotness WHERE keyword_id=%s AND time_window='24h'",
                    (k,)).fetchone()
    assert sh["max_traffic"] == 500 and sh["score_norm"] == pytest.approx(1.0)


def test_ai_bookkeeping_and_keywords(pg):
    db = Db(pg)
    k, (a,) = make_articles(db, 1)
    day = NOW.date()
    assert db.ai_calls_today(day) == 0
    db.add_ai_call(day)
    db.add_ai_call(day)
    assert db.ai_calls_today(day) == 2
    db.set_embedding(a, vec(1.0))
    db.set_article_status(a, "enriched")
    assert [r["id"] for r in db.articles_for_ai(10)] == [a]
    db.set_ai_status(a, "done")
    assert db.articles_for_ai(10) == []
    assert db.keywords_missing_embedding() == [{"id": k, "term": "vàng"}]
    db.set_keyword_embedding(k, vec(1.0))
    assert db.seed_embeddings()[0][0] == pytest.approx(1.0)
    db.replace_ner_mentions(a, Counter({("SJC", "ORG"): 1}))
    db.refresh_graph_views()
    cands = db.expansion_candidates()
    assert cands[0]["name"] == "SJC" and cands[0]["keyword_id"] == k and cands[0]["keyword_depth"] == 0
    assert db.add_auto_keyword("sjc", k, 1) is True
    assert db.add_auto_keyword("sjc", k, 1) is False
    assert db.auto_created_on(day) == 1
    assert "sjc" in db.keyword_terms()
    db.deactivate_keywords([k])
    db.apply_auto_lifecycle(NOW, 7)
    assert pg.execute("SELECT active FROM keywords WHERE term='sjc'").fetchone()["active"] is False


def test_canonical_merges_by_alias_across_types(pg):
    # Lỗi gặp khi chạy thật: "Phía Nga" được AI chuẩn hóa thành "Nga"/PERSON trong khi đã có "Nga"/LOC
    # → hai thực thể "Nga". Phải gộp vào thực thể đang giữ bí danh "nga".
    db = Db(pg)
    _, (a, b) = make_articles(db, 2)
    db.replace_ner_mentions(a, Counter({("Nga", "LOC"): 2}))
    db.replace_ner_mentions(b, Counter({("Phía Nga", "LOC"): 1}))
    ids = {p["name"]: p["id"] for p in db.pending_entities(10)}
    final = db.apply_canonical(ids["Phía Nga"], "Nga", "PERSON")
    assert final == ids["Nga"]
    rows = pg.execute("SELECT name, type FROM entities WHERE name = 'Nga'").fetchall()
    assert rows == [{"name": "Nga", "type": "LOC"}]
    assert db.resolve_entity("Phía Nga", "LOC") == final
    assert pg.execute("SELECT count(*) AS n FROM mentions WHERE entity_id = %s", (final,)).fetchone()["n"] == 2


def test_merge_duplicate_names(pg):
    db = Db(pg)
    _, (a, b) = make_articles(db, 2)
    pg.execute("INSERT INTO entities(name, type, canonical_status) VALUES ('Nga', 'PERSON', 'done'), ('Nga', 'LOC', 'pending')")
    e = {r["type"]: r["id"] for r in pg.execute("SELECT id, type FROM entities WHERE name = 'Nga'").fetchall()}
    for aid in (a, b):
        pg.execute("INSERT INTO mentions(article_id, entity_id, count, source, confidence) VALUES (%s, %s, 1, 'ner', 0.6)",
                   (aid, e["LOC"]))
    pg.execute("INSERT INTO mentions(article_id, entity_id, count, source, confidence) VALUES (%s, %s, 1, 'llm', 0.9)",
               (a, e["PERSON"]))
    assert db.merge_duplicate_names() == 1
    rows = pg.execute("SELECT id, type FROM entities WHERE name = 'Nga'").fetchall()
    assert rows == [{"id": e["LOC"], "type": "LOC"}]  # giữ thực thể có nhiều bài nhắc hơn
    # gộp không phải là chuẩn hóa: bản được giữ vẫn chờ AI kiểm tra tên và loại
    assert pg.execute("SELECT canonical_status FROM entities WHERE id = %s", (e["LOC"],)).fetchone()["canonical_status"] == "pending"
    m = pg.execute("SELECT article_id, count FROM mentions WHERE entity_id = %s ORDER BY count", (e["LOC"],)).fetchall()
    assert [r["count"] for r in m] == [1, 2]


def test_expansion_candidates_count_roots(pg):
    db = Db(pg)
    k1, (a,) = make_articles(db, 1)
    k2 = db.upsert_trend("bóng đá", None, NOW)
    db.insert_raw_news(k2, NewsItem("g-x", "t", "https://news.google.com/x", None, None, None, None))
    rid = next(r["id"] for r in db.pending_raw(10) if r["google_url"] == "https://news.google.com/x")
    db.save_fetch(rid, status="ok")
    db.save_article(rid, CleanArticle(url="https://x.vn/a", url_is_google=False, title="X", body="nội dung x " * 40,
                                      description="", source_domain="x.vn", source_name="X", author=None, image_url=None,
                                      published_at=NOW - timedelta(hours=1), content_hash="hx", has_fulltext=True))
    b = next(r["id"] for r in db.articles_to_enrich(10) if r["id"] != a)
    db.add_auto_keyword("sjc", k1, 1)
    db.replace_ner_mentions(a, Counter({("Hà Nội", "LOC"): 1, ("SJC", "ORG"): 1}))
    db.replace_ner_mentions(b, Counter({("Hà Nội", "LOC"): 1}))
    db.refresh_graph_views()
    roots = {c["name"]: c["n_roots"] for c in db.expansion_candidates()}
    assert roots == {"Hà Nội": 2, "SJC": 1}

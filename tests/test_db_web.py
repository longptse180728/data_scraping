from collections import Counter
from datetime import datetime, timedelta, timezone

import psycopg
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


def build(pg):
    db = Db(pg)
    k = db.upsert_trend("vàng", 500, NOW)
    for i in range(3):
        db.insert_raw_news(k, NewsItem(f"g{i}", "t", f"https://news.google.com/{i}", None, None, None, None))
    for i, r in enumerate(db.pending_raw(10)):
        db.save_fetch(r["id"], status="ok")
        db.save_article(r["id"], CleanArticle(
            url=f"https://s{i}.vn/a", url_is_google=False, title=f"Bài {i}", body=f"nội dung {i} " * 40,
            description="", source_domain=f"s{i}.vn", source_name=f"S{i}", author=None, image_url=None,
            published_at=NOW - timedelta(hours=1 + i), content_hash=f"h{i}", has_fulltext=True))
    a, b, c = [r["id"] for r in db.articles_to_enrich(10)]
    for aid, v in ((a, vec(1.0)), (b, vec(0.9, 0.1)), (c, vec(0.0, 1.0))):
        db.set_embedding(aid, v)
    for aid in (a, b):
        db.replace_ner_mentions(aid, Counter({("SJC", "ORG"): 1, ("Hà Nội", "LOC"): 1}))
    db.replace_ner_mentions(c, Counter({("Chợ Rẫy", "LOC"): 1}))
    db.replace_article_links(a, [LinkCandidate(b, 0.5, 0.99)])
    db.add_auto_keyword("sjc", k, 1)
    db.refresh_graph_views()
    rid = db.start_run(NOW)
    db.finish_run(rid, "ok", {"news_new": 3}, [], 1)
    return db, k, (a, b, c)


def rpc(pg, sql, *params):
    return pg.execute(sql, params).fetchone()["r"]


def test_graph_entities_and_filters(pg):
    build(pg)
    g = rpc(pg, "SELECT graph_entities('24h', 500, NULL) AS r")
    assert {n["label"] for n in g["nodes"]} == {"SJC", "Hà Nội", "Chợ Rẫy"}
    assert len(g["edges"]) == 1 and g["edges"][0]["weight"] == 2
    assert max(n["hot"] for n in g["nodes"]) == pytest.approx(1.0)
    only_loc = rpc(pg, "SELECT graph_entities('24h', 500, ARRAY['LOC']) AS r")
    assert {n["label"] for n in only_loc["nodes"]} == {"Hà Nội", "Chợ Rẫy"}
    assert len(rpc(pg, "SELECT graph_entities('24h', 1, NULL) AS r")["nodes"]) == 1


def test_graph_articles_and_details(pg):
    _, k, (a, b, c) = build(pg)
    g = rpc(pg, "SELECT graph_articles('24h', 500) AS r")
    deg = {n["id"]: n["degree"] for n in g["nodes"]}
    assert deg == {str(a): 1, str(b): 1, str(c): 0}
    assert len(g["edges"]) == 1
    sjc = next(n["id"] for n in rpc(pg, "SELECT graph_entities() AS r")["nodes"] if n["label"] == "SJC")
    d = rpc(pg, "SELECT entity_detail(%s, '24h') AS r", sjc)
    assert d["entity"]["name"] == "SJC" and d["hot"]["n_articles"] == 2 and len(d["articles"]) == 2
    ad = rpc(pg, "SELECT article_detail(%s) AS r", a)
    assert ad["article"]["title"] == "Bài 2"  # articles_to_enrich sắp theo published_at tăng dần: Bài 2 cũ nhất
    assert {e["name"] for e in ad["entities"]} == {"SJC", "Hà Nội"}
    assert [r["title"] for r in ad["related"]] == ["Bài 1"]


def test_trends_highlight_status(pg):
    _, k, (a, b, c) = build(pg)
    t = rpc(pg, "SELECT trend_list() AS r")
    assert [(x["term"], x["traffic"], x["n_articles"]) for x in t] == [("vàng", 500, 3)]
    h = rpc(pg, "SELECT keyword_highlight(%s) AS r", k)
    assert set(h["articles"]) == {str(a), str(b), str(c)} and len(h["entities"]) == 3
    s = rpc(pg, "SELECT run_status() AS r")
    assert s["last"]["status"] == "ok" and s["alerts"] == []


def test_anon_can_only_call_rpc(pg):
    build(pg)
    if not pg.execute("SELECT 1 FROM pg_roles WHERE rolname = 'anon'").fetchone():
        pytest.skip("không có vai trò anon (không phải Supabase)")
    schema = pg.execute("SELECT current_schema() AS s").fetchone()["s"]
    pg.execute(f'GRANT USAGE ON SCHEMA "{schema}" TO anon')
    with pg.transaction():
        pg.execute("SET LOCAL ROLE anon")
        assert len(pg.execute("SELECT graph_entities() AS r").fetchone()["r"]["nodes"]) == 3
    for table in ("articles", "hotness", "keywords"):
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            with pg.transaction():
                pg.execute("SET LOCAL ROLE anon")
                pg.execute(f"SELECT * FROM {table} LIMIT 1")

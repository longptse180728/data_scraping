# Kế hoạch 4/4 — Bản đồ sigma.js & Heatmap (Implementation Plan)

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Trang web tĩnh hiển thị sơ đồ tri thức bằng sigma.js, tô heatmap theo độ nóng báo chí / tìm kiếm, có danh sách từ khóa hot, bộ lọc, bảng chi tiết và trạng thái lượt chạy.

**Architecture:** Trang web chỉ gọi **các hàm RPC chỉ đọc** của Supabase (`SECURITY DEFINER`, cấp `EXECUTE` cho `anon`); mọi bảng và materialized view vẫn đóng với `anon`. JavaScript chia thành module thuần (`graph.js`, `format.js`, `api.js` — test bằng `node --test`) và `app.js` (gắn sigma.js vào DOM).

**Tech Stack:** Postgres/Supabase RPC (PostgREST), sigma.js **3.0.2**, graphology **0.26.0**, graphology-layout-forceatlas2 **0.10.1** (ES module từ jsDelivr), Node 24 (`node --test`), Python `http.server` để chạy cục bộ.

**Spec:** `docs/superpowers/specs/2026-12-02-trinh-sat-design.md` (mục 6 — quyền truy cập, mục 13)

**Phụ thuộc:** Kế hoạch 1–3 đã xong (có `hotness`, `search_hotness`, `entity_links`, `article_links`).

## Global Constraints

- Windows 11, PowerShell, thư mục gốc `C:\Users\LENOVO\Desktop\Trinh Sát`.
- `anon` **không** được đọc trực tiếp bảng/view nào; chỉ `EXECUTE` 7 hàm RPC trong `004_web.sql`.
- Mỗi chế độ hiển thị tối đa **500** nút; khung thời gian `24h` / `7d` / `30d`.
- Màu heatmap tuần tự (vàng nhạt → đỏ sẫm); nút không có dữ liệu lớp đang chọn dùng màu trung tính `#b8b8b8`.
- Mọi chuỗi từ dữ liệu đưa vào HTML phải qua `escapeHtml`; link bài báo mở tab mới với `rel="noopener noreferrer"`.
- Phiên bản thư viện CDN ghi cố định như trên.
- **Khóa:** `web/config.js` chứa URL dự án và anon/publishable key — **dừng lại hỏi người dùng** ở Task 3. File này đã nằm trong `.gitignore`.
- Mỗi commit kết thúc bằng dòng `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`.

---

## Cấu trúc file

| File | Trách nhiệm |
|---|---|
| `sql/migrations/004_web.sql` | 7 hàm RPC + quyền |
| `tests/test_db_web.py` | Test RPC và quyền `anon` |
| `web/format.js` | `escapeHtml`, `formatTraffic`, `formatTime` |
| `web/graph.js` | `heatColor`, `nodeSize`, `normalizeArticles`, `buildGraph` |
| `web/api.js` | `makeApi(url, key, fetchImpl)` gọi RPC |
| `web/tests/*.test.mjs` | Test `node --test` cho 3 module trên |
| `web/config.example.js` | Mẫu cấu hình (commit) |
| `web/config.js` | Cấu hình thật (không commit) |
| `web/index.html`, `web/style.css`, `web/app.js` | Giao diện |

---

### Task 1: Hàm RPC chỉ đọc cho trang web

**Files:**
- Create: `sql/migrations/004_web.sql`
- Test: `tests/test_db_web.py`

**Interfaces:**
- Produces (gọi qua `POST /rest/v1/rpc/<tên>`; đều trả `jsonb`):
  - `graph_entities(p_window text = '24h', p_limit int = 500, p_types text[] = NULL)` → `{nodes: [{id, label, type, n_articles, n_sources, hot, search, traffic}], edges: [{source, target, weight}]}`
  - `graph_articles(p_window text = '24h', p_limit int = 500)` → `{nodes: [{id, label, source, published_at, degree}], edges: [{source, target, weight}]}`
  - `entity_detail(p_entity_id bigint, p_window text = '24h')` → `{entity, hot, articles: [...]}`
  - `article_detail(p_article_id uuid)` → `{article, entities: [...], related: [...]}`
  - `trend_list()` → `[{id, term, origin, pinned, traffic, n_articles}]`
  - `keyword_highlight(p_keyword_id bigint)` → `{articles: [uuid], entities: [bigint]}`
  - `run_status()` → `{last: {...} | null, alerts: [text]}`

- [ ] **Step 1: Viết migration**

`sql/migrations/004_web.sql`:
```sql
CREATE FUNCTION graph_entities(p_window text DEFAULT '24h', p_limit int DEFAULT 500, p_types text[] DEFAULT NULL)
RETURNS jsonb LANGUAGE sql STABLE SECURITY DEFINER SET search_path FROM CURRENT AS $$
  WITH top AS (
    SELECT e.id, e.name, e.type, h.n_articles, h.n_sources, h.score, h.score_norm,
           sh.search_norm, sh.max_traffic
    FROM hotness h
    JOIN entities e ON e.id = h.entity_id
    LEFT JOIN LATERAL (
      SELECT max(s.score_norm) AS search_norm, max(s.max_traffic) AS max_traffic
      FROM search_hotness s WHERE s.entity_id = e.id AND s.time_window = p_window
    ) sh ON true
    WHERE h.time_window = p_window AND (p_types IS NULL OR e.type = ANY (p_types))
    ORDER BY h.score DESC, e.id
    LIMIT least(greatest(p_limit, 1), 2000)
  )
  SELECT jsonb_build_object(
    'nodes', coalesce((SELECT jsonb_agg(jsonb_build_object(
               'id', id, 'label', name, 'type', type, 'n_articles', n_articles, 'n_sources', n_sources,
               'hot', score_norm, 'search', search_norm, 'traffic', max_traffic) ORDER BY score DESC) FROM top), '[]'::jsonb),
    'edges', coalesce((SELECT jsonb_agg(jsonb_build_object('source', l.a_id, 'target', l.b_id, 'weight', l.co_articles))
               FROM entity_links l
               WHERE l.a_id IN (SELECT id FROM top) AND l.b_id IN (SELECT id FROM top)), '[]'::jsonb)
  )
$$;

CREATE FUNCTION graph_articles(p_window text DEFAULT '24h', p_limit int DEFAULT 500)
RETURNS jsonb LANGUAGE sql STABLE SECURITY DEFINER SET search_path FROM CURRENT AS $$
  WITH top AS (
    SELECT a.id, a.title, a.source_name, a.published_at FROM articles a
    WHERE a.duplicate_of IS NULL
      AND a.published_at >= now() - CASE p_window WHEN '24h' THEN interval '24 hours'
                                                  WHEN '7d' THEN interval '7 days'
                                                  ELSE interval '30 days' END
    ORDER BY a.published_at DESC
    LIMIT least(greatest(p_limit, 1), 2000)
  ),
  e AS (
    SELECT l.a_id, l.b_id, l.strength FROM article_links l
    WHERE l.a_id IN (SELECT id FROM top) AND l.b_id IN (SELECT id FROM top)
  ),
  deg AS (
    SELECT id, count(*) AS d FROM (SELECT a_id AS id FROM e UNION ALL SELECT b_id FROM e) z GROUP BY id
  )
  SELECT jsonb_build_object(
    'nodes', coalesce((SELECT jsonb_agg(jsonb_build_object('id', t.id, 'label', t.title, 'source', t.source_name,
               'published_at', t.published_at, 'degree', coalesce(deg.d, 0)))
               FROM top t LEFT JOIN deg ON deg.id = t.id), '[]'::jsonb),
    'edges', coalesce((SELECT jsonb_agg(jsonb_build_object('source', a_id, 'target', b_id, 'weight', strength)) FROM e),
               '[]'::jsonb)
  )
$$;

CREATE FUNCTION entity_detail(p_entity_id bigint, p_window text DEFAULT '24h')
RETURNS jsonb LANGUAGE sql STABLE SECURITY DEFINER SET search_path FROM CURRENT AS $$
  SELECT jsonb_build_object(
    'entity', (SELECT jsonb_build_object('id', e.id, 'name', e.name, 'type', e.type) FROM entities e WHERE e.id = p_entity_id),
    'hot', (SELECT jsonb_build_object('n_articles', n_articles, 'n_sources', n_sources, 'score_norm', score_norm)
            FROM hotness WHERE entity_id = p_entity_id AND time_window = p_window),
    'articles', coalesce((SELECT jsonb_agg(x) FROM (
                  SELECT a.id, a.title, a.url, a.source_name, a.published_at
                  FROM mentions m JOIN articles a ON a.id = m.article_id AND a.duplicate_of IS NULL
                  WHERE m.entity_id = p_entity_id ORDER BY a.published_at DESC LIMIT 30) x), '[]'::jsonb)
  )
$$;

CREATE FUNCTION article_detail(p_article_id uuid)
RETURNS jsonb LANGUAGE sql STABLE SECURITY DEFINER SET search_path FROM CURRENT AS $$
  SELECT jsonb_build_object(
    'article', (SELECT jsonb_build_object('id', id, 'title', title, 'url', url, 'source_name', source_name,
                                          'published_at', published_at, 'has_fulltext', has_fulltext)
                FROM articles WHERE id = p_article_id),
    'entities', coalesce((SELECT jsonb_agg(x) FROM (
                  SELECT e.id, e.name, e.type FROM mentions m JOIN entities e ON e.id = m.entity_id
                  WHERE m.article_id = p_article_id ORDER BY m.count DESC, e.name LIMIT 30) x), '[]'::jsonb),
    'related', coalesce((SELECT jsonb_agg(x) FROM (
                  SELECT a.id, a.title, a.url, a.source_name, l.strength
                  FROM article_links l
                  JOIN articles a ON a.id = CASE WHEN l.a_id = p_article_id THEN l.b_id ELSE l.a_id END
                  WHERE l.a_id = p_article_id OR l.b_id = p_article_id
                  ORDER BY l.strength DESC LIMIT 15) x), '[]'::jsonb)
  )
$$;

CREATE FUNCTION trend_list()
RETURNS jsonb LANGUAGE sql STABLE SECURITY DEFINER SET search_path FROM CURRENT AS $$
  SELECT coalesce(jsonb_agg(to_jsonb(x) ORDER BY x.pinned DESC, x.traffic DESC NULLS LAST, x.term), '[]'::jsonb)
  FROM (
    SELECT k.id, k.term, k.origin, k.pinned_manual AS pinned,
           (SELECT s.approx_traffic FROM trend_snapshots s WHERE s.keyword_id = k.id ORDER BY s.seen_at DESC LIMIT 1) AS traffic,
           (SELECT count(*) FROM raw_articles r WHERE r.keyword_id = k.id) AS n_articles
    FROM keywords k WHERE k.active AND k.depth = 0
  ) x
$$;

CREATE FUNCTION keyword_highlight(p_keyword_id bigint)
RETURNS jsonb LANGUAGE sql STABLE SECURITY DEFINER SET search_path FROM CURRENT AS $$
  WITH RECURSIVE sub AS (
    SELECT id, 0 AS hops FROM keywords WHERE id = p_keyword_id
    UNION ALL
    SELECT k.id, sub.hops + 1 FROM keywords k JOIN sub ON k.parent_id = sub.id WHERE sub.hops < 5
  ),
  arts AS (
    SELECT a.id FROM articles a JOIN raw_articles r ON r.id = a.raw_id
    WHERE r.keyword_id IN (SELECT id FROM sub) AND a.duplicate_of IS NULL
  )
  SELECT jsonb_build_object(
    'articles', coalesce((SELECT jsonb_agg(id) FROM arts), '[]'::jsonb),
    'entities', coalesce((SELECT jsonb_agg(DISTINCT m.entity_id) FROM mentions m WHERE m.article_id IN (SELECT id FROM arts)),
                         '[]'::jsonb)
  )
$$;

CREATE FUNCTION run_status()
RETURNS jsonb LANGUAGE sql STABLE SECURITY DEFINER SET search_path FROM CURRENT AS $$
  SELECT jsonb_build_object(
    'last', (SELECT jsonb_build_object('id', id, 'started_at', started_at, 'finished_at', finished_at,
                                       'status', status, 'stats', stats, 'warnings', warnings)
             FROM runs ORDER BY id DESC LIMIT 1),
    'alerts', to_jsonb(array_remove(ARRAY[
      CASE WHEN (SELECT count(*) FROM (SELECT status FROM runs WHERE status <> 'running' ORDER BY id DESC LIMIT 3) r
                 WHERE r.status = 'failed') = 3 THEN 'three_failed' END,
      CASE WHEN NOT EXISTS (SELECT 1 FROM articles WHERE created_at >= now() - interval '24 hours') THEN 'no_new_24h' END,
      CASE WHEN EXISTS (SELECT 1 FROM runs WHERE status = 'blocked' AND started_at >= now() - interval '24 hours')
           THEN 'blocked_24h' END
    ], NULL))
  )
$$;

REVOKE ALL ON FUNCTION graph_entities(text, int, text[]), graph_articles(text, int), entity_detail(bigint, text),
  article_detail(uuid), trend_list(), keyword_highlight(bigint), run_status() FROM PUBLIC;
DO $$ BEGIN
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'anon') THEN
    GRANT EXECUTE ON FUNCTION graph_entities(text, int, text[]), graph_articles(text, int), entity_detail(bigint, text),
      article_detail(uuid), trend_list(), keyword_highlight(bigint), run_status() TO anon, authenticated;
  END IF;
END $$;
```

> `SET search_path FROM CURRENT` ghi lại `search_path` lúc chạy migration (`public, extensions` khi chạy `trinhsat.migrate`; schema tạm khi chạy test), nên hàm `SECURITY DEFINER` không bị đánh lừa bởi `search_path` của người gọi.

- [ ] **Step 2: Viết test thất bại**

`tests/test_db_web.py`:
```python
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
```

- [ ] **Step 3: Chạy test (fixture `pg` tự áp mọi migration, gồm `004_web.sql`)**

Để thấy test thất bại trước: tạm đổi tên `004_web.sql` thành `004_web.sql.off`, chạy lệnh dưới (Expected: FAIL với `UndefinedFunction: function graph_entities(...) does not exist`), rồi đổi tên lại.

Run: `.venv\Scripts\python -m pytest tests/test_db_web.py -v -m db`
Expected: 4 passed.

- [ ] **Step 4: Áp migration lên dự án chính**

Run: `.venv\Scripts\python -X utf8 -m trinhsat.migrate`
Expected: `applied 004_web.sql`, `done`.

- [ ] **Step 5: Commit**

```powershell
git add sql/migrations/004_web.sql tests/test_db_web.py
git commit -m "feat: hàm RPC chỉ đọc cho trang bản đồ"
```

---

### Task 2: Module JS thuần (màu heatmap, dựng đồ thị, gọi API)

**Files:**
- Create: `web/format.js`, `web/graph.js`, `web/api.js`, `web/package.json`
- Test: `web/tests/format.test.mjs`, `web/tests/graph.test.mjs`, `web/tests/api.test.mjs`

**Interfaces:**
- Produces:
  - `format.js`: `escapeHtml(s) -> string`; `formatTraffic(n) -> string`; `formatTime(iso, now = new Date()) -> string`.
  - `graph.js`: `HEAT_STOPS`; `NEUTRAL = "#b8b8b8"`; `clamp01(t) -> number`; `heatColor(t) -> "rgb(r,g,b)"`; `nodeSize(t) -> number`; `normalizeArticles(data) -> data` (thêm `hot`, `search: null`, `type: "ARTICLE"`); `buildGraph(Graph, data, {layer = "press", rand = Math.random}) -> Graph`.
  - `api.js`: `makeApi(url, key, fetchImpl = fetch)` → object có `entities(window, types)`, `articles(window)`, `entityDetail(id, window)`, `articleDetail(id)`, `trends()`, `highlight(keywordId)`, `status()`.

- [ ] **Step 1: Viết test thất bại**

`web/package.json`:
```json
{
  "name": "trinhsat-web",
  "private": true,
  "type": "module",
  "scripts": { "test": "node --test \"tests/*.test.mjs\"" }
}
```

`web/tests/format.test.mjs`:
```js
import test from "node:test";
import assert from "node:assert/strict";
import { escapeHtml, formatTime, formatTraffic } from "../format.js";

test("escapeHtml", () => {
  assert.equal(escapeHtml('<a href="x">Tôm & Cá\'s</a>'), "&lt;a href=&quot;x&quot;&gt;Tôm &amp; Cá&#39;s&lt;/a&gt;");
  assert.equal(escapeHtml(null), "");
});

test("formatTraffic", () => {
  assert.equal(formatTraffic(500), "500+");
  assert.equal(formatTraffic(2000), "2K+");
  assert.equal(formatTraffic(1500), "1.5K+");
  assert.equal(formatTraffic(2000000), "2M+");
  assert.equal(formatTraffic(null), "—");
});

test("formatTime", () => {
  const now = new Date("2026-12-02T10:00:00Z");
  assert.equal(formatTime("2026-12-02T09:30:00Z", now), "30 phút trước");
  assert.equal(formatTime("2026-12-02T07:00:00Z", now), "3 giờ trước");
  assert.equal(formatTime("2026-11-29T10:00:00Z", now), "3 ngày trước");
  assert.equal(formatTime(null, now), "");
});
```

`web/tests/graph.test.mjs`:
```js
import test from "node:test";
import assert from "node:assert/strict";
import { NEUTRAL, buildGraph, heatColor, nodeSize, normalizeArticles } from "../graph.js";

class FakeGraph {
  constructor() { this.nodes = new Map(); this.edges = new Map(); }
  addNode(k, a) { this.nodes.set(k, a); }
  hasNode(k) { return this.nodes.has(k); }
  addEdge(s, t, a) { this.edges.set(`${s}|${t}`, a); }
  hasEdge(s, t) { return this.edges.has(`${s}|${t}`) || this.edges.has(`${t}|${s}`); }
  get order() { return this.nodes.size; }
  get size() { return this.edges.size; }
}

test("heatColor", () => {
  assert.equal(heatColor(0), "rgb(255,245,204)");
  assert.equal(heatColor(1), "rgb(128,0,38)");
  assert.equal(heatColor(0.5), "rgb(247,119,54)");
  assert.equal(heatColor(7), "rgb(128,0,38)");
  assert.equal(heatColor(NaN), "rgb(255,245,204)");
});

test("nodeSize", () => {
  assert.equal(nodeSize(0), 3);
  assert.equal(nodeSize(1), 15);
});

const DATA = {
  nodes: [
    { id: 1, label: "SJC", type: "ORG", hot: 1, search: null },
    { id: 2, label: "Hà Nội", type: "LOC", hot: 0, search: 0.5 },
  ],
  edges: [
    { source: 1, target: 2, weight: 2 },
    { source: 1, target: 3, weight: 1 },
    { source: 2, target: 1, weight: 1 },
  ],
};

test("buildGraph press layer", () => {
  const g = buildGraph(FakeGraph, DATA, { rand: () => 0.5 });
  assert.equal(g.order, 2);
  assert.equal(g.size, 1);
  const n1 = g.nodes.get("1");
  assert.equal(n1.color, heatColor(1));
  assert.equal(n1.size, 15);
  assert.equal(n1.label, "SJC");
  assert.equal(n1.x, 0.5);
  assert.equal(g.edges.get("1|2").size, 3.5);
});

test("buildGraph search layer uses neutral when missing", () => {
  const g = buildGraph(FakeGraph, DATA, { layer: "search", rand: () => 0 });
  assert.equal(g.nodes.get("1").color, NEUTRAL);
  assert.equal(g.nodes.get("2").color, heatColor(0.5));
});

test("normalizeArticles", () => {
  const d = normalizeArticles({ nodes: [{ id: "u1", label: "A", degree: 4 }, { id: "u2", label: "B", degree: 1 }], edges: [] });
  assert.deepEqual(d.nodes.map((n) => [n.hot, n.type, n.search]), [[1, "ARTICLE", null], [0.25, "ARTICLE", null]]);
});
```

`web/tests/api.test.mjs`:
```js
import test from "node:test";
import assert from "node:assert/strict";
import { makeApi } from "../api.js";

function fakeFetch(status = 200, body = { ok: 1 }) {
  const calls = [];
  const f = async (url, init) => {
    calls.push({ url, init });
    return { ok: status < 400, status, json: async () => body };
  };
  return { f, calls };
}

test("rpc call shape with publishable key", async () => {
  const { f, calls } = fakeFetch();
  const api = makeApi("https://p.supabase.co", "sb_publishable_x", f);
  assert.deepEqual(await api.entities("7d", ["LOC"]), { ok: 1 });
  assert.equal(calls[0].url, "https://p.supabase.co/rest/v1/rpc/graph_entities");
  assert.equal(calls[0].init.method, "POST");
  assert.equal(calls[0].init.headers.apikey, "sb_publishable_x");
  assert.equal(calls[0].init.headers.Authorization, undefined);
  assert.deepEqual(JSON.parse(calls[0].init.body), { p_window: "7d", p_limit: 500, p_types: ["LOC"] });
});

test("legacy JWT anon key also sends Authorization", async () => {
  const { f, calls } = fakeFetch();
  await makeApi("https://p.supabase.co", "eyJhbGciOi", f).entities("24h", []);
  assert.equal(calls[0].init.headers.Authorization, "Bearer eyJhbGciOi");
  assert.deepEqual(JSON.parse(calls[0].init.body).p_types, null);
});

test("other endpoints", async () => {
  const { f, calls } = fakeFetch();
  const api = makeApi("https://p.supabase.co", "k", f);
  await api.articles("30d");
  await api.entityDetail(5, "24h");
  await api.articleDetail("u1");
  await api.trends();
  await api.highlight(9);
  await api.status();
  assert.deepEqual(calls.map((c) => c.url.split("/rpc/")[1]),
    ["graph_articles", "entity_detail", "article_detail", "trend_list", "keyword_highlight", "run_status"]);
  assert.deepEqual(JSON.parse(calls[1].init.body), { p_entity_id: 5, p_window: "24h" });
});

test("http error throws", async () => {
  const { f } = fakeFetch(500);
  await assert.rejects(makeApi("https://p.supabase.co", "k", f).trends(), /trend_list: HTTP 500/);
});
```

- [ ] **Step 2: Chạy test để thấy thất bại**

Run: `node --test "web/tests/*.test.mjs"`
Expected: FAIL với `ERR_MODULE_NOT_FOUND` (chưa có `format.js`, `graph.js`, `api.js`).

- [ ] **Step 3: Viết code**

`web/format.js`:
```js
const ESC = { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" };

export function escapeHtml(s) {
  return s == null ? "" : String(s).replace(/[&<>"']/g, (c) => ESC[c]);
}

export function formatTraffic(n) {
  if (n == null) return "—";
  const short = (v) => String(Number(v.toFixed(1)));
  if (n >= 1e6) return `${short(n / 1e6)}M+`;
  if (n >= 1e3) return `${short(n / 1e3)}K+`;
  return `${n}+`;
}

export function formatTime(iso, now = new Date()) {
  if (!iso) return "";
  const minutes = Math.round((now - new Date(iso)) / 60000);
  if (minutes < 60) return `${Math.max(minutes, 0)} phút trước`;
  const hours = Math.round(minutes / 60);
  if (hours < 24) return `${hours} giờ trước`;
  return `${Math.round(hours / 24)} ngày trước`;
}
```

`web/graph.js`:
```js
export const HEAT_STOPS = [[255, 245, 204], [254, 178, 76], [240, 59, 32], [128, 0, 38]];
export const NEUTRAL = "#b8b8b8";

export function clamp01(t) {
  return Number.isFinite(t) ? Math.min(1, Math.max(0, t)) : 0;
}

export function heatColor(t) {
  const x = clamp01(t) * (HEAT_STOPS.length - 1);
  const i = Math.min(Math.floor(x), HEAT_STOPS.length - 2);
  const f = x - i;
  const [a, b] = [HEAT_STOPS[i], HEAT_STOPS[i + 1]];
  const c = a.map((v, k) => Math.round(v + (b[k] - v) * f));
  return `rgb(${c[0]},${c[1]},${c[2]})`;
}

export function nodeSize(t) {
  return 3 + 12 * clamp01(t);
}

export function normalizeArticles(data) {
  const maxDeg = Math.max(1, ...data.nodes.map((n) => n.degree ?? 0));
  return {
    nodes: data.nodes.map((n) => ({ ...n, type: "ARTICLE", hot: (n.degree ?? 0) / maxDeg, search: null })),
    edges: data.edges,
  };
}

export function buildGraph(Graph, data, { layer = "press", rand = Math.random } = {}) {
  const g = new Graph({ type: "undirected", multi: false });
  for (const n of data.nodes) {
    const t = layer === "search" ? n.search : n.hot;
    g.addNode(String(n.id), {
      label: n.label,
      x: rand(),
      y: rand(),
      size: nodeSize(t ?? 0),
      color: t == null ? NEUTRAL : heatColor(t),
      kind: n.type,
      raw: n,
    });
  }
  const maxW = Math.max(1, ...data.edges.map((e) => e.weight ?? 1));
  for (const e of data.edges) {
    const s = String(e.source);
    const t = String(e.target);
    if (s === t || !g.hasNode(s) || !g.hasNode(t) || g.hasEdge(s, t)) continue;
    g.addEdge(s, t, { size: 0.5 + 3 * ((e.weight ?? 1) / maxW), color: "#d4d4d4" });
  }
  return g;
}
```

`web/api.js`:
```js
export function makeApi(url, key, fetchImpl = fetch) {
  const headers = { apikey: key, "Content-Type": "application/json" };
  if (key.startsWith("eyJ")) headers.Authorization = `Bearer ${key}`; // anon key kiểu JWT (cũ)

  async function rpc(name, args = {}) {
    const res = await fetchImpl(`${url}/rest/v1/rpc/${name}`, { method: "POST", headers, body: JSON.stringify(args) });
    if (!res.ok) throw new Error(`${name}: HTTP ${res.status}`);
    return res.json();
  }

  return {
    entities: (window, types) => rpc("graph_entities", { p_window: window, p_limit: 500, p_types: types?.length ? types : null }),
    articles: (window) => rpc("graph_articles", { p_window: window, p_limit: 500 }),
    entityDetail: (id, window) => rpc("entity_detail", { p_entity_id: id, p_window: window }),
    articleDetail: (id) => rpc("article_detail", { p_article_id: id }),
    trends: () => rpc("trend_list"),
    highlight: (keywordId) => rpc("keyword_highlight", { p_keyword_id: keywordId }),
    status: () => rpc("run_status"),
  };
}
```

- [ ] **Step 4: Chạy test để thấy thành công**

Run: `node --test "web/tests/*.test.mjs"`
Expected: `# pass 12`, `# fail 0`.

- [ ] **Step 5: Commit**

```powershell
git add web/package.json web/format.js web/graph.js web/api.js web/tests
git commit -m "feat: module JS dựng đồ thị, màu heatmap và gọi RPC"
```

---

### Task 3: Giao diện bản đồ  ⛔ CẦN KHÓA

**Files:**
- Create: `web/config.example.js`, `web/index.html`, `web/style.css`, `web/app.js`
- Create (không commit): `web/config.js`

**Interfaces:**
- Consumes: `makeApi` (Task 2), `buildGraph`, `normalizeArticles` (Task 2), `escapeHtml`, `formatTraffic`, `formatTime` (Task 2); 7 RPC (Task 1).

- [ ] **Step 1: Viết `web/config.example.js`**

```js
// Sao chép thành web/config.js rồi điền. Đây là khóa công khai (anon/publishable): chỉ gọi được các hàm RPC chỉ đọc.
export const SUPABASE_URL = "https://YOUR-PROJECT.supabase.co";
export const SUPABASE_ANON_KEY = "YOUR-ANON-OR-PUBLISHABLE-KEY";
```

- [ ] **Step 2: ⛔ DỪNG — hỏi người dùng khóa web**

Hỏi người dùng lấy từ dự án Supabase **chính**: *Project Settings → API*: **Project URL** và **anon public key** (hoặc *publishable key*). Người dùng tự tạo `web/config.js` theo mẫu `web/config.example.js` và dán giá trị. Không tự tạo, không dùng service key. Kiểm tra file tồn tại và không bị Git theo dõi:
```powershell
Test-Path web\config.js
git check-ignore web/config.js
```
Expected: `True` và `web/config.js`.

- [ ] **Step 2b: Áp dụng skill `design-taste-frontend` (taste-skill 2.5.1) cho phần nhìn**

Skill nằm ở `.claude/skills/design-taste-frontend/` (đọc `SKILL.md`, `references/system.md`, `references/motion.md`, `references/layout-v4.md` trước). Trang này là **màn hình công cụ dữ liệu** (kind `software`), không phải trang giới thiệu công ty, nên chỉ áp những phần hợp:
- **Áp dụng:** deal bảng màu và cặp font bằng `node .claude/skills/design-taste-frontend/scripts/start.mjs deal --page software --trade "news intelligence" --history .taste-skill/history.json`, lấy palette + pairing đầu tiên rồi `start.mjs css ... --radius sharp`; khối `:root` in ra thay cho token tự viết trong `style.css` (giữ nguyên tên biến của trang bằng cách ánh xạ sang token của skill). Lớp hover/press/focus của `assets/motion` (nút bước khi hover, nhấn khi click, viền focus hiện ngay). Không violet. Kiểm tra bằng `assets/layout/check.mjs` và `scripts/shoot.mjs` ở 1440x900, 1024x768, 768x1024, 390x844 (headless, từng lệnh một, timeout 10 phút, profile trong `.taste-skill/`).
- **Không áp dụng** (thuộc trang marketing): hero, "một section mỗi màn hình", ảnh chụp, moment, shader/scene, copy-lint cho headline bán hàng. Lý do ghi vào báo cáo cuối task.
- Thang màu heatmap vẫn là thang tuần tự sáng→đậm của `graph.js` (dữ liệu, không phải màu thương hiệu); màu nhấn của trang lấy từ palette được deal.
- Ghi kết quả deal (palette, pairing, radius) vào comment đầu `<body>` của `index.html`.

- [ ] **Step 3: Viết `web/index.html`**

```html
<!doctype html>
<html lang="vi">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Trinh Sát</title>
  <link rel="stylesheet" href="style.css">
</head>
<body>
  <header class="top">
    <h1>Trinh Sát</h1>
    <div id="status" class="status">Đang tải…</div>
  </header>
  <div class="layout">
    <aside class="left">
      <section>
        <h2>Chế độ</h2>
        <div class="seg" id="mode">
          <button data-v="entities" class="on">Thực thể</button>
          <button data-v="articles">Bài báo</button>
        </div>
      </section>
      <section>
        <h2>Khung thời gian</h2>
        <div class="seg" id="window">
          <button data-v="24h" class="on">24 giờ</button>
          <button data-v="7d">7 ngày</button>
          <button data-v="30d">30 ngày</button>
        </div>
      </section>
      <section>
        <h2>Lớp heatmap</h2>
        <div class="seg" id="layer">
          <button data-v="press" class="on">Báo chí</button>
          <button data-v="search">Tìm kiếm</button>
        </div>
        <div class="legend"><span>ít</span><i></i><span>nóng</span></div>
      </section>
      <section id="types-box">
        <h2>Loại thực thể</h2>
        <div id="types" class="checks">
          <label><input type="checkbox" value="PERSON" checked> Người</label>
          <label><input type="checkbox" value="ORG" checked> Tổ chức</label>
          <label><input type="checkbox" value="LOC" checked> Địa danh</label>
          <label><input type="checkbox" value="EVENT" checked> Sự kiện</label>
          <label><input type="checkbox" value="TOPIC" checked> Chủ đề</label>
        </div>
      </section>
      <section>
        <h2>Tìm</h2>
        <input id="search" type="search" placeholder="Tên thực thể / tiêu đề…">
      </section>
      <section>
        <h2>Từ khóa hot</h2>
        <ul id="trends" class="trends"></ul>
      </section>
    </aside>
    <main class="graph-wrap">
      <div id="graph"></div>
      <div id="empty" class="empty" hidden>Chưa có dữ liệu trong khung thời gian này.</div>
    </main>
    <aside class="right" id="detail">
      <p class="muted">Bấm vào một nút để xem chi tiết.</p>
    </aside>
  </div>
  <script type="module" src="app.js"></script>
</body>
</html>
```

- [ ] **Step 4: Viết `web/style.css`**

```css
:root {
  --bg: #fafaf9; --panel: #ffffff; --text: #1c1917; --muted: #78716c; --line: #e7e5e4; --accent: #b91c1c;
}
@media (prefers-color-scheme: dark) {
  :root { --bg: #0c0a09; --panel: #1c1917; --text: #f5f5f4; --muted: #a8a29e; --line: #292524; --accent: #f87171; }
}
* { box-sizing: border-box; }
body { margin: 0; font: 14px/1.45 system-ui, "Segoe UI", Roboto, sans-serif; background: var(--bg); color: var(--text); }
.top { display: flex; justify-content: space-between; align-items: center; gap: 12px; padding: 10px 16px; border-bottom: 1px solid var(--line); background: var(--panel); }
.top h1 { font-size: 18px; margin: 0; }
.status { color: var(--muted); font-size: 13px; text-align: right; }
.status .alert { color: var(--accent); font-weight: 600; margin-left: 8px; }
.layout { display: grid; grid-template-columns: 260px 1fr 340px; height: calc(100vh - 49px); }
.left, .right { overflow-y: auto; padding: 12px 16px; background: var(--panel); }
.left { border-right: 1px solid var(--line); }
.right { border-left: 1px solid var(--line); }
h2 { font-size: 12px; text-transform: uppercase; letter-spacing: .04em; color: var(--muted); margin: 14px 0 6px; }
.seg { display: flex; border: 1px solid var(--line); border-radius: 8px; overflow: hidden; }
.seg button { flex: 1; padding: 6px 4px; border: 0; background: transparent; color: var(--text); cursor: pointer; font: inherit; }
.seg button.on { background: var(--text); color: var(--panel); }
.checks label { display: block; padding: 2px 0; }
input[type=search] { width: 100%; padding: 6px 8px; border: 1px solid var(--line); border-radius: 8px; background: var(--bg); color: var(--text); font: inherit; }
.legend { display: flex; align-items: center; gap: 6px; margin-top: 8px; color: var(--muted); font-size: 12px; }
.legend i { flex: 1; height: 8px; border-radius: 4px; background: linear-gradient(90deg, rgb(255,245,204), rgb(254,178,76), rgb(240,59,32), rgb(128,0,38)); }
.trends { list-style: none; margin: 0; padding: 0; }
.trends button { width: 100%; display: flex; justify-content: space-between; gap: 8px; padding: 6px 8px; margin-bottom: 4px; border: 1px solid var(--line); border-radius: 8px; background: transparent; color: var(--text); cursor: pointer; text-align: left; font: inherit; }
.trends button.on { border-color: var(--accent); }
.trends .n { color: var(--muted); white-space: nowrap; }
.graph-wrap { position: relative; min-height: 0; }
#graph { position: absolute; inset: 0; }
.empty { position: absolute; inset: 0; display: grid; place-items: center; color: var(--muted); }
.muted { color: var(--muted); }
.detail h3 { margin: 4px 0 2px; font-size: 16px; }
.detail ul { padding-left: 18px; }
.detail li { margin-bottom: 6px; }
.detail a { color: inherit; }
.tag { display: inline-block; padding: 1px 6px; border: 1px solid var(--line); border-radius: 999px; font-size: 12px; margin: 0 4px 4px 0; cursor: pointer; background: transparent; color: var(--text); font: inherit; }
@media (max-width: 900px) {
  .layout { grid-template-columns: 1fr; height: auto; }
  .graph-wrap { height: 70vh; }
  .left, .right { border: 0; border-bottom: 1px solid var(--line); }
}
```

- [ ] **Step 5: Viết `web/app.js`**

```js
import Graph from "https://cdn.jsdelivr.net/npm/graphology@0.26.0/+esm";
import Sigma from "https://cdn.jsdelivr.net/npm/sigma@3.0.2/+esm";
import forceAtlas2 from "https://cdn.jsdelivr.net/npm/graphology-layout-forceatlas2@0.10.1/+esm";
import { SUPABASE_ANON_KEY, SUPABASE_URL } from "./config.js";
import { makeApi } from "./api.js";
import { escapeHtml, formatTime, formatTraffic } from "./format.js";
import { buildGraph, normalizeArticles } from "./graph.js";

const api = makeApi(SUPABASE_URL, SUPABASE_ANON_KEY);
const $ = (id) => document.getElementById(id);
const state = { mode: "entities", window: "24h", layer: "press", types: [], search: "", highlight: null, keyword: null };
let renderer = null;
let graph = null;

const TYPE_LABEL = { PERSON: "Người", ORG: "Tổ chức", LOC: "Địa danh", EVENT: "Sự kiện", TOPIC: "Chủ đề", ARTICLE: "Bài báo" };
const ALERT_LABEL = { three_failed: "3 lượt liên tiếp thất bại", no_new_24h: "24 giờ không có bài mới", blocked_24h: "Bị Google chặn trong 24 giờ" };

function selectedTypes() {
  return [...document.querySelectorAll("#types input:checked")].map((i) => i.value);
}

function nodeReducer(node, data) {
  const out = { ...data };
  const q = state.search.trim().toLowerCase();
  const dim = (state.highlight && !state.highlight.has(node)) || (q && !String(data.label).toLowerCase().includes(q));
  if (dim) {
    out.color = "#e7e5e4";
    out.label = "";
    out.zIndex = 0;
  } else {
    out.zIndex = 1;
  }
  return out;
}

function edgeReducer(edge, data) {
  if (!state.highlight) return data;
  const [s, t] = graph.extremities(edge);
  return state.highlight.has(s) && state.highlight.has(t) ? data : { ...data, hidden: true };
}

async function render() {
  $("types-box").hidden = state.mode !== "entities";
  let data;
  try {
    data = state.mode === "entities"
      ? await api.entities(state.window, selectedTypes().length === 5 ? [] : selectedTypes())
      : normalizeArticles(await api.articles(state.window));
  } catch (e) {
    $("detail").innerHTML = `<p class="muted">Lỗi tải dữ liệu: ${escapeHtml(e.message)}</p>`;
    return;
  }
  graph = buildGraph(Graph, data, { layer: state.layer });
  $("empty").hidden = graph.order > 0;
  if (graph.order > 1) {
    forceAtlas2.assign(graph, { iterations: 150, settings: { ...forceAtlas2.inferSettings(graph), slowDown: 5 } });
  }
  if (renderer) renderer.kill();
  renderer = new Sigma(graph, $("graph"), {
    labelRenderedSizeThreshold: 7,
    defaultEdgeColor: "#d4d4d4",
    nodeReducer,
    edgeReducer,
  });
  renderer.on("clickNode", ({ node }) => showDetail(node));
  if (state.keyword) await applyHighlight(state.keyword);
}

async function showDetail(node) {
  const attrs = graph.getNodeAttributes(node);
  const box = $("detail");
  box.innerHTML = `<p class="muted">Đang tải…</p>`;
  try {
    if (attrs.kind === "ARTICLE") {
      const d = await api.articleDetail(node);
      const a = d.article;
      box.innerHTML = `<div class="detail">
        <p class="muted">Bài báo · ${escapeHtml(a.source_name)} · ${escapeHtml(formatTime(a.published_at))}</p>
        <h3><a href="${escapeHtml(a.url)}" target="_blank" rel="noopener noreferrer">${escapeHtml(a.title)}</a></h3>
        <h2>Thực thể</h2>
        <div>${d.entities.map((e) => `<span class="tag">${escapeHtml(e.name)}</span>`).join("") || '<span class="muted">—</span>'}</div>
        <h2>Bài liên quan</h2>
        <ul>${d.related.map((r) => `<li><a href="${escapeHtml(r.url)}" target="_blank" rel="noopener noreferrer">${escapeHtml(r.title)}</a>
          <span class="muted">· ${escapeHtml(r.source_name)} · ${(r.strength * 100).toFixed(0)}%</span></li>`).join("") || '<li class="muted">—</li>'}</ul>
      </div>`;
    } else {
      const d = await api.entityDetail(Number(node), state.window);
      const h = d.hot || {};
      box.innerHTML = `<div class="detail">
        <p class="muted">${escapeHtml(TYPE_LABEL[d.entity.type] || d.entity.type)}</p>
        <h3>${escapeHtml(d.entity.name)}</h3>
        <p>Độ nóng: <b>${((h.score_norm ?? 0) * 100).toFixed(0)}</b>/100 · ${h.n_articles ?? 0} bài · ${h.n_sources ?? 0} nguồn
          ${attrs.raw.traffic != null ? `· ${escapeHtml(formatTraffic(attrs.raw.traffic))} lượt tìm` : ""}</p>
        <h2>Bài báo</h2>
        <ul>${d.articles.map((a) => `<li><a href="${escapeHtml(a.url)}" target="_blank" rel="noopener noreferrer">${escapeHtml(a.title)}</a>
          <span class="muted">· ${escapeHtml(a.source_name)} · ${escapeHtml(formatTime(a.published_at))}</span></li>`).join("") || '<li class="muted">—</li>'}</ul>
      </div>`;
    }
  } catch (e) {
    box.innerHTML = `<p class="muted">Lỗi: ${escapeHtml(e.message)}</p>`;
  }
}

async function applyHighlight(keywordId) {
  if (!keywordId) {
    state.highlight = null;
  } else {
    const h = await api.highlight(keywordId);
    const ids = state.mode === "entities" ? h.entities : h.articles;
    state.highlight = new Set(ids.map(String));
  }
  renderer?.refresh();
}

async function loadTrends() {
  const list = await api.trends();
  $("trends").innerHTML = list.map((k) => `<li><button data-id="${k.id}">
      <span>${k.pinned ? "📌 " : ""}${escapeHtml(k.term)}</span>
      <span class="n">${escapeHtml(formatTraffic(k.traffic))} · ${k.n_articles}</span></button></li>`).join("")
    || '<li class="muted">Chưa có từ khóa.</li>';
  $("trends").querySelectorAll("button").forEach((b) => b.addEventListener("click", async () => {
    const id = Number(b.dataset.id);
    state.keyword = state.keyword === id ? null : id;
    $("trends").querySelectorAll("button").forEach((x) => x.classList.toggle("on", Number(x.dataset.id) === state.keyword));
    await applyHighlight(state.keyword);
  }));
}

async function loadStatus() {
  try {
    const s = await api.status();
    const last = s.last;
    const alerts = s.alerts.map((a) => `<span class="alert">⚠ ${escapeHtml(ALERT_LABEL[a] || a)}</span>`).join("");
    $("status").innerHTML = last
      ? `Lượt chạy gần nhất: <b>${escapeHtml(last.status)}</b> · ${escapeHtml(formatTime(last.started_at))} · ${last.stats.articles_new ?? 0} bài mới${alerts}`
      : `Chưa có lượt chạy nào${alerts}`;
  } catch (e) {
    $("status").textContent = `Không đọc được trạng thái: ${e.message}`;
  }
}

function bindSeg(id, key) {
  $(id).querySelectorAll("button").forEach((b) => b.addEventListener("click", () => {
    $(id).querySelectorAll("button").forEach((x) => x.classList.toggle("on", x === b));
    state[key] = b.dataset.v;
    render();
  }));
}

bindSeg("mode", "mode");
bindSeg("window", "window");
bindSeg("layer", "layer");
$("types").addEventListener("change", render);
$("search").addEventListener("input", (e) => { state.search = e.target.value; renderer?.refresh(); });

await Promise.all([loadStatus(), loadTrends(), render()]);
```

- [ ] **Step 6: Chạy trang cục bộ và kiểm tra thủ công**

Run (cửa sổ PowerShell riêng, để chạy nền): `python -m http.server 8000 -d web`
Mở `http://localhost:8000` và kiểm tra theo danh sách (chụp màn hình từng mục):
1. Thanh trên hiện “Lượt chạy gần nhất: ok …”.
2. Chế độ **Thực thể**: có nút, màu từ vàng nhạt tới đỏ sẫm; nút nóng nhất to và đỏ nhất.
3. Đổi **7 ngày / 30 ngày**: số nút tăng hoặc giữ nguyên, không lỗi.
4. Đổi lớp **Tìm kiếm**: nút không khớp từ khóa hot chuyển màu xám `#b8b8b8`.
5. Bỏ chọn **Người**: nút loại Người biến mất.
6. Gõ vào **Tìm**: nút không khớp mờ đi, không mất nhãn của nút khớp.
7. Bấm một **từ khóa hot**: chỉ nút liên quan sáng; bấm lại thì bỏ chọn.
8. Bấm một nút: bảng phải hiện tên, độ nóng, danh sách bài; link mở tab mới.
9. Chế độ **Bài báo**: nút là bài, bấm thấy thực thể và bài liên quan.
10. Thu hẹp cửa sổ dưới 900px: bố cục xếp dọc, không cuộn ngang.
11. Console trình duyệt (F12) không có lỗi.

- [ ] **Step 7: Kiểm tra trang không lộ dữ liệu ngoài RPC**

Trong console trình duyệt:
```js
const { SUPABASE_URL: u, SUPABASE_ANON_KEY: k } = await import("./config.js");
(await fetch(`${u}/rest/v1/articles?select=id&limit=1`, { headers: { apikey: k } })).status
```
Expected: `401` hoặc `403`, hoặc `200` với mảng rỗng `[]` (RLS chặn). Không được trả về dữ liệu bài báo.

- [ ] **Step 8: Commit**

```powershell
git add web/config.example.js web/index.html web/style.css web/app.js
git commit -m "feat: trang bản đồ sigma.js với heatmap, bộ lọc và chi tiết"
```

---

### Task 4: Hoàn thiện

**Files:**
- Modify: `README.md`

- [ ] **Step 1: Thêm phần “Bản đồ” vào `README.md`**

Thêm vào cuối `README.md`:
````markdown
## Bản đồ

```powershell
Copy-Item web\config.example.js web\config.js   # rồi điền URL + anon/publishable key
python -m http.server 8000 -d web
```

Mở http://localhost:8000. Trang chỉ gọi các hàm RPC chỉ đọc (`sql/migrations/004_web.sql`).

Test giao diện: `node --test "web/tests/*.test.mjs"`
````

- [ ] **Step 2: Chạy toàn bộ test**

Run: `.venv\Scripts\python -m pytest -v`
Expected: tất cả passed.

Run: `node --test "web/tests/*.test.mjs"`
Expected: `# fail 0`.

- [ ] **Step 3: Commit**

```powershell
git add README.md
git commit -m "docs: hướng dẫn chạy trang bản đồ"
```

---

## Kết quả của Kế hoạch 4

- Trang `web/` hiển thị sơ đồ thực thể/bài báo với heatmap báo chí và tìm kiếm, lọc theo khung thời gian và loại thực thể, tìm kiếm, làm nổi bật theo từ khóa hot (cây từ khóa duyệt bằng `WITH RECURSIVE`), bảng chi tiết, và trạng thái/cảnh báo lượt chạy.
- `anon` chỉ gọi được 7 hàm RPC; dữ liệu thô không lộ ra ngoài.

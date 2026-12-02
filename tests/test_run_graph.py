from collections import Counter
from datetime import datetime, timezone

from trinhsat.config import Config
from trinhsat.graph import LinkCandidate
from trinhsat.run import Pipeline

T0 = datetime(2026, 12, 2, 10, 0, tzinfo=timezone.utc)
E1 = [1.0, 0.0]
E2 = [0.0, 1.0]


class GraphFakeDb:
    def __init__(self):
        self.calls = []
        self.ai_used = 0
        self.status = {}
        self.ai_status = {}
        self.links = {}
        self.added = []
        self.deactivated = []
        self.enrich_rows = [
            {"id": "a", "title": "Giá vàng", "body": "SJC", "published_at": T0, "duplicate_of": None},
            {"id": "b", "title": "Giá vàng 2", "body": "SJC", "published_at": T0, "duplicate_of": None},
            {"id": "c", "title": "Bóng đá", "body": "UEFA", "published_at": T0, "duplicate_of": "x"},
        ]

    def articles_to_enrich(self, limit): return self.enrich_rows
    def set_embedding(self, aid, v): self.calls.append(("emb", aid))
    def nearest_original(self, aid, v, p, d): return ("a", 0.99) if aid == "b" else None
    def set_near_duplicate(self, aid, o, s): self.calls.append(("dup", aid, o))
    def replace_ner_mentions(self, aid, counts): self.calls.append(("ner", aid, dict(counts)))
    def clear_mentions(self, aid): self.calls.append(("clear", aid))
    def set_article_status(self, aid, s): self.status[aid] = s
    def ai_calls_today(self, day): return self.ai_used
    def add_ai_call(self, day): self.ai_used += 1
    def pending_entities(self, limit): return [] if ("canon",) in self.calls else [{"id": 1, "name": "TPHCM", "type": "LOC"}]
    def apply_canonical(self, eid, name, t): self.calls.append(("canon",)); self.calls.append(("apply", eid, name, t)); return eid
    def mark_entities_done(self, ids): self.calls.append(("done", tuple(ids)))
    def keywords_missing_embedding(self): return [{"id": 9, "term": "vàng"}]
    def set_keyword_embedding(self, kid, v): self.calls.append(("kwemb", kid))
    def seed_embeddings(self): return [E1]
    def articles_for_ai(self, limit):
        return [{"id": "a", "title": "Giá vàng", "body": "SJC", "embedding": E1},
                {"id": "d", "title": "Bóng đá", "body": "x", "embedding": E2}]
    def add_llm_mentions(self, aid, items): self.calls.append(("llm", aid, tuple(items)))
    def set_ai_status(self, aid, s): self.ai_status[aid] = s
    def articles_to_link(self, limit): return [{"id": "a", "duplicate_of": None}, {"id": "c", "duplicate_of": "x"}]
    def semantic_neighbors(self, aid, k): return {"e": 0.9, "f": 0.5}
    def entity_neighbors(self, aid, limit=50): return ["g"]
    def entity_weights(self, ids): return {"a": {1: 1.0, 2: 1.0}, "g": {1: 1.0}, "e": {}}
    def replace_article_links(self, aid, links): self.links[aid] = links
    def refresh_graph_views(self): self.calls.append(("refresh",))
    def merge_duplicate_names(self): self.calls.append(("merge",)); return 0
    def auto_created_on(self, day): return 0
    def expansion_candidates(self, limit=200): return [{"name": "SJC", "keyword_id": 9, "keyword_depth": 0}]
    def keyword_terms(self): return {"vàng"}
    def add_auto_keyword(self, term, parent_id, depth): self.added.append((term, parent_id, depth)); return True
    def apply_auto_lifecycle(self, now, days): self.calls.append(("life", days))
    def active_keyword_rows(self): return []
    def deactivate_keywords(self, ids): self.deactivated.append(ids)


class FakeEmbedder:
    def encode(self, texts):
        return [E1 if ("vàng" in t.lower() or "giá" in t.lower()) else E2 for t in texts]


class FakeLlm:
    def __init__(self):
        self.n = 0

    def complete(self, system, user):
        self.n += 1
        if '"items"' in user:
            return '{"canonical": [{"id": 1, "name": "Thành phố Hồ Chí Minh", "type": "LOC"}]}'
        return ('{"topics": ["Giá vàng"], "events": [], "entities": [{"name": "SJC", "type": "ORG"},'
                ' {"name": "Công ty Cổ phần", "type": "ORG"}]}')


def make(db, budget=300):
    cfg = Config()
    cfg.ai.daily_budget = budget
    return Pipeline(db=db, cfg=cfg, trends_fetch=list, news_fetch=lambda t: [], resolver=lambda u: u, fetcher=None,
                    extractor=None, sleep=lambda s: None, now=lambda: T0, rand=lambda a, b: a,
                    embedder=FakeEmbedder(), llm=FakeLlm(), ner=lambda text: Counter({("SJC", "ORG"): 1}))


def test_step_enrich():
    db = GraphFakeDb()
    p = make(db)
    p.stats = {k: 0 for k in __import__("trinhsat.run", fromlist=["STAT_KEYS"]).STAT_KEYS}
    p.step_enrich()
    assert ("dup", "b", "a") in db.calls
    assert ("ner", "a", {("SJC", "ORG"): 1}) in db.calls
    assert ("clear", "b") in db.calls and ("clear", "c") in db.calls
    assert db.status == {"a": "enriched", "b": "enriched", "c": "enriched"}
    assert p.stats["enriched"] == 3 and p.stats["near_dup"] == 1


def test_step_ai_canonical_relevance_and_budget():
    db = GraphFakeDb()
    p = make(db)
    p.stats = {k: 0 for k in __import__("trinhsat.run", fromlist=["STAT_KEYS"]).STAT_KEYS}
    p.step_ai()
    assert ("apply", 1, "Thành phố Hồ Chí Minh", "LOC") in db.calls
    assert ("kwemb", 9) in db.calls
    assert db.ai_status == {"a": "done", "d": "skipped"}
    assert ("llm", "a", (("Giá vàng", "TOPIC"), ("SJC", "ORG"))) in db.calls
    assert p.stats["ai_calls"] == 2 and db.ai_used == 2


def test_step_ai_budget_exhausted_queues():
    db = GraphFakeDb()
    db.ai_used = 300
    p = make(db)
    p.stats = {k: 0 for k in __import__("trinhsat.run", fromlist=["STAT_KEYS"]).STAT_KEYS}
    p.step_ai()
    assert db.ai_status == {"a": "queued", "d": "skipped"}
    assert p.stats["ai_calls"] == 0


def test_step_ai_api_error_is_warning_not_crash():
    class BrokenLlm:
        def complete(self, system, user):
            raise RuntimeError("credit balance is too low")

    db = GraphFakeDb()
    p = make(db)
    p.llm = BrokenLlm()
    p.stats = {k: 0 for k in __import__("trinhsat.run", fromlist=["STAT_KEYS"]).STAT_KEYS}
    p.warnings = []
    p.step_ai()
    assert p.warnings == ["ai_error:RuntimeError"]
    assert "a" not in db.ai_status  # bài giữ trạng thái chờ để lượt sau thử lại


def test_step_link():
    db = GraphFakeDb()
    p = make(db)
    p.stats = {k: 0 for k in __import__("trinhsat.run", fromlist=["STAT_KEYS"]).STAT_KEYS}
    p.step_link()
    links = {l.other_id: l for l in db.links["a"]}
    assert set(links) == {"e", "g"}  # "f" bị loại vì cosine 0,5 < 0,80
    assert links["g"].entity_score == 0.5 and links["g"].semantic_score == 0.0
    assert db.status == {"a": "linked", "c": "linked"}
    assert "c" not in db.links


def test_step_graph():
    db = GraphFakeDb()
    p = make(db)
    p.stats = {k: 0 for k in __import__("trinhsat.run", fromlist=["STAT_KEYS"]).STAT_KEYS}
    p.step_graph()
    assert ("refresh",) in db.calls and ("life", 7) in db.calls
    assert db.calls.index(("merge",)) < db.calls.index(("refresh",))
    assert db.added == [("sjc", 9, 1)]
    assert p.stats["keywords_added"] == 1

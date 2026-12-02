from trinhsat.expander import over_cap, pick_expansions


def c(name, kid, depth):
    return {"name": name, "keyword_id": kid, "keyword_depth": depth}


def test_pick_expansions_rules():
    cands = [c("Real Madrid", 1, 0), c("real  madrid", 2, 1), c("UEFA", 1, 0), c("Mbappé", 3, 2),
             c("Champions League", 1, 0), c("Bernabéu", 1, 0)]
    picks = pick_expansions(cands, {"uefa"}, per_run=5, remaining_today=10, max_depth=2)
    assert picks == [
        {"term": "real madrid", "parent_id": 1, "depth": 1},
        {"term": "champions league", "parent_id": 1, "depth": 1},
        {"term": "bernabéu", "parent_id": 1, "depth": 1},
    ]


def test_pick_expansions_limits():
    cands = [c(f"e{i}", 1, 0) for i in range(10)]
    assert len(pick_expansions(cands, set(), per_run=5, remaining_today=3, max_depth=2)) == 3
    assert pick_expansions(cands, set(), per_run=5, remaining_today=0, max_depth=2) == []
    assert len(pick_expansions(cands, set(), per_run=5, remaining_today=10, max_depth=2)) == 5


def row(id, origin, depth, traffic=0):
    return {"id": id, "term": f"k{id}", "depth": depth, "origin": origin, "pinned_manual": origin == "manual",
            "root_traffic": traffic, "last_called_at": None}


def test_over_cap_drops_lowest_priority_auto_only():
    rows = [row(1, "trend", 0, 500), row(2, "auto", 1, 500), row(3, "auto", 2, 500), row(4, "manual", 0),
            row(5, "auto", 1, 100)]
    assert over_cap(rows, 5) == []
    assert over_cap(rows, 3) == [3, 5]
    assert over_cap([row(1, "trend", 0), row(2, "trend", 0)], 1) == []


def test_pick_expansions_skips_hub_entities():
    # "Hà Nội" xuất hiện cùng 3 từ khóa hot khác nhau → quá chung, không đào sâu.
    cands = [{"name": "Hà Nội", "keyword_id": 1, "keyword_depth": 0, "n_roots": 3},
             {"name": "Masterise Air", "keyword_id": 1, "keyword_depth": 0, "n_roots": 1}]
    picks = pick_expansions(cands, set(), per_run=5, remaining_today=10, max_depth=2, max_roots=3)
    assert [p["term"] for p in picks] == ["masterise air"]

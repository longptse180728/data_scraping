from datetime import datetime, timedelta, timezone

from trinhsat.keywords import order_keywords

T0 = datetime(2026, 12, 2, tzinfo=timezone.utc)


def row(id, depth=0, pinned=False, traffic=None, last=None):
    return {"id": id, "term": f"k{id}", "depth": depth, "origin": "trend", "pinned_manual": pinned,
            "root_traffic": traffic, "last_called_at": last}


def test_order():
    rows = [
        row(1, depth=1, traffic=5000),
        row(2, depth=0, traffic=100),
        row(3, depth=0, traffic=2000, last=T0),
        row(4, depth=0, traffic=2000, last=None),
        row(5, depth=0, pinned=True),
        row(6, depth=0, traffic=2000, last=T0 - timedelta(hours=5)),
    ]
    assert [r["id"] for r in order_keywords(rows, 10)] == [5, 4, 6, 3, 2, 1]


def test_limit():
    assert len(order_keywords([row(i) for i in range(1, 6)], 3)) == 3

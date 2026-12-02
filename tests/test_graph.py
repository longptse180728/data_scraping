import math

import pytest

from trinhsat.graph import LinkCandidate, idf, select_links, weighted_jaccard


def test_idf():
    assert idf(100, 9) == pytest.approx(math.log(10))
    assert idf(3, 2) == 0.0
    assert idf(3, 5) == 0.0
    assert idf(0, 0) == 0.0


def test_weighted_jaccard():
    a = {1: 2.0, 2: 1.0}
    b = {1: 2.0, 3: 1.0}
    assert weighted_jaccard(a, b) == pytest.approx(2.0 / 4.0)
    assert weighted_jaccard(a, a) == 1.0
    assert weighted_jaccard({}, b) == 0.0
    assert weighted_jaccard({1: 0.0}, {1: 0.0}) == 0.0


def test_select_links():
    cands = [LinkCandidate("x", 0.0, 0.9), LinkCandidate("y", 0.2, 0.1), LinkCandidate("z", 1.0, 0.85),
             LinkCandidate("w", 0.4, 0.2)]
    assert [c.other_id for c in select_links(cands, 0.25, 15)] == ["z", "x", "w"]
    assert [c.other_id for c in select_links(cands, 0.25, 1)] == ["z"]
    assert LinkCandidate("z", 1.0, 0.85).strength == pytest.approx(0.925)

import math

import pytest

from trinhsat.hotness import hot_score, normalize


def test_hot_score():
    assert hot_score(10, 1) == 10
    assert hot_score(10, 5) == pytest.approx(10 * (1 + math.log(5)))
    assert hot_score(0, 0) == 0


def test_normalize():
    assert normalize({"a": 5.0, "b": 10.0}) == {"a": 0.5, "b": 1.0}
    assert normalize({}) == {}
    assert normalize({"a": 0.0}) == {"a": 0.0}

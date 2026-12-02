import pytest

from trinhsat.embeddings import article_text, cosine, parse_pgvector, to_pgvector


def test_pgvector_roundtrip():
    s = to_pgvector([0.5, -0.25, 1.0])
    assert s == "[0.500000,-0.250000,1.000000]"
    assert parse_pgvector(s) == [0.5, -0.25, 1.0]


def test_cosine():
    assert cosine([1, 0], [1, 0]) == pytest.approx(1.0)
    assert cosine([1, 0], [0, 1]) == pytest.approx(0.0)
    assert cosine([0, 0], [1, 0]) == 0.0


def test_article_text_truncates_body():
    assert article_text("Tiêu đề", "x" * 5000) == "Tiêu đề\n" + "x" * 2000


@pytest.mark.slow
def test_bge_m3_real():
    from trinhsat.embeddings import BgeM3Embedder

    e = BgeM3Embedder()
    a, b, c = e.encode(["Giá vàng tăng mạnh", "Giá vàng SJC tăng cao", "Đội tuyển bóng đá thắng"])
    assert len(a) == 1024
    assert cosine(a, b) > cosine(a, c)

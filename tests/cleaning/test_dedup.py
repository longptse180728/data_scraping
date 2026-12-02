from trinhsat.cleaning.dedup import canonical_url, content_hash, domain_of


def test_canonical_url():
    assert canonical_url("http://www.VnExpress.net/a.html/?utm_source=fb&id=3&fbclid=x#top") == "https://vnexpress.net/a.html?id=3"
    assert canonical_url("https://a.vn/") == "https://a.vn"
    assert canonical_url("https://news.google.com/rss/articles/CBM?oc=5") == "https://news.google.com/rss/articles/CBM"
    assert canonical_url("https://a.vn:8080/x") == "https://a.vn:8080/x"


def test_domain_of():
    assert domain_of("https://www.laodong.vn/x") == "laodong.vn"
    assert domain_of(None) is None


def test_content_hash_ignores_case_punct_space():
    assert content_hash("Giá vàng, hôm nay   TĂNG!") == content_hash("giá vàng hôm nay tăng")
    assert content_hash("a") != content_hash("b")

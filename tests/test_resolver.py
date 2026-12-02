from trinhsat.resolver import is_google_news_url, resolve

G = "https://news.google.com/rss/articles/CBMiAAA?oc=5"


def test_is_google_news_url():
    assert is_google_news_url(G)
    assert not is_google_news_url("https://laodong.vn/a.ldo")


def test_non_google_url_returned_as_is():
    assert resolve("https://laodong.vn/a.ldo", decoder=lambda u: 1 / 0) == "https://laodong.vn/a.ldo"


def test_decoder_success():
    assert resolve(G, decoder=lambda u: {"success": True, "decoded_url": "https://laodong.vn/a.ldo"}) == "https://laodong.vn/a.ldo"


def test_decoder_failure_returns_none():
    assert resolve(G, decoder=lambda u: {"success": False, "message": "x"}) is None


def test_decoder_exception_returns_none():
    def boom(u):
        raise RuntimeError("network")

    assert resolve(G, decoder=boom) is None

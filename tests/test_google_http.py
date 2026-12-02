import httpx
import pytest

from trinhsat.google_http import GoogleBlocked, google_get


def _client(codes):
    seq = iter(codes)

    def handler(request):
        code = next(seq)
        body = b"unusual traffic from your computer network" if code == 200.5 else b"ok"
        return httpx.Response(200 if code == 200.5 else code, content=body)

    return httpx.Client(transport=httpx.MockTransport(handler))


def test_returns_after_retries():
    slept = []
    r = google_get(_client([429, 503, 200]), "https://news.google.com/x", sleep=slept.append)
    assert r.status_code == 200
    assert slept == [30, 120]


def test_raises_blocked_after_all_waits():
    slept = []
    with pytest.raises(GoogleBlocked):
        google_get(_client([429, 429, 429, 429]), "https://news.google.com/x", sleep=slept.append)
    assert slept == [30, 120, 480]


def test_unusual_traffic_page_counts_as_blocked():
    slept = []
    r = google_get(_client([200.5, 200]), "https://news.google.com/x", sleep=slept.append)
    assert r.content == b"ok"
    assert slept == [30]


def test_other_http_error_raises_immediately():
    with pytest.raises(httpx.HTTPStatusError):
        google_get(_client([404]), "https://news.google.com/x", sleep=lambda s: None)

import httpx

from trinhsat.fetcher import Fetcher, is_challenge

CHALLENGE = '<html><body><script>document.cookie="D1N=abc; path=/";window.location.reload(true);</script></body></html>'
UA = "Mozilla/5.0 (compatible; TrinhSatBot/0.1)"


def make(handler_map, slept=None):
    calls = {}

    def handler(req):
        path = req.url.path
        calls[path] = calls.get(path, 0) + 1
        resp = handler_map[path]
        if callable(resp):
            resp = resp(calls[path])
        return resp

    client = httpx.Client(transport=httpx.MockTransport(handler))
    f = Fetcher(client, user_agent=UA, sleep=(slept.append if slept is not None else (lambda s: None)), clock=lambda: 0.0)
    return f, calls


ROBOTS = httpx.Response(200, text="User-agent: *\nDisallow: /private\n")


def test_is_challenge():
    assert is_challenge(CHALLENGE)
    assert not is_challenge("<html><body><p>Bài báo</p></body></html>")


def test_ok():
    f, _ = make({"/robots.txt": ROBOTS, "/ok": httpx.Response(200, text="<p>hi</p>")})
    r = f.fetch("https://a.vn/ok")
    assert (r.status, r.html, r.http_status) == ("ok", "<p>hi</p>", 200)


def test_robots_disallow():
    f, calls = make({"/robots.txt": ROBOTS})
    assert f.fetch("https://a.vn/private/x").status == "robots"
    assert "/private/x" not in calls


def test_missing_robots_allows():
    f, _ = make({"/robots.txt": httpx.Response(404), "/ok": httpx.Response(200, text="x")})
    assert f.fetch("https://a.vn/ok").status == "ok"


def test_forbidden_and_challenge():
    f, _ = make({
        "/robots.txt": ROBOTS,
        "/paywall": httpx.Response(403),
        "/bot": httpx.Response(200, text=CHALLENGE),
    })
    assert f.fetch("https://a.vn/paywall").status == "forbidden"
    assert f.fetch("https://a.vn/bot").status == "challenge"


def test_retry_5xx_then_ok():
    slept = []
    f, calls = make({
        "/robots.txt": ROBOTS,
        "/flaky": lambda n: httpx.Response(503) if n == 1 else httpx.Response(200, text="ok"),
    }, slept)
    assert f.fetch("https://a.vn/flaky").status == "ok"
    assert calls["/flaky"] == 2
    assert 2 in slept


def test_404_fails_without_retry():
    f, calls = make({"/robots.txt": ROBOTS, "/gone": httpx.Response(404)})
    r = f.fetch("https://a.vn/gone")
    assert (r.status, r.http_status) == ("failed", 404)
    assert calls["/gone"] == 1


def test_per_domain_delay():
    slept = []
    f, _ = make({"/robots.txt": ROBOTS, "/a": httpx.Response(200, text="a"), "/b": httpx.Response(200, text="b")}, slept)
    f.fetch("https://a.vn/a")
    f.fetch("https://a.vn/b")
    assert slept == [1.0]

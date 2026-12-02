import httpx

from trinhsat.config import RssCfg
from trinhsat.feeds import NewsItem, build_news_url, fetch_news, parse_news

FIXTURE = """<?xml version="1.0" encoding="UTF-8"?><rss version="2.0"><channel><title>x</title>
<item><title>Phát hiện 21 bệnh nhân vắng mặt - Laodong.vn</title>
<link>https://news.google.com/rss/articles/CBMiAAA?oc=5</link><guid isPermaLink="false">CBMiAAA</guid>
<pubDate>Wed, 02 Dec 2026 00:26:34 GMT</pubDate>
<description>&lt;a href="x"&gt;Phát hiện&lt;/a&gt;</description><source url="https://laodong.vn">Laodong.vn</source></item>
<item><title>Không có link</title><guid isPermaLink="false">X</guid></item>
</channel></rss>""".encode("utf-8")


def test_build_news_url():
    assert build_news_url("bệnh viện", RssCfg()) == (
        "https://news.google.com/rss/search?q=b%E1%BB%87nh+vi%E1%BB%87n&hl=vi&gl=VN&ceid=VN:vi"
    )


def test_parse_news():
    assert parse_news(FIXTURE) == [
        NewsItem(
            guid="CBMiAAA",
            title="Phát hiện 21 bệnh nhân vắng mặt - Laodong.vn",
            google_url="https://news.google.com/rss/articles/CBMiAAA?oc=5",
            published_raw="Wed, 02 Dec 2026 00:26:34 GMT",
            source_name="Laodong.vn",
            source_url="https://laodong.vn",
            description='<a href="x">Phát hiện</a>',
        )
    ]


def test_fetch_news():
    seen = []

    def handler(req):
        seen.append(str(req.url))
        return httpx.Response(200, content=FIXTURE)

    client = httpx.Client(transport=httpx.MockTransport(handler))
    assert len(fetch_news(client, "bệnh viện", RssCfg(), sleep=lambda s: None)) == 1
    assert seen[0].startswith("https://news.google.com/rss/search?q=")

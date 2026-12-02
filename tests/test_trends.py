from datetime import datetime, timezone

import httpx

from trinhsat.trends import TrendNews, fetch_trends, parse_traffic, parse_trends

FIXTURE = """<?xml version="1.0" encoding="UTF-8"?>
<rss xmlns:atom="http://www.w3.org/2005/Atom" xmlns:ht="https://trends.google.com/trending/rss" version="2.0">
<channel><title>Daily Search Trends</title>
<item><title>Bệnh  Viện</title><ht:approx_traffic>2,000+</ht:approx_traffic>
<pubDate>Tue, 1 Dec 2026 20:50:00 -0800</pubDate>
<ht:news_item><ht:news_item_title>Tin A</ht:news_item_title><ht:news_item_url>https://vnexpress.net/a-1.html</ht:news_item_url><ht:news_item_source>VnExpress</ht:news_item_source></ht:news_item>
<ht:news_item><ht:news_item_title>Tin B</ht:news_item_title><ht:news_item_url> https://kenh14.vn/b.chn </ht:news_item_url><ht:news_item_source>Kenh14.vn</ht:news_item_source></ht:news_item>
</item>
<item><title>uefa</title><ht:approx_traffic>10K+</ht:approx_traffic><pubDate>Tue, 1 Dec 2026 19:00:00 -0800</pubDate></item>
<item><title>   </title></item>
</channel></rss>""".encode("utf-8")


def test_parse_traffic():
    assert parse_traffic("100+") == 100
    assert parse_traffic("2,000+") == 2000
    assert parse_traffic("10K+") == 10000
    assert parse_traffic("1.5K+") == 1500
    assert parse_traffic("2M+") == 2_000_000
    assert parse_traffic("") is None
    assert parse_traffic(None) is None
    assert parse_traffic("nhiều") is None


def test_parse_trends_items():
    items = parse_trends(FIXTURE)
    assert [i.term for i in items] == ["bệnh viện", "uefa"]
    first = items[0]
    assert first.traffic == 2000
    assert first.published == datetime(2026, 12, 2, 4, 50, tzinfo=timezone.utc)
    assert first.news == (
        TrendNews("https://vnexpress.net/a-1.html", "Tin A", "VnExpress"),
        TrendNews("https://kenh14.vn/b.chn", "Tin B", "Kenh14.vn"),
    )
    assert items[1].news == ()


def test_fetch_trends_uses_client():
    client = httpx.Client(transport=httpx.MockTransport(lambda req: httpx.Response(200, content=FIXTURE)))
    items = fetch_trends(client, "https://trends.google.com/trending/rss?geo=VN", sleep=lambda s: None)
    assert len(items) == 2

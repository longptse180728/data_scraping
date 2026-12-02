from trinhsat.extractor import extract

P = ("Giá vàng miếng SJC sáng nay tăng thêm 500.000 đồng mỗi lượng, lên mức 92,5 triệu đồng, "
     "theo bảng giá niêm yết của Công ty Vàng bạc Đá quý Sài Gòn tại Thành phố Hồ Chí Minh. ")
HTML = (
    "<html><head><title>Giá vàng</title>"
    '<link rel="canonical" href="https://vnexpress.net/bai-viet-1.html">'
    '<meta property="article:published_time" content="2026-12-02T08:30:00+07:00"></head>'
    "<body><nav>Trang chủ | Thời sự</nav><article><h1>Giá vàng hôm nay tăng mạnh</h1>"
    + "".join(f"<p>{P}Đoạn {i}.</p>" for i in range(5))
    + "</article><footer>Bản quyền</footer></body></html>"
)


def test_extract_article():
    ex = extract(HTML, "https://vnexpress.net/bai-viet-1.html")
    assert ex is not None
    assert "92,5 triệu đồng" in ex.text
    assert len(ex.text) > 300
    assert "Bản quyền" not in ex.text
    assert ex.title == "Giá vàng hôm nay tăng mạnh"
    assert ex.canonical == "https://vnexpress.net/bai-viet-1.html"
    assert ex.published_meta == "2026-12-02T08:30:00+07:00"
    assert ex.date_raw == "2026-12-02"


def _page(head_extra="", body_extra=""):
    return HTML.replace('<meta property="article:published_time" content="2026-12-02T08:30:00+07:00">', head_extra).replace(
        "<article>", "<article>" + body_extra)


def test_published_from_pubdate_meta():  # VnExpress
    ex = extract(_page('<meta content="2026-12-02T11:31:23+07:00" name="pubdate"/>'), "https://vnexpress.net/a.html")
    assert ex.published_meta == "2026-12-02T11:31:23+07:00"


def test_published_from_json_ld():  # VietNamNet, Dân trí
    ld = '<script type="application/ld+json">{"@type":"NewsArticle", "datePublished": "2026-12-01T20:45:00.000+07:00"}</script>'
    ex = extract(_page(ld), "https://vietnamnet.vn/a.html")
    assert ex.published_meta == "2026-12-01T20:45:00.000+07:00"


def test_published_from_time_element():
    ex = extract(_page(body_extra='<time class="x" datetime="2026-12-02 11:51">11:51</time>'), "https://dantri.com.vn/a.htm")
    assert ex.published_meta == "2026-12-02 11:51"


def test_extract_empty_page():
    assert extract("<html><body></body></html>", "https://a.vn/x") is None

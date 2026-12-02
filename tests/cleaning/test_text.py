import unicodedata

from trinhsat.cleaning.text import clean_text, strip_html, strip_source_suffix


def test_clean_text_nfc_whitespace_and_junk():
    raw = unicodedata.normalize("NFD", "Hà  Nội\u00a0mưa to.\r\n\r\nẢnh: Ngọc Thành\nXem thêm: Tin khác\n  Dòng\tcuối \u200b")
    assert clean_text(raw) == "Hà Nội mưa to.\nDòng cuối"


def test_clean_text_none():
    assert clean_text(None) == ""


def test_strip_html():
    assert clean_text(strip_html('<a href="x">Giá vàng</a>&nbsp;&nbsp;<font>VnExpress</font>')) == "Giá vàng VnExpress"
    assert strip_html(None) == ""


def test_strip_source_suffix():
    assert strip_source_suffix("Phát hiện 21 bệnh nhân - Laodong.vn", "Laodong.vn") == "Phát hiện 21 bệnh nhân"
    assert strip_source_suffix("A - B", None) == "A - B"
    assert strip_source_suffix("A - B", "C") == "A - B"

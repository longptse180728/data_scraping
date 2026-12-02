from decimal import Decimal as D

from trinhsat.cleaning.quantities import Quantity, extract_quantities, parse_vn_number


def test_parse_vn_number():
    assert parse_vn_number("1.234,5") == D("1234.5")
    assert parse_vn_number("1,234.5") == D("1234.5")
    assert parse_vn_number("500.000") == D("500000")
    assert parse_vn_number("2.500.000") == D("2500000")
    assert parse_vn_number("92,5") == D("92.5")
    assert parse_vn_number("2.5") == D("2.5")
    assert parse_vn_number("1,234,567") == D("1234567")
    assert parse_vn_number("15") == D("15")


def simple(qs):
    return [(q.kind, q.value, q.unit, q.currency) for q in qs]


def test_extract_mixed_sentence():
    text = ("Giá vàng lên 92,5 triệu đồng, tăng 500.000 đồng; doanh thu 2,5 triệu USD; "
            "quãng đường 120 km; giảm 3,5%; 3 triệu người; năm 2026 có 5 người.")
    assert simple(extract_quantities(text)) == [
        ("money", D("92500000"), None, "VND"),
        ("money", D("500000"), None, "VND"),
        ("money", D("2500000"), None, "USD"),
        ("measure", D("120000"), "m", None),
        ("percent", D("3.5"), "percent", None),
        ("number", D("3000000"), None, None),
    ]


def test_extract_more_units():
    assert simple(extract_quantities("15 tỷ đồng")) == [("money", D("15000000000"), None, "VND")]
    assert simple(extract_quantities("10 nghìn tỷ đồng")) == [("money", D("10000000000000"), None, "VND")]
    assert simple(extract_quantities("1.234,5 tấn")) == [("measure", D("1234500"), "kg", None)]
    assert simple(extract_quantities("$5 triệu")) == [("money", D("5000000"), None, "USD")]
    assert simple(extract_quantities("300 ha")) == [("measure", D("3000000"), "m2", None)]
    assert simple(extract_quantities("20 VNĐ và 3 €")) == [("money", D("20"), None, "VND"), ("money", D("3"), None, "EUR")]


def test_no_false_units():
    assert extract_quantities("3 giờ chiều, 5 mét vải, 15 đi bộ") == []


def test_raw_text_kept():
    assert extract_quantities("thu 15 tỷ đồng.")[0].raw_text == "15 tỷ đồng"

from datetime import datetime, timezone

from trinhsat.cleaning.dates import parse_date, pick_published

NOW = datetime(2026, 12, 2, 10, 0, tzinfo=timezone.utc)


def utc(*a):
    return datetime(*a, tzinfo=timezone.utc)


def test_formats():
    assert parse_date("Wed, 02 Dec 2026 00:26:34 GMT", NOW) == utc(2026, 12, 2, 0, 26, 34)
    assert parse_date("2026-12-02T08:30:00+07:00", NOW) == utc(2026, 12, 2, 1, 30)
    assert parse_date("2026-12-02T01:30:00Z", NOW) == utc(2026, 12, 2, 1, 30)
    assert parse_date("Thứ hai, 2/12/2026, 08:30 (GMT+7)", NOW) == utc(2026, 12, 2, 1, 30)
    assert parse_date("02/12/2026 08:30", NOW) == utc(2026, 12, 2, 1, 30)
    assert parse_date("2/12/2026 8h30", NOW) == utc(2026, 12, 2, 1, 30)
    assert parse_date("2026-12-02", NOW) == utc(2026, 12, 1, 17, 0)
    assert parse_date("01/12/2026", NOW) == utc(2026, 11, 30, 17, 0)


def test_relative():
    assert parse_date("2 giờ trước", NOW) == utc(2026, 12, 2, 8, 0)
    assert parse_date("30 phút trước", NOW) == utc(2026, 12, 2, 9, 30)
    assert parse_date("Hôm qua", NOW) == utc(2026, 12, 1, 10, 0)


def test_invalid():
    assert parse_date("2026-12-03T00:00:00+07:00", NOW) is None  # tương lai > 1 giờ
    assert parse_date("1999-01-01", NOW) is None
    assert parse_date("31/02/2026", NOW) is None
    assert parse_date("", NOW) is None
    assert parse_date(None, NOW) is None
    assert parse_date("không rõ", NOW) is None


def test_pick_published_first_valid():
    assert pick_published([None, "abc", "Wed, 02 Dec 2026 00:26:34 GMT", "2026-12-01"], NOW) == utc(2026, 12, 2, 0, 26, 34)
    assert pick_published([None, ""], NOW) is None

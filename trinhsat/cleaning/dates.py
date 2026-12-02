import re
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime

from trinhsat.textnorm import nfc

UTC = timezone.utc
VN_TZ = timezone(timedelta(hours=7))

_VN = re.compile(r"(\d{1,2})/(\d{1,2})/(\d{4})(?:\D{1,5}(\d{1,2})[:h](\d{2}))?")
_GMT = re.compile(r"GMT\s*([+-])\s*(\d{1,2})")
_REL = re.compile(r"(\d+)\s*(phút|giờ|tiếng|ngày|tuần)\s*trước")
_UNITS = {"phút": "minutes", "giờ": "hours", "tiếng": "hours", "ngày": "days", "tuần": "weeks"}


def _iso(s: str) -> datetime | None:
    try:
        return datetime.fromisoformat(s.replace("Z", "+00:00"))
    except ValueError:
        return None


def _vn(s: str) -> datetime | None:
    m = _VN.search(s)
    if not m:
        return None
    d, mo, y, h, mi = m.groups()
    try:
        dt = datetime(int(y), int(mo), int(d), int(h or 0), int(mi or 0))
    except ValueError:
        return None
    g = _GMT.search(s)
    if g:
        sign = 1 if g.group(1) == "+" else -1
        return dt.replace(tzinfo=timezone(sign * timedelta(hours=int(g.group(2)))))
    return dt.replace(tzinfo=VN_TZ)


def _rfc(s: str) -> datetime | None:
    try:
        return parsedate_to_datetime(s)
    except (TypeError, ValueError, IndexError):
        return None


def _relative(s: str, now: datetime) -> datetime | None:
    low = s.lower()
    if "hôm qua" in low:
        return now - timedelta(days=1)
    m = _REL.search(low)
    if m:
        return now - timedelta(**{_UNITS[m.group(2)]: int(m.group(1))})
    return None


def parse_date(raw: str | None, now: datetime) -> datetime | None:
    if raw is None or not str(raw).strip():
        return None
    s = nfc(str(raw)).strip()
    dt = _iso(s) or _vn(s) or _rfc(s) or _relative(s, now)
    if dt is None:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=VN_TZ)
    dt = dt.astimezone(UTC)
    if dt > now + timedelta(hours=1) or dt.year < 2000:
        return None
    return dt


def pick_published(candidates: list[str | None], now: datetime) -> datetime | None:
    for c in candidates:
        dt = parse_date(c, now)
        if dt is not None:
            return dt
    return None

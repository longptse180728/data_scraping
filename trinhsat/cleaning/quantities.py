import re
from dataclasses import dataclass
from decimal import Decimal

_NUM = r"\d{1,3}(?:[.,]\d{3})+(?:[.,]\d+)?|\d+(?:[.,]\d+)?"
_SCALE = r"nghìn tỷ|ngàn tỷ|nghìn tỉ|ngàn tỉ|nghìn|ngàn|triệu|tỷ|tỉ"
_CUR = r"đô la mỹ|đô la|nhân dân tệ|đồng|vnđ|vnd|usd|eur|euro|jpy|cny|yên|đ|₫|\$|€"
_UNIT = r"km²|km2|m²|m2|km|cm|ha|tấn|kg|%|m|g"
_Q = re.compile(
    rf"(?P<pre>[$€])?\s?(?P<num>{_NUM})\s?(?P<scale>{_SCALE})?\s?(?:(?P<cur>{_CUR})|(?P<unit>{_UNIT}))?(?![\w²])",
    re.IGNORECASE,
)

_SCALES = {"nghìn": Decimal(10) ** 3, "ngàn": Decimal(10) ** 3, "triệu": Decimal(10) ** 6,
           "tỷ": Decimal(10) ** 9, "tỉ": Decimal(10) ** 9}
_CURRENCIES = {"đ": "VND", "₫": "VND", "đồng": "VND", "vnđ": "VND", "vnd": "VND",
               "usd": "USD", "$": "USD", "đô la": "USD", "đô la mỹ": "USD",
               "eur": "EUR", "€": "EUR", "euro": "EUR", "yên": "JPY", "jpy": "JPY",
               "nhân dân tệ": "CNY", "cny": "CNY"}
_UNITS = {"km": ("m", Decimal(1000)), "m": ("m", Decimal(1)), "cm": ("m", Decimal("0.01")),
          "tấn": ("kg", Decimal(1000)), "kg": ("kg", Decimal(1)), "g": ("kg", Decimal("0.001")),
          "ha": ("m2", Decimal(10000)), "m2": ("m2", Decimal(1)), "m²": ("m2", Decimal(1)),
          "km2": ("m2", Decimal(1_000_000)), "km²": ("m2", Decimal(1_000_000)), "%": ("percent", Decimal(1))}


@dataclass(frozen=True)
class Quantity:
    kind: str
    value: Decimal
    unit: str | None
    currency: str | None
    raw_text: str


def parse_vn_number(s: str) -> Decimal:
    if "," in s and "." in s:
        if s.rfind(",") > s.rfind("."):
            s = s.replace(".", "").replace(",", ".")  # 1.234,5
        else:
            s = s.replace(",", "")  # 1,234.5
    elif "," in s:
        s = s.replace(",", "") if re.fullmatch(r"\d{1,3}(?:,\d{3}){2,}", s) else s.replace(",", ".")
    elif "." in s and re.fullmatch(r"\d{1,3}(?:\.\d{3})+", s):
        s = s.replace(".", "")
    return Decimal(s)


def _scale(word: str | None) -> Decimal:
    if not word:
        return Decimal(1)
    total = Decimal(1)
    for part in word.lower().split():
        total *= _SCALES[part]
    return total


def extract_quantities(text: str) -> list[Quantity]:
    out: list[Quantity] = []
    for m in _Q.finditer(text):
        pre, scale, cur, unit = m.group("pre"), m.group("scale"), m.group("cur"), m.group("unit")
        if not (pre or scale or cur or unit):
            continue
        value = parse_vn_number(m.group("num")) * _scale(scale)
        currency = _CURRENCIES.get((cur or pre or "").lower())
        if currency:
            out.append(Quantity("money", value, None, currency, m.group(0).strip()))
        elif unit:
            u, mult = _UNITS[unit.lower()]
            kind = "percent" if u == "percent" else "measure"
            out.append(Quantity(kind, value * mult, u, None, m.group(0).strip()))
        else:
            out.append(Quantity("number", value, None, None, m.group(0).strip()))
    return out

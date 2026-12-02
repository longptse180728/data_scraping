import re
import unicodedata

_WS = re.compile(r"\s+")


def nfc(s: str) -> str:
    return unicodedata.normalize("NFC", s)


def norm_term(s: str) -> str:
    """NFC + gộp khoảng trắng + bỏ khoảng trắng đầu/cuối + chữ thường."""
    return _WS.sub(" ", nfc(s)).strip().lower()

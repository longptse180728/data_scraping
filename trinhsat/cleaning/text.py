import re

import lxml.html

from trinhsat.textnorm import nfc

_CTRL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f\u200b\ufeff]")
_INLINE_WS = re.compile(r"[ \t\u00a0]+")
_JUNK = re.compile(
    r"^(?:(?:ảnh|nguồn ảnh|ảnh minh họa|ảnh minh hoạ|video)\s*:.*|xem thêm\b.*|tin liên quan\b.*)$",
    re.IGNORECASE,
)


def clean_text(s: str | None) -> str:
    if not s:
        return ""
    s = _CTRL.sub("", nfc(s)).replace("\r\n", "\n").replace("\r", "\n")
    lines = (_INLINE_WS.sub(" ", line).strip() for line in s.split("\n"))
    return "\n".join(line for line in lines if line and not _JUNK.match(line))


def strip_html(s: str | None) -> str:
    if not s:
        return ""
    try:
        return lxml.html.fromstring(f"<div>{s}</div>").text_content()
    except (ValueError, lxml.etree.ParserError):
        return re.sub(r"<[^>]+>", " ", s)


def strip_source_suffix(title: str, source: str | None) -> str:
    if source:
        suffix = " - " + source
        if title.endswith(suffix):
            return title[: -len(suffix)].rstrip()
    return title

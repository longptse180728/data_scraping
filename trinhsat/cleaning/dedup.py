import hashlib
import re
import unicodedata
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from trinhsat.textnorm import nfc

_DROP_PARAM = re.compile(r"^(?:utm_\w+|fbclid|gclid|oc)$", re.IGNORECASE)
_WS = re.compile(r"\s+")


def domain_of(u: str | None) -> str | None:
    if not u:
        return None
    host = (urlsplit(u).hostname or "").lower()
    return host[4:] if host.startswith("www.") else (host or None)


def canonical_url(u: str) -> str:
    p = urlsplit(u.strip())
    host = domain_of(u) or ""
    port = f":{p.port}" if p.port and p.port not in (80, 443) else ""
    query = urlencode([(k, v) for k, v in parse_qsl(p.query, keep_blank_values=True) if not _DROP_PARAM.match(k)])
    return urlunsplit(("https", host + port, p.path.rstrip("/"), query, ""))


def content_hash(body: str) -> str:
    t = nfc(body).lower()
    t = "".join(ch for ch in t if not unicodedata.category(ch).startswith("P"))
    t = _WS.sub(" ", t).strip()
    return hashlib.sha256(t.encode("utf-8")).hexdigest()

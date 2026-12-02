import logging
from urllib.parse import urlparse

log = logging.getLogger(__name__)


def is_google_news_url(url: str) -> bool:
    return (urlparse(url).hostname or "").endswith("news.google.com")


def _default_decoder(url: str):
    from googlenewsdecoder import gnewsdecoder

    return gnewsdecoder(url, interval=1)


def resolve(url: str, decoder=None) -> str | None:
    """Link Google News → link gốc. Link không phải Google trả nguyên. Thất bại → None."""
    if not is_google_news_url(url):
        return url
    try:
        res = (decoder or _default_decoder)(url)
    except Exception:
        log.warning("Giải mã link thất bại: %s", url, exc_info=True)
        return None
    if isinstance(res, dict) and res.get("success") and res.get("decoded_url"):
        return res["decoded_url"]
    return None

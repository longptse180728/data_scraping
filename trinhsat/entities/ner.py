import re
from collections import Counter

from trinhsat.textnorm import nfc

TYPE_MAP = {"PER": "PERSON", "ORG": "ORG", "LOC": "LOC"}

# Danh từ chung underthesea hay gắn nhãn khi đứng một mình (không phải tên riêng).
_GENERIC = {
    "bộ", "sở", "phòng", "ban", "cục", "vụ", "viện", "ủy ban", "uỷ ban", "hội", "đảng", "nhà nước", "chính phủ",
    "công ty", "công ty cổ phần", "công ty tnhh", "công ty trách nhiệm hữu hạn", "tập đoàn", "ngân hàng", "trường", "bệnh viện", "tòa án", "toà án", "quân đội", "cảnh sát", "công an",
    "tỉnh", "thành phố", "huyện", "quận", "xã", "phường", "thị xã", "thị trấn", "khu", "miền", "vùng",
    "ông", "bà", "anh", "chị", "em", "cô", "chú", "bác",
}
# Mốc thời gian và con số bị gắn nhãn thực thể.
_TIMEISH = re.compile(r"^(năm|tháng|ngày|thứ|tuần|quý|sáng|trưa|chiều|tối|đêm|hôm|đầu|cuối|giữa)(\s|$)|^\d", re.IGNORECASE)
_EDGE_PUNCT = " .,:;!?\"'()[]-–—…“”‘’"


def _clean_name(words: list[str]) -> str | None:
    name = nfc(" ".join(words).replace("_", " ")).strip(_EDGE_PUNCT)
    name = re.sub(r"\s+", " ", name)
    if len(name) < 2 or not re.search(r"[^\W\d_]", name):
        return None
    if name.lower() in _GENERIC or _TIMEISH.match(name):
        return None
    return name


def clean_entity_name(name: str) -> str | None:
    """Cùng bộ lọc với NER, dùng cho tên thực thể do AI trả về."""
    return _clean_name([name])


def spans_from_tags(tokens: list[tuple]) -> list[tuple[str, str]]:
    """Gộp nhãn BIO (phần tử cuối mỗi token) thành (tên, loại). Bỏ MISC, tên quá ngắn,
    danh từ chung đứng một mình, mốc thời gian và dấu câu thừa ở hai đầu."""
    out: list[tuple[str, str]] = []
    cur: str | None = None
    words: list[str] = []

    def flush():
        if cur in TYPE_MAP and words:
            name = _clean_name(words)
            if name:
                out.append((name, TYPE_MAP[cur]))

    for tok in tokens:
        word, tag = tok[0], tok[-1]
        if tag.startswith("B-"):
            flush()
            cur, words = tag[2:], [word]
        elif tag.startswith("I-") and cur == tag[2:] and words:
            words.append(word)
        else:
            flush()
            cur, words = None, []
    flush()
    return out


def extract_entities(text: str, max_chars: int = 5000, ner_fn=None, sent_fn=None) -> Counter:
    if ner_fn is None:
        from underthesea import ner as ner_fn
    if sent_fn is None:
        from underthesea import sent_tokenize as sent_fn
    counts: Counter = Counter()
    for sentence in sent_fn(text[:max_chars]):
        if sentence.strip():
            counts.update(spans_from_tags(ner_fn(sentence)))
    return counts

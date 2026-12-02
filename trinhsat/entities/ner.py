from collections import Counter

from trinhsat.textnorm import nfc

TYPE_MAP = {"PER": "PERSON", "ORG": "ORG", "LOC": "LOC"}


def spans_from_tags(tokens: list[tuple]) -> list[tuple[str, str]]:
    """Gộp nhãn BIO (phần tử cuối mỗi token) thành (tên, loại). Bỏ MISC và tên < 2 ký tự."""
    out: list[tuple[str, str]] = []
    cur: str | None = None
    words: list[str] = []

    def flush():
        if cur in TYPE_MAP and words:
            name = " ".join(words).replace("_", " ").strip()
            if len(name) >= 2:
                out.append((nfc(name), TYPE_MAP[cur]))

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

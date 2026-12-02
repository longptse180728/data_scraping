# Kế hoạch 3/4 — Sơ đồ tri thức (Implementation Plan)

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Từ `articles` sạch, dựng sơ đồ tri thức: vector ngữ nghĩa, phát hiện gần trùng, thực thể (underthesea + AI), liên kết bài–bài và thực thể–thực thể, độ nóng (báo chí + tìm kiếm) và tự mở rộng từ khóa.

**Architecture:** Hàm thuần (`graph`, `hotness`, `ner.spans_from_tags`, `llm` parse/budget, `expander`) được test độc lập. `Db` thêm các truy vấn pgvector/đồ thị; `entity_links`, `hotness`, `search_hotness` là materialized view làm mới cuối mỗi lượt. `Pipeline` thêm `step_enrich → step_ai → step_link → step_graph`, chỉ chạy khi có `embedder` (nên `--dry-run` và test cũ không đổi).

**Tech Stack:** pgvector (Supabase), sentence-transformers + `BAAI/bge-m3`, underthesea 9.5, Anthropic SDK (`claude-haiku-5-5`), pydantic 2, pytest.

**Spec:** `docs/superpowers/specs/2026-12-02-trinh-sat-design.md` (mục 9–12)

**Phụ thuộc:** Kế hoạch 1 và 2 đã xong.

## Global Constraints

- Windows 11, PowerShell, thư mục gốc `C:\Users\LENOVO\Desktop\Trinh Sát`, Python qua `.venv\Scripts\python`.
- Vector **1024 chiều**, chuẩn hóa độ dài 1 (cosine = tích vô hướng); đổi model phải viết migration đổi số chiều.
- Ngưỡng (từ `config.yaml`): gần trùng **0,95** trong **7 ngày**; liên quan để gọi AI **0,45**; ngữ nghĩa **0,80**, top-**10**; liên kết tối thiểu **0,25**, tối đa **15**/bài; `entity_links` chỉ giữ cặp có **≥ 2** bài chung.
- `strength = 0,5 × entity_score + 0,5 × semantic_score`; `idf(e) = max(0, ln(N / (1 + df)))`.
- `độ_nóng = n_articles × (1 + ln(n_sources))`, chỉ tính bài gốc (`duplicate_of IS NULL`).
- AI: ngân sách **300 lần gọi/ngày**; mỗi lần gọi `messages.create` tính là 1; sai schema thử lại 1 lần.
- Tự mở rộng: ≤ **5**/lượt, ≤ **10**/ngày, độ sâu ≤ **2**; `auto` tắt sau **7** ngày không có bài mới hoặc khi tổ tiên tắt; tối đa **60** từ khóa đang bật.
- **Khóa:** `ANTHROPIC_API_KEY` — **dừng lại hỏi người dùng** ở Task 7, không tự tạo.
- Mỗi commit kết thúc bằng dòng `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`.

---

## Cấu trúc file

| File | Trách nhiệm |
|---|---|
| `trinhsat/graph.py` | `idf`, `weighted_jaccard`, `LinkCandidate`, `select_links` |
| `trinhsat/hotness.py` | `hot_score`, `normalize` (đối chiếu với SQL) |
| `trinhsat/embeddings.py` | `BgeM3Embedder`, `to_pgvector`, `parse_pgvector`, `cosine`, `article_text` |
| `trinhsat/entities/__init__.py` | Đánh dấu gói |
| `trinhsat/entities/ner.py` | `spans_from_tags`, `extract_entities` |
| `trinhsat/entities/canonical.py` | `alias_norm` |
| `trinhsat/entities/llm.py` | Schema pydantic, prompt, `call_json`, `Budget`, `BudgetedLlm`, `AnthropicLlm` |
| `trinhsat/expander.py` | `pick_expansions`, `over_cap` |
| `sql/migrations/003_graph.sql` | pgvector, `entities`, `entity_aliases`, `mentions`, `article_links`, `ai_calls_daily`, 3 materialized view |
| `trinhsat/db.py` | Các hàm đồ thị (Task 6) |
| `trinhsat/run.py` | `step_enrich`, `step_ai`, `step_link`, `step_graph`, nối vào `main` |

---

### Task 1: Hàm chấm điểm liên kết và độ nóng

**Files:**
- Create: `trinhsat/graph.py`, `trinhsat/hotness.py`
- Test: `tests/test_graph.py`, `tests/test_hotness.py`

**Interfaces:**
- Produces: `idf(n_docs: int, df: int) -> float`; `weighted_jaccard(a: dict, b: dict) -> float`; `@dataclass(frozen=True) LinkCandidate(other_id, entity_score: float, semantic_score: float)` có thuộc tính `strength`; `select_links(cands: list[LinkCandidate], min_strength: float, max_n: int) -> list[LinkCandidate]`; `hot_score(n_articles: int, n_sources: int) -> float`; `normalize(scores: dict) -> dict`.

- [ ] **Step 1: Viết test thất bại**

`tests/test_graph.py`:
```python
import math

import pytest

from trinhsat.graph import LinkCandidate, idf, select_links, weighted_jaccard


def test_idf():
    assert idf(100, 9) == pytest.approx(math.log(10))
    assert idf(3, 2) == 0.0
    assert idf(3, 5) == 0.0
    assert idf(0, 0) == 0.0


def test_weighted_jaccard():
    a = {1: 2.0, 2: 1.0}
    b = {1: 2.0, 3: 1.0}
    assert weighted_jaccard(a, b) == pytest.approx(2.0 / 4.0)
    assert weighted_jaccard(a, a) == 1.0
    assert weighted_jaccard({}, b) == 0.0
    assert weighted_jaccard({1: 0.0}, {1: 0.0}) == 0.0


def test_select_links():
    cands = [LinkCandidate("x", 0.0, 0.9), LinkCandidate("y", 0.2, 0.1), LinkCandidate("z", 1.0, 0.85),
             LinkCandidate("w", 0.4, 0.2)]
    assert [c.other_id for c in select_links(cands, 0.25, 15)] == ["z", "x", "w"]
    assert [c.other_id for c in select_links(cands, 0.25, 1)] == ["z"]
    assert LinkCandidate("z", 1.0, 0.85).strength == pytest.approx(0.925)
```

`tests/test_hotness.py`:
```python
import math

import pytest

from trinhsat.hotness import hot_score, normalize


def test_hot_score():
    assert hot_score(10, 1) == 10
    assert hot_score(10, 5) == pytest.approx(10 * (1 + math.log(5)))
    assert hot_score(0, 0) == 0


def test_normalize():
    assert normalize({"a": 5.0, "b": 10.0}) == {"a": 0.5, "b": 1.0}
    assert normalize({}) == {}
    assert normalize({"a": 0.0}) == {"a": 0.0}
```

- [ ] **Step 2: Chạy test để thấy thất bại**

Run: `.venv\Scripts\python -m pytest tests/test_graph.py tests/test_hotness.py -v`
Expected: FAIL với `ModuleNotFoundError`.

- [ ] **Step 3: Viết code**

`trinhsat/graph.py`:
```python
import math
from dataclasses import dataclass


def idf(n_docs: int, df: int) -> float:
    if n_docs <= 0:
        return 0.0
    return max(0.0, math.log(n_docs / (1 + df)))


def weighted_jaccard(a: dict, b: dict) -> float:
    keys = a.keys() | b.keys()
    if not keys:
        return 0.0
    w = {**b, **a}
    union = sum(w[k] for k in keys)
    if union <= 0:
        return 0.0
    return sum(w[k] for k in a.keys() & b.keys()) / union


@dataclass(frozen=True)
class LinkCandidate:
    other_id: object
    entity_score: float
    semantic_score: float

    @property
    def strength(self) -> float:
        return 0.5 * self.entity_score + 0.5 * self.semantic_score


def select_links(cands: list[LinkCandidate], min_strength: float, max_n: int) -> list[LinkCandidate]:
    keep = [c for c in cands if c.strength >= min_strength]
    keep.sort(key=lambda c: (-c.strength, str(c.other_id)))
    return keep[:max_n]
```

`trinhsat/hotness.py`:
```python
import math


def hot_score(n_articles: int, n_sources: int) -> float:
    if n_articles <= 0 or n_sources <= 0:
        return 0.0
    return n_articles * (1 + math.log(n_sources))


def normalize(scores: dict) -> dict:
    top = max(scores.values(), default=0.0)
    return {k: (v / top if top else 0.0) for k, v in scores.items()}
```

- [ ] **Step 4: Chạy test để thấy thành công**

Run: `.venv\Scripts\python -m pytest tests/test_graph.py tests/test_hotness.py -v`
Expected: 5 passed.

- [ ] **Step 5: Commit**

```powershell
git add trinhsat/graph.py trinhsat/hotness.py tests/test_graph.py tests/test_hotness.py
git commit -m "feat: chấm điểm liên kết và độ nóng"
```

---

### Task 2: Vector ngữ nghĩa (bge-m3)

**Files:**
- Modify: `pyproject.toml` (thêm phụ thuộc)
- Create: `trinhsat/embeddings.py`
- Test: `tests/test_embeddings.py`

**Interfaces:**
- Produces: `class BgeM3Embedder(model_name="BAAI/bge-m3")` với `encode(texts: list[str]) -> list[list[float]]`; `to_pgvector(v) -> str`; `parse_pgvector(s: str) -> list[float]`; `cosine(a, b) -> float`; `article_text(title: str, body: str, max_chars: int = 2000) -> str`.

- [ ] **Step 1: Thêm phụ thuộc và cài**

Trong `pyproject.toml`, thêm 3 dòng vào cuối danh sách `dependencies`:
```toml
  "sentence-transformers>=3.0",
  "underthesea>=6.8",
  "anthropic>=0.40",
```
Run: `.venv\Scripts\python -m pip install -e ".[dev]"`
Expected: `Successfully installed ...` (tải torch, có thể mất vài phút).

- [ ] **Step 2: Viết test thất bại**

`tests/test_embeddings.py`:
```python
import pytest

from trinhsat.embeddings import article_text, cosine, parse_pgvector, to_pgvector


def test_pgvector_roundtrip():
    s = to_pgvector([0.5, -0.25, 1.0])
    assert s == "[0.500000,-0.250000,1.000000]"
    assert parse_pgvector(s) == [0.5, -0.25, 1.0]


def test_cosine():
    assert cosine([1, 0], [1, 0]) == pytest.approx(1.0)
    assert cosine([1, 0], [0, 1]) == pytest.approx(0.0)
    assert cosine([0, 0], [1, 0]) == 0.0


def test_article_text_truncates_body():
    assert article_text("Tiêu đề", "x" * 5000) == "Tiêu đề\n" + "x" * 2000


@pytest.mark.slow
def test_bge_m3_real():
    from trinhsat.embeddings import BgeM3Embedder

    e = BgeM3Embedder()
    a, b, c = e.encode(["Giá vàng tăng mạnh", "Giá vàng SJC tăng cao", "Đội tuyển bóng đá thắng"])
    assert len(a) == 1024
    assert cosine(a, b) > cosine(a, c)
```

- [ ] **Step 3: Chạy test để thấy thất bại**

Run: `.venv\Scripts\python -m pytest tests/test_embeddings.py -v -m "not slow"`
Expected: FAIL với `ModuleNotFoundError`.

- [ ] **Step 4: Viết code**

`trinhsat/embeddings.py`:
```python
import json
import math


class BgeM3Embedder:
    def __init__(self, model_name: str = "BAAI/bge-m3"):
        from sentence_transformers import SentenceTransformer

        self.model = SentenceTransformer(model_name)

    def encode(self, texts: list[str]) -> list[list[float]]:
        return self.model.encode(texts, normalize_embeddings=True, batch_size=8, show_progress_bar=False).tolist()


def to_pgvector(v) -> str:
    return "[" + ",".join(f"{float(x):.6f}" for x in v) + "]"


def parse_pgvector(s: str) -> list[float]:
    return [float(x) for x in json.loads(s)]


def cosine(a, b) -> float:
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    if na == 0 or nb == 0:
        return 0.0
    return sum(x * y for x, y in zip(a, b)) / (na * nb)


def article_text(title: str, body: str, max_chars: int = 2000) -> str:
    return f"{title}\n{body[:max_chars]}"
```

- [ ] **Step 5: Chạy test để thấy thành công**

Run: `.venv\Scripts\python -m pytest tests/test_embeddings.py -v -m "not slow"`
Expected: 3 passed.

Run (lần đầu tải model ~2 GB): `.venv\Scripts\python -m pytest tests/test_embeddings.py -v -m slow`
Expected: 1 passed.

- [ ] **Step 6: Commit**

```powershell
git add pyproject.toml trinhsat/embeddings.py tests/test_embeddings.py
git commit -m "feat: vector ngữ nghĩa bge-m3"
```

---

### Task 3: Nhận diện thực thể (underthesea) và chuẩn hóa bí danh

**Files:**
- Create: `trinhsat/entities/__init__.py`, `trinhsat/entities/ner.py`, `trinhsat/entities/canonical.py`
- Test: `tests/entities/__init__.py` (rỗng), `tests/entities/test_ner.py`, `tests/entities/test_canonical.py`

**Interfaces:**
- Produces: `TYPE_MAP`; `spans_from_tags(tokens: list[tuple]) -> list[tuple[str, str]]`; `extract_entities(text: str, max_chars: int = 5000, ner_fn=None, sent_fn=None) -> Counter[tuple[str, str]]`; `alias_norm(name: str) -> str`.

- [ ] **Step 1: Viết test thất bại**

`tests/entities/test_ner.py`:
```python
import pytest

from trinhsat.entities.ner import extract_entities, spans_from_tags

# Định dạng thật của underthesea 9.5: (từ, POS, chunk, NER)
SENT = [("Ông", "Nc", "B-NP", "O"), ("Nguyễn Văn An", "Np", "B-NP", "B-PER"), (",", "CH", "O", "O"),
        ("Công ty", "N", "B-NP", "B-ORG"), ("VinFast", "Np", "I-NP", "I-ORG"), ("đến", "V", "B-VP", "O"),
        ("Thành phố", "N", "B-NP", "B-LOC"), ("Hồ Chí Minh", "Np", "B-NP", "I-LOC"), (".", "CH", "O", "O")]


def test_spans_from_tags():
    assert spans_from_tags(SENT) == [("Nguyễn Văn An", "PERSON"), ("Công ty VinFast", "ORG"),
                                     ("Thành phố Hồ Chí Minh", "LOC")]


def test_spans_skip_misc_and_short():
    toks = [("X", "Np", "B-NP", "B-PER"), ("Euro", "Np", "B-NP", "B-MISC"), ("Hà_Nội", "Np", "B-NP", "B-LOC")]
    assert spans_from_tags(toks) == [("Hà Nội", "LOC")]


def test_extract_entities_counts_across_sentences():
    c = extract_entities("câu 1. câu 2.", ner_fn=lambda s: SENT, sent_fn=lambda t: ["câu 1.", "câu 2."])
    assert c[("Nguyễn Văn An", "PERSON")] == 2
    assert len(c) == 3


@pytest.mark.slow
def test_extract_entities_real_underthesea():
    c = extract_entities("Ông Nguyễn Văn An đã đến Thành phố Hồ Chí Minh hôm qua.")
    assert ("Nguyễn Văn An", "PERSON") in c
```

`tests/entities/test_canonical.py`:
```python
from trinhsat.entities.canonical import alias_norm


def test_alias_norm():
    assert alias_norm("TP.HCM") == alias_norm("tphcm") == "tphcm"
    assert alias_norm("  Thành   phố Hồ Chí Minh ") == "thành phố hồ chí minh"
```

- [ ] **Step 2: Chạy test để thấy thất bại**

Run: `.venv\Scripts\python -m pytest tests/entities -v -m "not slow"`
Expected: FAIL với `ModuleNotFoundError`.

- [ ] **Step 3: Viết code**

`trinhsat/entities/__init__.py`:
```python
"""Trích xuất và chuẩn hóa thực thể."""
```

`trinhsat/entities/ner.py`:
```python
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
```

`trinhsat/entities/canonical.py`:
```python
from trinhsat.textnorm import norm_term


def alias_norm(name: str) -> str:
    """Khóa so khớp bí danh: NFC, chữ thường, gộp khoảng trắng, bỏ dấu chấm."""
    return norm_term(name.replace(".", ""))
```

Tạo file rỗng `tests/entities/__init__.py`.

- [ ] **Step 4: Chạy test để thấy thành công**

Run: `.venv\Scripts\python -m pytest tests/entities -v`
Expected: 5 passed (gồm 1 test `slow` dùng underthesea thật).

- [ ] **Step 5: Commit**

```powershell
git add trinhsat/entities tests/entities
git commit -m "feat: nhận diện thực thể bằng underthesea"
```

---

### Task 4: AI — schema, prompt, ngân sách, client Anthropic

**Files:**
- Create: `trinhsat/entities/llm.py`
- Test: `tests/entities/test_llm.py`

**Interfaces:**
- Produces: `EntityOut`, `TopicsOut`, `CanonItem`, `CanonicalOut` (pydantic); `TOPICS_SYSTEM`, `CANON_SYSTEM`; `topics_prompt(title, body, max_chars=4000) -> str`; `canon_prompt(items: list[dict]) -> str`; `parse_json(text: str, model_cls)`; `call_json(llm, system: str, user: str, model_cls, retries: int = 1)` (trả model hoặc `None`); `class BudgetExhausted(Exception)`; `class Budget(used: int, limit: int)` với `left`, `take()`; `class BudgetedLlm(inner, budget, on_call)` với `complete(system, user) -> str`; `class AnthropicLlm(model, api_key=None, max_tokens=1500)` với `complete(system, user) -> str`.

- [ ] **Step 1: Viết test thất bại**

`tests/entities/test_llm.py`:
```python
import os

import pytest

from trinhsat.entities.llm import (CANON_SYSTEM, TOPICS_SYSTEM, Budget, BudgetedLlm, BudgetExhausted, CanonicalOut,
                                   TopicsOut, call_json, canon_prompt, parse_json, topics_prompt)


class Scripted:
    def __init__(self, *replies):
        self.replies = list(replies)
        self.calls = []

    def complete(self, system, user):
        self.calls.append(user)
        return self.replies.pop(0)


def test_parse_json_strips_fences_and_text():
    out = parse_json('Đây là kết quả:\n```json\n{"topics": ["Giá vàng"], "events": [], "entities": []}\n```', TopicsOut)
    assert out.topics == ["Giá vàng"]


def test_call_json_retries_once_then_succeeds():
    llm = Scripted('{"topics": "sai kiểu"}', '{"topics": ["Y tế"], "events": [], "entities": [{"name": "Bộ Y tế", "type": "ORG"}]}')
    out = call_json(llm, TOPICS_SYSTEM, "bài", TopicsOut)
    assert out.entities[0].name == "Bộ Y tế"
    assert len(llm.calls) == 2
    assert "không hợp lệ" in llm.calls[1]


def test_call_json_gives_up():
    llm = Scripted("không phải json", "vẫn không")
    assert call_json(llm, TOPICS_SYSTEM, "bài", TopicsOut) is None


def test_canonical_schema_rejects_bad_type():
    with pytest.raises(Exception):
        parse_json('{"canonical": [{"id": 1, "name": "X", "type": "CITY"}]}', CanonicalOut)


def test_budget():
    used = []
    b = Budget(used=299, limit=300)
    llm = BudgetedLlm(Scripted("a", "b"), b, lambda: used.append(1))
    assert llm.complete("s", "u") == "a"
    assert b.left == 0 and used == [1]
    with pytest.raises(BudgetExhausted):
        llm.complete("s", "u")


def test_prompts():
    assert topics_prompt("T", "x" * 9000).endswith("x" * 4000)
    assert '"TPHCM"' in canon_prompt([{"id": 1, "name": "TPHCM", "type": "LOC"}])
    assert "JSON" in CANON_SYSTEM and "JSON" in TOPICS_SYSTEM


@pytest.mark.slow
def test_anthropic_real():
    if not os.environ.get("ANTHROPIC_API_KEY"):
        pytest.skip("ANTHROPIC_API_KEY chưa đặt")
    from trinhsat.entities.llm import AnthropicLlm

    out = call_json(AnthropicLlm("claude-haiku-5-5"), TOPICS_SYSTEM,
                    topics_prompt("Giá vàng SJC tăng mạnh", "Giá vàng miếng SJC sáng nay tăng 500.000 đồng mỗi lượng tại TPHCM."),
                    TopicsOut)
    assert out is not None and out.topics
```

- [ ] **Step 2: Chạy test để thấy thất bại**

Run: `.venv\Scripts\python -m pytest tests/entities/test_llm.py -v -m "not slow"`
Expected: FAIL với `ModuleNotFoundError`.

- [ ] **Step 3: Viết code**

`trinhsat/entities/llm.py`:
```python
import json
import re
from typing import Literal

from pydantic import BaseModel, Field, ValidationError


class EntityOut(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    type: Literal["PERSON", "ORG", "LOC"]


class TopicsOut(BaseModel):
    topics: list[str] = Field(default_factory=list)
    events: list[str] = Field(default_factory=list)
    entities: list[EntityOut] = Field(default_factory=list)


class CanonItem(BaseModel):
    id: int
    name: str = Field(min_length=1, max_length=200)
    type: Literal["PERSON", "ORG", "LOC", "EVENT", "TOPIC"]


class CanonicalOut(BaseModel):
    canonical: list[CanonItem]


TOPICS_SYSTEM = """Bạn là hệ thống trích xuất thông tin từ tin tức tiếng Việt. Chỉ trả về JSON hợp lệ, không giải thích.
Schema: {"topics": [string], "events": [string], "entities": [{"name": string, "type": "PERSON" | "ORG" | "LOC"}]}
- topics: 1–3 chủ đề ngắn (tối đa 4 từ), ví dụ "Giá vàng", "Bóng đá", "Y tế".
- events: 0–2 sự kiện cụ thể, mỗi sự kiện tối đa 12 từ, nêu ai/cái gì làm gì.
- entities: người, tổ chức, địa danh quan trọng; dùng tên đầy đủ chính thức (ví dụ "Thành phố Hồ Chí Minh", không phải "TPHCM").
- Chỉ dùng thông tin có trong bài. Viết tiếng Việt có dấu."""

CANON_SYSTEM = """Bạn chuẩn hóa tên thực thể trong tin tức tiếng Việt. Chỉ trả về JSON hợp lệ, không giải thích.
Schema: {"canonical": [{"id": integer, "name": string, "type": "PERSON" | "ORG" | "LOC" | "EVENT" | "TOPIC"}]}
Với mỗi mục đầu vào, trả về đúng id đó kèm tên đầy đủ chuẩn và loại đúng. Ví dụ:
"TPHCM" → "Thành phố Hồ Chí Minh" (LOC); "Giám đốc Công ty VinFast" → "VinFast" (ORG); "Ronaldo" → "Cristiano Ronaldo" (PERSON).
Không thêm mục không có trong đầu vào. Viết tiếng Việt có dấu."""

_FENCE = re.compile(r"```(?:json)?")


def topics_prompt(title: str, body: str, max_chars: int = 4000) -> str:
    return f"Tiêu đề: {title}\n\nNội dung:\n{body[:max_chars]}"


def canon_prompt(items: list[dict]) -> str:
    return json.dumps({"items": items}, ensure_ascii=False)


def parse_json(text: str, model_cls):
    t = _FENCE.sub("", text)
    start, end = t.find("{"), t.rfind("}")
    if start < 0 or end < start:
        raise ValueError("không tìm thấy JSON")
    return model_cls.model_validate_json(t[start : end + 1])


def call_json(llm, system: str, user: str, model_cls, retries: int = 1):
    msg = user
    for _ in range(retries + 1):
        text = llm.complete(system, msg)
        try:
            return parse_json(text, model_cls)
        except (ValidationError, ValueError) as e:
            msg = f"{user}\n\nLần trước bạn trả về JSON không hợp lệ ({str(e)[:300]}). Hãy trả lại đúng schema."
    return None


class BudgetExhausted(Exception):
    pass


class Budget:
    def __init__(self, used: int, limit: int):
        self.used = used
        self.limit = limit

    @property
    def left(self) -> int:
        return max(0, self.limit - self.used)

    def take(self) -> None:
        if self.left <= 0:
            raise BudgetExhausted()
        self.used += 1


class BudgetedLlm:
    def __init__(self, inner, budget: Budget, on_call):
        self.inner = inner
        self.budget = budget
        self.on_call = on_call

    def complete(self, system: str, user: str) -> str:
        self.budget.take()
        self.on_call()
        return self.inner.complete(system, user)


class AnthropicLlm:
    def __init__(self, model: str, api_key: str | None = None, max_tokens: int = 1500):
        import anthropic

        self.client = anthropic.Anthropic(api_key=api_key, max_retries=2)
        self.model = model
        self.max_tokens = max_tokens

    def complete(self, system: str, user: str) -> str:
        msg = self.client.messages.create(model=self.model, max_tokens=self.max_tokens, system=system,
                                          messages=[{"role": "user", "content": user}])
        return "".join(b.text for b in msg.content if getattr(b, "type", "") == "text")
```

- [ ] **Step 4: Chạy test để thấy thành công**

Run: `.venv\Scripts\python -m pytest tests/entities/test_llm.py -v -m "not slow"`
Expected: 6 passed.

- [ ] **Step 5: Commit**

```powershell
git add trinhsat/entities/llm.py tests/entities/test_llm.py
git commit -m "feat: schema, prompt và ngân sách gọi AI"
```

---

### Task 5: Tự mở rộng từ khóa (hàm thuần)

**Files:**
- Create: `trinhsat/expander.py`
- Test: `tests/test_expander.py`

**Interfaces:**
- Consumes: `norm_term` (P1), `order_keywords` (P1).
- Produces: `pick_expansions(cands: list[dict], existing_terms: set[str], per_run: int, remaining_today: int, max_depth: int) -> list[dict]` (mỗi phần tử `{"term", "parent_id", "depth"}`); `over_cap(rows: list[dict], cap: int) -> list[int]`. `cands` có khóa `name`, `keyword_id`, `keyword_depth`, đã sắp theo độ nóng giảm dần.

- [ ] **Step 1: Viết test thất bại**

`tests/test_expander.py`:
```python
from trinhsat.expander import over_cap, pick_expansions


def c(name, kid, depth):
    return {"name": name, "keyword_id": kid, "keyword_depth": depth}


def test_pick_expansions_rules():
    cands = [c("Real Madrid", 1, 0), c("real  madrid", 2, 1), c("UEFA", 1, 0), c("Mbappé", 3, 2),
             c("Champions League", 1, 0), c("Bernabéu", 1, 0)]
    picks = pick_expansions(cands, {"uefa"}, per_run=5, remaining_today=10, max_depth=2)
    assert picks == [
        {"term": "real madrid", "parent_id": 1, "depth": 1},
        {"term": "champions league", "parent_id": 1, "depth": 1},
        {"term": "bernabéu", "parent_id": 1, "depth": 1},
    ]


def test_pick_expansions_limits():
    cands = [c(f"e{i}", 1, 0) for i in range(10)]
    assert len(pick_expansions(cands, set(), per_run=5, remaining_today=3, max_depth=2)) == 3
    assert pick_expansions(cands, set(), per_run=5, remaining_today=0, max_depth=2) == []
    assert len(pick_expansions(cands, set(), per_run=5, remaining_today=10, max_depth=2)) == 5


def row(id, origin, depth, traffic=0):
    return {"id": id, "term": f"k{id}", "depth": depth, "origin": origin, "pinned_manual": origin == "manual",
            "root_traffic": traffic, "last_called_at": None}


def test_over_cap_drops_lowest_priority_auto_only():
    rows = [row(1, "trend", 0, 500), row(2, "auto", 1, 500), row(3, "auto", 2, 500), row(4, "manual", 0),
            row(5, "auto", 1, 100)]
    assert over_cap(rows, 5) == []
    assert over_cap(rows, 3) == [3, 5]
    assert over_cap([row(1, "trend", 0), row(2, "trend", 0)], 1) == []
```

- [ ] **Step 2: Chạy test để thấy thất bại**

Run: `.venv\Scripts\python -m pytest tests/test_expander.py -v`
Expected: FAIL với `ModuleNotFoundError`.

- [ ] **Step 3: Viết code**

`trinhsat/expander.py`:
```python
from trinhsat.keywords import order_keywords
from trinhsat.textnorm import norm_term


def pick_expansions(cands: list[dict], existing_terms: set[str], per_run: int, remaining_today: int,
                    max_depth: int) -> list[dict]:
    limit = max(0, min(per_run, remaining_today))
    seen = set(existing_terms)
    out: list[dict] = []
    for cand in cands:
        if len(out) >= limit:
            break
        term = norm_term(cand["name"])
        depth = cand["keyword_depth"] + 1
        if not term or term in seen or depth > max_depth:
            continue
        seen.add(term)
        out.append({"term": term, "parent_id": cand["keyword_id"], "depth": depth})
    return out


def over_cap(rows: list[dict], cap: int) -> list[int]:
    """Id các từ khóa 'auto' ưu tiên thấp nhất cần tắt để số đang bật ≤ cap."""
    excess = len(rows) - cap
    if excess <= 0:
        return []
    drop: list[int] = []
    for r in reversed(order_keywords(rows, len(rows))):
        if len(drop) >= excess:
            break
        if r["origin"] == "auto":
            drop.append(r["id"])
    return drop
```

- [ ] **Step 4: Chạy test để thấy thành công**

Run: `.venv\Scripts\python -m pytest tests/test_expander.py -v`
Expected: 3 passed.

- [ ] **Step 5: Commit**

```powershell
git add trinhsat/expander.py tests/test_expander.py
git commit -m "feat: chọn từ khóa mở rộng và giới hạn số từ khóa"
```

---

### Task 6: Schema đồ thị + truy vấn trong `Db`

**Files:**
- Create: `sql/migrations/003_graph.sql`
- Modify: `trinhsat/db.py` (thêm các hàm đồ thị)
- Test: `tests/test_db_graph.py`

**Interfaces:**
- Consumes: `to_pgvector`, `parse_pgvector` (Task 2), `alias_norm` (Task 3), `idf` (Task 1), `LinkCandidate` (Task 1).
- Produces (hàm mới của `Db`):
  - `articles_to_enrich(limit) -> list[dict]` (id, title, body, published_at, duplicate_of)
  - `set_embedding(aid, vec)`; `nearest_original(aid, vec, published_at, window_days) -> tuple | None` (`(id, cosine)`); `set_near_duplicate(aid, orig_id, score)`
  - `resolve_entity(name, type) -> int`; `replace_ner_mentions(aid, counts: Counter)`; `clear_mentions(aid)`; `add_llm_mentions(aid, items: list[tuple[str, str]])`
  - `set_article_status(aid, status)`; `set_ai_status(aid, status)`
  - `pending_entities(limit) -> list[dict]`; `apply_canonical(entity_id, name, type) -> int`; `mark_entities_done(ids)`
  - `ai_calls_today(day) -> int`; `add_ai_call(day)`
  - `articles_for_ai(limit) -> list[dict]` (id, title, body, embedding: list[float])
  - `keywords_missing_embedding() -> list[dict]`; `set_keyword_embedding(kid, vec)`; `seed_embeddings() -> list[list[float]]`
  - `articles_to_link(limit) -> list[dict]` (id, duplicate_of); `semantic_neighbors(aid, top_k) -> dict`; `entity_neighbors(aid, limit=50) -> list`; `entity_weights(ids) -> dict`; `replace_article_links(aid, links: list[LinkCandidate])`
  - `refresh_graph_views()`; `expansion_candidates(limit=200) -> list[dict]`; `keyword_terms() -> set[str]`; `auto_created_on(day) -> int`; `add_auto_keyword(term, parent_id, depth) -> bool`; `apply_auto_lifecycle(now, inactive_days)`; `deactivate_keywords(ids)`

- [ ] **Step 1: Viết migration**

`sql/migrations/003_graph.sql`:
```sql
CREATE EXTENSION IF NOT EXISTS vector WITH SCHEMA extensions;

ALTER TABLE articles ADD COLUMN embedding vector(1024);
ALTER TABLE keywords ADD COLUMN embedding vector(1024);
CREATE INDEX articles_embedding_hnsw ON articles USING hnsw (embedding vector_cosine_ops);

CREATE TABLE entities (
  id                bigserial PRIMARY KEY,
  name              text NOT NULL,
  type              text NOT NULL CHECK (type IN ('PERSON', 'ORG', 'LOC', 'EVENT', 'TOPIC')),
  canonical_status  text NOT NULL DEFAULT 'pending' CHECK (canonical_status IN ('pending', 'done')),
  created_at        timestamptz NOT NULL DEFAULT now(),
  UNIQUE (name, type)
);

CREATE TABLE entity_aliases (
  alias_norm  text PRIMARY KEY,
  entity_id   bigint NOT NULL REFERENCES entities(id) ON DELETE CASCADE
);
CREATE INDEX entity_aliases_entity_idx ON entity_aliases(entity_id);

CREATE TABLE mentions (
  article_id  uuid NOT NULL REFERENCES articles(id) ON DELETE CASCADE,
  entity_id   bigint NOT NULL REFERENCES entities(id) ON DELETE CASCADE,
  count       smallint NOT NULL DEFAULT 1,
  source      text NOT NULL CHECK (source IN ('ner', 'llm')),
  confidence  real NOT NULL,
  PRIMARY KEY (article_id, entity_id)
);
CREATE INDEX mentions_entity_idx ON mentions(entity_id);

CREATE TABLE article_links (
  a_id            uuid NOT NULL REFERENCES articles(id) ON DELETE CASCADE,
  b_id            uuid NOT NULL REFERENCES articles(id) ON DELETE CASCADE,
  entity_score    real NOT NULL,
  semantic_score  real NOT NULL,
  strength        real NOT NULL,
  PRIMARY KEY (a_id, b_id),
  CHECK (a_id < b_id)
);
CREATE INDEX article_links_b_idx ON article_links(b_id);

CREATE TABLE ai_calls_daily (
  day    date PRIMARY KEY,
  calls  int NOT NULL DEFAULT 0
);

CREATE MATERIALIZED VIEW entity_links AS
SELECT m1.entity_id AS a_id, m2.entity_id AS b_id, count(*)::int AS co_articles
FROM mentions m1
JOIN mentions m2 ON m2.article_id = m1.article_id AND m1.entity_id < m2.entity_id
JOIN articles a ON a.id = m1.article_id AND a.duplicate_of IS NULL
GROUP BY m1.entity_id, m2.entity_id
HAVING count(*) >= 2;
CREATE UNIQUE INDEX entity_links_pk ON entity_links(a_id, b_id);

CREATE MATERIALIZED VIEW hotness AS
WITH w(time_window, span) AS (
  VALUES ('24h', interval '24 hours'), ('7d', interval '7 days'), ('30d', interval '30 days')
),
base AS (
  SELECT w.time_window, m.entity_id,
         count(DISTINCT a.id) AS n_articles,
         count(DISTINCT a.source_domain) AS n_sources
  FROM w
  JOIN articles a ON a.published_at >= now() - w.span AND a.duplicate_of IS NULL
  JOIN mentions m ON m.article_id = a.id
  GROUP BY w.time_window, m.entity_id
),
scored AS (
  SELECT *, n_articles * (1 + ln(greatest(n_sources, 1))) AS score FROM base
)
SELECT entity_id, time_window, n_articles::int, n_sources::int, score::real,
       (score / nullif(max(score) OVER (PARTITION BY time_window), 0))::real AS score_norm
FROM scored;
CREATE UNIQUE INDEX hotness_pk ON hotness(entity_id, time_window);

CREATE MATERIALIZED VIEW search_hotness AS
WITH w(time_window, span) AS (
  VALUES ('24h', interval '24 hours'), ('7d', interval '7 days'), ('30d', interval '30 days')
),
base AS (
  SELECT w.time_window, s.keyword_id, max(s.approx_traffic) AS max_traffic
  FROM w JOIN trend_snapshots s ON s.seen_at >= now() - w.span
  GROUP BY w.time_window, s.keyword_id
)
SELECT b.keyword_id, ea.entity_id, b.time_window, b.max_traffic::int,
       (b.max_traffic::real / nullif(max(b.max_traffic) OVER (PARTITION BY b.time_window), 0))::real AS score_norm
FROM base b
JOIN keywords k ON k.id = b.keyword_id
LEFT JOIN entity_aliases ea ON ea.alias_norm = replace(k.term, '.', '');
CREATE UNIQUE INDEX search_hotness_pk ON search_hotness(keyword_id, time_window);

ALTER TABLE entities ENABLE ROW LEVEL SECURITY;
ALTER TABLE entity_aliases ENABLE ROW LEVEL SECURITY;
ALTER TABLE mentions ENABLE ROW LEVEL SECURITY;
ALTER TABLE article_links ENABLE ROW LEVEL SECURITY;
ALTER TABLE ai_calls_daily ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON entity_links, hotness, search_hotness FROM PUBLIC;
DO $$ BEGIN
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'anon') THEN
    REVOKE ALL ON entity_links, hotness, search_hotness FROM anon, authenticated;
  END IF;
END $$;
```

> Materialized view không có RLS, nên phải thu hồi quyền của `anon`/`authenticated` (Supabase mặc định cấp). Trang web đọc qua hàm RPC ở Kế hoạch 4.

- [ ] **Step 2: Viết test thất bại**

`tests/test_db_graph.py`:
```python
from collections import Counter
from datetime import datetime, timedelta, timezone

import pytest

from trinhsat.cleaning.pipeline import CleanArticle
from trinhsat.db import Db
from trinhsat.feeds import NewsItem
from trinhsat.graph import LinkCandidate

pytestmark = pytest.mark.db
NOW = datetime.now(timezone.utc)


def vec(*head):
    v = [0.0] * 1024
    for i, x in enumerate(head):
        v[i] = x
    return v


def make_articles(db, n):
    k = db.upsert_trend("vàng", 500, NOW)
    for i in range(n):
        db.insert_raw_news(k, NewsItem(f"g{i}", "t", f"https://news.google.com/{i}", None, None, None, None))
    ids = []
    for i, r in enumerate(db.pending_raw(100)):
        db.save_fetch(r["id"], status="ok")
        art = CleanArticle(url=f"https://s{i}.vn/a", url_is_google=False, title=f"T{i}", body=f"nội dung {i} " * 40,
                           description="", source_domain=f"s{i}.vn", source_name=f"S{i}", author=None,
                           image_url=None, published_at=NOW - timedelta(hours=n - i), content_hash=f"h{i}",
                           has_fulltext=True)
        db.save_article(r["id"], art)
    for row in db.articles_to_enrich(100):
        ids.append(row["id"])
    return k, ids


def test_embedding_and_near_duplicate(pg):
    db = Db(pg)
    _, (a, b, c) = make_articles(db, 3)
    db.set_embedding(a, vec(1.0))
    db.set_embedding(b, vec(0.0, 1.0))
    near = db.nearest_original(c, vec(1.0), NOW, 7)
    assert near[0] == a and near[1] == pytest.approx(1.0)
    db.set_near_duplicate(c, a, near[1])
    assert pg.execute("SELECT duplicate_of FROM articles WHERE id=%s", (c,)).fetchone()["duplicate_of"] == a


def test_entities_mentions_and_canonical_merge(pg):
    db = Db(pg)
    _, (a, b) = make_articles(db, 2)
    db.replace_ner_mentions(a, Counter({("TPHCM", "LOC"): 2, ("VinFast", "ORG"): 1}))
    db.replace_ner_mentions(b, Counter({("Thành phố Hồ Chí Minh", "LOC"): 1}))
    pending = {p["name"]: p["id"] for p in db.pending_entities(10)}
    assert set(pending) == {"TPHCM", "VinFast", "Thành phố Hồ Chí Minh"}
    final = db.apply_canonical(pending["TPHCM"], "Thành phố Hồ Chí Minh", "LOC")
    assert final == pending["Thành phố Hồ Chí Minh"]
    db.mark_entities_done(list(pending.values()))
    assert db.pending_entities(10) == []
    assert db.resolve_entity("TP.HCM", "LOC") == final
    m = pg.execute("SELECT article_id, count FROM mentions WHERE entity_id=%s ORDER BY count", (final,)).fetchall()
    assert [r["count"] for r in m] == [1, 2]
    db.add_llm_mentions(a, [("Giá vàng", "TOPIC"), ("VinFast", "ORG")])
    rows = pg.execute("SELECT e.name, m.source FROM mentions m JOIN entities e ON e.id=m.entity_id"
                      " WHERE m.article_id=%s ORDER BY e.name", (a,)).fetchall()
    assert [(r["name"], r["source"]) for r in rows] == [("Giá vàng", "llm"), ("Thành phố Hồ Chí Minh", "ner"),
                                                         ("VinFast", "llm")]


def test_links_weights_and_views(pg):
    db = Db(pg)
    k, (a, b, c) = make_articles(db, 3)
    for aid, v in ((a, vec(1.0)), (b, vec(0.9, 0.1)), (c, vec(0.0, 1.0))):
        db.set_embedding(aid, v)
    for aid in (a, b):
        db.replace_ner_mentions(aid, Counter({("SJC", "ORG"): 1, ("Hà Nội", "LOC"): 1}))
    db.replace_ner_mentions(c, Counter({("Chợ Rẫy", "LOC"): 1}))
    sem = db.semantic_neighbors(a, 10)
    assert sem[b] > 0.99 and sem[c] < 0.01
    assert db.entity_neighbors(a) == [b]
    w = db.entity_weights([a, b])
    assert set(w[a]) == set(w[b]) and len(w[a]) == 2
    db.replace_article_links(a, [LinkCandidate(b, 0.0, sem[b])])
    db.replace_article_links(b, [LinkCandidate(a, 0.1, sem[b])])
    rows = pg.execute("SELECT a_id, b_id, entity_score FROM article_links").fetchall()
    assert len(rows) == 1 and rows[0]["entity_score"] == pytest.approx(0.1)
    db.refresh_graph_views()
    hot = pg.execute("SELECT e.name, h.n_articles, h.n_sources, h.score_norm FROM hotness h"
                     " JOIN entities e ON e.id=h.entity_id WHERE time_window='24h' ORDER BY e.name").fetchall()
    assert [(r["name"], r["n_articles"], r["n_sources"]) for r in hot] == [("Chợ Rẫy", 1, 1), ("Hà Nội", 2, 2), ("SJC", 2, 2)]
    assert max(r["score_norm"] for r in hot) == pytest.approx(1.0)
    assert pg.execute("SELECT co_articles FROM entity_links").fetchone()["co_articles"] == 2
    sh = pg.execute("SELECT max_traffic, score_norm FROM search_hotness WHERE keyword_id=%s AND time_window='24h'",
                    (k,)).fetchone()
    assert sh["max_traffic"] == 500 and sh["score_norm"] == pytest.approx(1.0)


def test_ai_bookkeeping_and_keywords(pg):
    db = Db(pg)
    k, (a,) = make_articles(db, 1)
    day = NOW.date()
    assert db.ai_calls_today(day) == 0
    db.add_ai_call(day)
    db.add_ai_call(day)
    assert db.ai_calls_today(day) == 2
    db.set_embedding(a, vec(1.0))
    db.set_article_status(a, "enriched")
    assert [r["id"] for r in db.articles_for_ai(10)] == [a]
    db.set_ai_status(a, "done")
    assert db.articles_for_ai(10) == []
    assert db.keywords_missing_embedding() == [{"id": k, "term": "vàng"}]
    db.set_keyword_embedding(k, vec(1.0))
    assert db.seed_embeddings()[0][0] == pytest.approx(1.0)
    db.replace_ner_mentions(a, Counter({("SJC", "ORG"): 1}))
    db.refresh_graph_views()
    cands = db.expansion_candidates()
    assert cands[0]["name"] == "SJC" and cands[0]["keyword_id"] == k and cands[0]["keyword_depth"] == 0
    assert db.add_auto_keyword("sjc", k, 1) is True
    assert db.add_auto_keyword("sjc", k, 1) is False
    assert db.auto_created_on(day) == 1
    assert "sjc" in db.keyword_terms()
    db.deactivate_keywords([k])
    db.apply_auto_lifecycle(NOW, 7)
    assert pg.execute("SELECT active FROM keywords WHERE term='sjc'").fetchone()["active"] is False
```

- [ ] **Step 3: Chạy test để thấy thất bại**

Run: `.venv\Scripts\python -m pytest tests/test_db_graph.py -v -m db`
Expected: FAIL với `AttributeError: 'Db' object has no attribute 'articles_to_enrich'`.

- [ ] **Step 4: Viết code**

Thêm vào đầu `trinhsat/db.py` (cùng các import hiện có):
```python
from trinhsat.embeddings import parse_pgvector, to_pgvector
from trinhsat.entities.canonical import alias_norm
from trinhsat.graph import idf
```

Thêm các hàm sau vào cuối class `Db`:
```python
    # --- đồ thị (Kế hoạch 3) ---
    def articles_to_enrich(self, limit: int) -> list[dict]:
        return self._all(
            "SELECT id, title, body, published_at, duplicate_of FROM articles WHERE status = 'cleaned'"
            " ORDER BY published_at, created_at LIMIT %s",
            (limit,),
        )

    def set_embedding(self, aid, vec) -> None:
        self.conn.execute("UPDATE articles SET embedding = %s::vector WHERE id = %s", (to_pgvector(vec), aid))

    def nearest_original(self, aid, vec, published_at, window_days: int):
        row = self._one(
            "SELECT id, 1 - (embedding <=> %(v)s::vector) AS cos FROM articles"
            " WHERE id <> %(id)s AND duplicate_of IS NULL AND embedding IS NOT NULL"
            " AND published_at BETWEEN %(p)s - make_interval(days => %(d)s) AND %(p)s"
            " ORDER BY embedding <=> %(v)s::vector LIMIT 1",
            {"v": to_pgvector(vec), "id": aid, "p": published_at, "d": window_days},
        )
        return (row["id"], float(row["cos"])) if row else None

    def set_near_duplicate(self, aid, orig_id, score) -> None:
        self.conn.execute("UPDATE articles SET duplicate_of = %s, near_dup_score = %s WHERE id = %s",
                          (orig_id, score, aid))

    def resolve_entity(self, name: str, type_: str) -> int:
        key = alias_norm(name)
        row = self._one("SELECT entity_id FROM entity_aliases WHERE alias_norm = %s", (key,))
        if row:
            return row["entity_id"]
        status = "done" if type_ in ("TOPIC", "EVENT") else "pending"
        eid = self._one(
            "INSERT INTO entities(name, type, canonical_status) VALUES (%s, %s, %s)"
            " ON CONFLICT (name, type) DO UPDATE SET name = EXCLUDED.name RETURNING id",
            (name, type_, status),
        )["id"]
        self.conn.execute("INSERT INTO entity_aliases(alias_norm, entity_id) VALUES (%s, %s) ON CONFLICT DO NOTHING",
                          (key, eid))
        return eid

    def _upsert_mention(self, aid, eid, count, source, confidence) -> None:
        self.conn.execute(
            "INSERT INTO mentions(article_id, entity_id, count, source, confidence) VALUES (%s, %s, %s, %s, %s)"
            " ON CONFLICT (article_id, entity_id) DO UPDATE SET count = mentions.count + EXCLUDED.count,"
            " source = CASE WHEN EXCLUDED.source = 'llm' THEN 'llm' ELSE mentions.source END,"
            " confidence = greatest(mentions.confidence, EXCLUDED.confidence)",
            (aid, eid, count, source, confidence),
        )

    def replace_ner_mentions(self, aid, counts) -> None:
        with self.conn.transaction():
            self.conn.execute("DELETE FROM mentions WHERE article_id = %s AND source = 'ner'", (aid,))
            for (name, type_), n in counts.items():
                self._upsert_mention(aid, self.resolve_entity(name, type_), min(n, 32767), "ner", 0.6)

    def clear_mentions(self, aid) -> None:
        self.conn.execute("DELETE FROM mentions WHERE article_id = %s", (aid,))

    def add_llm_mentions(self, aid, items) -> None:
        with self.conn.transaction():
            for name, type_ in items:
                if name and name.strip():
                    self._upsert_mention(aid, self.resolve_entity(name.strip(), type_), 1, "llm", 0.9)

    def set_article_status(self, aid, status: str) -> None:
        self.conn.execute("UPDATE articles SET status = %s, updated_at = now() WHERE id = %s", (status, aid))

    def set_ai_status(self, aid, status: str) -> None:
        # Bài đã có kết quả AI → đưa về 'enriched' để bước liên kết tính lại với thực thể mới.
        self.conn.execute(
            "UPDATE articles SET ai_status = %s,"
            " status = CASE WHEN %s = 'done' AND status = 'linked' THEN 'enriched' ELSE status END WHERE id = %s",
            (status, status, aid),
        )

    def pending_entities(self, limit: int) -> list[dict]:
        return self._all(
            "SELECT id, name, type FROM entities WHERE canonical_status = 'pending'"
            " AND type IN ('PERSON', 'ORG', 'LOC') ORDER BY id LIMIT %s",
            (limit,),
        )

    def apply_canonical(self, entity_id: int, name: str, type_: str) -> int:
        with self.conn.transaction():
            target = self._one("SELECT id FROM entities WHERE name = %s AND type = %s", (name, type_))
            if target and target["id"] != entity_id:
                final = target["id"]
                self.conn.execute(
                    "INSERT INTO mentions(article_id, entity_id, count, source, confidence)"
                    " SELECT article_id, %s, count, source, confidence FROM mentions WHERE entity_id = %s"
                    " ON CONFLICT (article_id, entity_id) DO UPDATE SET count = mentions.count + EXCLUDED.count,"
                    " confidence = greatest(mentions.confidence, EXCLUDED.confidence)",
                    (final, entity_id),
                )
                self.conn.execute("DELETE FROM mentions WHERE entity_id = %s", (entity_id,))
                self.conn.execute("UPDATE entity_aliases SET entity_id = %s WHERE entity_id = %s", (final, entity_id))
                self.conn.execute("DELETE FROM entities WHERE id = %s", (entity_id,))
                self.conn.execute("UPDATE entities SET canonical_status = 'done' WHERE id = %s", (final,))
            else:
                final = entity_id
                self.conn.execute("UPDATE entities SET name = %s, type = %s, canonical_status = 'done' WHERE id = %s",
                                  (name, type_, entity_id))
            self.conn.execute(
                "INSERT INTO entity_aliases(alias_norm, entity_id) VALUES (%s, %s)"
                " ON CONFLICT (alias_norm) DO UPDATE SET entity_id = EXCLUDED.entity_id",
                (alias_norm(name), final),
            )
        return final

    def mark_entities_done(self, ids) -> None:
        self.conn.execute("UPDATE entities SET canonical_status = 'done' WHERE id = ANY(%s)", (list(ids),))

    def ai_calls_today(self, day) -> int:
        row = self._one("SELECT calls FROM ai_calls_daily WHERE day = %s", (day,))
        return row["calls"] if row else 0

    def add_ai_call(self, day) -> None:
        self.conn.execute("INSERT INTO ai_calls_daily(day, calls) VALUES (%s, 1)"
                          " ON CONFLICT (day) DO UPDATE SET calls = ai_calls_daily.calls + 1", (day,))

    def articles_for_ai(self, limit: int) -> list[dict]:
        rows = self._all(
            "SELECT id, title, body, embedding::text AS embedding FROM articles"
            " WHERE status IN ('enriched', 'linked') AND ai_status IN ('none', 'queued')"
            " AND duplicate_of IS NULL AND embedding IS NOT NULL ORDER BY published_at DESC LIMIT %s",
            (limit,),
        )
        return [{**r, "embedding": parse_pgvector(r["embedding"])} for r in rows]

    def keywords_missing_embedding(self) -> list[dict]:
        return self._all("SELECT id, term FROM keywords WHERE active AND depth = 0 AND embedding IS NULL ORDER BY id")

    def set_keyword_embedding(self, kid, vec) -> None:
        self.conn.execute("UPDATE keywords SET embedding = %s::vector WHERE id = %s", (to_pgvector(vec), kid))

    def seed_embeddings(self) -> list[list[float]]:
        rows = self._all("SELECT embedding::text AS e FROM keywords WHERE active AND depth = 0 AND embedding IS NOT NULL")
        return [parse_pgvector(r["e"]) for r in rows]

    def articles_to_link(self, limit: int) -> list[dict]:
        return self._all("SELECT id, duplicate_of FROM articles WHERE status = 'enriched'"
                         " ORDER BY published_at, created_at LIMIT %s", (limit,))

    def semantic_neighbors(self, aid, top_k: int) -> dict:
        rows = self._all(
            "SELECT b.id, 1 - (b.embedding <=> a.embedding) AS cos FROM articles a,"
            " LATERAL (SELECT id, embedding FROM articles b WHERE b.id <> a.id AND b.duplicate_of IS NULL"
            "          AND b.embedding IS NOT NULL ORDER BY b.embedding <=> a.embedding LIMIT %s) b"
            " WHERE a.id = %s",
            (top_k, aid),
        )
        return {r["id"]: float(r["cos"]) for r in rows}

    def entity_neighbors(self, aid, limit: int = 50) -> list:
        rows = self._all(
            "SELECT m2.article_id AS id, count(*) AS shared FROM mentions m1"
            " JOIN mentions m2 ON m2.entity_id = m1.entity_id AND m2.article_id <> m1.article_id"
            " JOIN articles b ON b.id = m2.article_id AND b.duplicate_of IS NULL"
            " WHERE m1.article_id = %s GROUP BY m2.article_id ORDER BY shared DESC, m2.article_id LIMIT %s",
            (aid, limit),
        )
        return [r["id"] for r in rows]

    def entity_weights(self, ids) -> dict:
        ids = list(ids)
        n = self._one("SELECT count(*) AS n FROM articles WHERE duplicate_of IS NULL")["n"]
        rows = self._all(
            "WITH df AS ("
            "  SELECT m.entity_id, count(DISTINCT m.article_id) AS df FROM mentions m"
            "  JOIN articles a ON a.id = m.article_id AND a.duplicate_of IS NULL"
            "  WHERE m.entity_id IN (SELECT entity_id FROM mentions WHERE article_id = ANY(%s))"
            "  GROUP BY m.entity_id)"
            " SELECT m.article_id, m.entity_id, df.df FROM mentions m JOIN df USING (entity_id)"
            " WHERE m.article_id = ANY(%s)",
            (ids, ids),
        )
        out: dict = {}
        for r in rows:
            out.setdefault(r["article_id"], {})[r["entity_id"]] = idf(n, r["df"])
        return out

    def replace_article_links(self, aid, links) -> None:
        with self.conn.transaction():
            self.conn.execute("DELETE FROM article_links WHERE a_id = %s OR b_id = %s", (aid, aid))
            for l in links:
                a, b = (aid, l.other_id) if aid < l.other_id else (l.other_id, aid)
                self.conn.execute(
                    "INSERT INTO article_links(a_id, b_id, entity_score, semantic_score, strength)"
                    " VALUES (%s, %s, %s, %s, %s) ON CONFLICT (a_id, b_id) DO UPDATE SET"
                    " entity_score = EXCLUDED.entity_score, semantic_score = EXCLUDED.semantic_score,"
                    " strength = EXCLUDED.strength",
                    (a, b, l.entity_score, l.semantic_score, l.strength),
                )

    def refresh_graph_views(self) -> None:
        for view in ("entity_links", "hotness", "search_hotness"):
            self.conn.execute(f"REFRESH MATERIALIZED VIEW {view}")

    def expansion_candidates(self, limit: int = 200) -> list[dict]:
        return self._all(
            "SELECT e.id AS entity_id, e.name, h.score, k.id AS keyword_id, k.depth AS keyword_depth"
            " FROM hotness h"
            " JOIN entities e ON e.id = h.entity_id"
            " JOIN mentions m ON m.entity_id = e.id"
            " JOIN articles a ON a.id = m.article_id AND a.duplicate_of IS NULL"
            " JOIN raw_articles r ON r.id = a.raw_id"
            " JOIN keywords k ON k.id = r.keyword_id AND k.active"
            " WHERE h.time_window = '24h'"
            " GROUP BY e.id, e.name, h.score, k.id, k.depth"
            " ORDER BY h.score DESC, e.id, k.depth LIMIT %s",
            (limit,),
        )

    def keyword_terms(self) -> set[str]:
        return {r["term"] for r in self._all("SELECT term FROM keywords")}

    def auto_created_on(self, day) -> int:
        return self._one("SELECT count(*) AS n FROM keywords WHERE origin = 'auto'"
                         " AND created_at >= %s::date AND created_at < %s::date + 1", (day, day))["n"]

    def add_auto_keyword(self, term: str, parent_id: int, depth: int) -> bool:
        row = self._one("INSERT INTO keywords(term, depth, parent_id, origin) VALUES (%s, %s, %s, 'auto')"
                        " ON CONFLICT (term) DO NOTHING RETURNING id", (term, depth, parent_id))
        return row is not None

    def apply_auto_lifecycle(self, now, inactive_days: int) -> None:
        self.conn.execute(
            "UPDATE keywords SET active = false WHERE origin = 'auto' AND active"
            " AND coalesce(last_new_article_at, created_at) < %s - make_interval(days => %s)",
            (now, inactive_days),
        )
        for _ in range(2):  # độ sâu tối đa 2: lan truyền hai lần
            self.conn.execute(
                "UPDATE keywords k SET active = false FROM keywords p"
                " WHERE k.origin = 'auto' AND k.active AND k.parent_id = p.id AND NOT p.active"
            )

    def deactivate_keywords(self, ids) -> None:
        self.conn.execute("UPDATE keywords SET active = false WHERE id = ANY(%s)", (list(ids),))
```

- [ ] **Step 5: Chạy test để thấy thành công**

Run: `.venv\Scripts\python -m pytest tests/test_db_graph.py -v -m db`
Expected: 4 passed.

- [ ] **Step 6: Áp migration lên dự án chính**

Run: `.venv\Scripts\python -X utf8 -m trinhsat.migrate`
Expected: `applied 003_graph.sql`, `done`.

- [ ] **Step 7: Commit**

```powershell
git add sql/migrations/003_graph.sql trinhsat/db.py tests/test_db_graph.py
git commit -m "feat: schema đồ thị, pgvector và truy vấn sơ đồ tri thức"
```

---

### Task 7: Các bước đồ thị trong `Pipeline` + chạy thật  ⛔ CẦN KHÓA

**Files:**
- Modify: `trinhsat/run.py`
- Test: `tests/test_run_graph.py`

**Interfaces:**
- Consumes: Task 1–6.
- Produces: `Pipeline(..., embedder=None, llm=None, ner=None)`; `step_enrich()`, `step_ai()`, `step_link()`, `step_graph()`; khóa thống kê `enriched`, `near_dup`, `enrich_failed`, `ai_calls`, `linked`, `keywords_added`; `build_pipeline(cfg, client, db, *, embedder=None, llm=None, ner=None)`.

- [ ] **Step 1: Viết test thất bại (DB giả tối thiểu cho từng bước)**

`tests/test_run_graph.py`:
```python
from collections import Counter
from datetime import datetime, timezone

from trinhsat.config import Config
from trinhsat.graph import LinkCandidate
from trinhsat.run import Pipeline

T0 = datetime(2026, 12, 2, 10, 0, tzinfo=timezone.utc)
E1 = [1.0, 0.0]
E2 = [0.0, 1.0]


class GraphFakeDb:
    def __init__(self):
        self.calls = []
        self.ai_used = 0
        self.status = {}
        self.ai_status = {}
        self.links = {}
        self.added = []
        self.deactivated = []
        self.enrich_rows = [
            {"id": "a", "title": "Giá vàng", "body": "SJC", "published_at": T0, "duplicate_of": None},
            {"id": "b", "title": "Giá vàng 2", "body": "SJC", "published_at": T0, "duplicate_of": None},
            {"id": "c", "title": "Bóng đá", "body": "UEFA", "published_at": T0, "duplicate_of": "x"},
        ]

    def articles_to_enrich(self, limit): return self.enrich_rows
    def set_embedding(self, aid, v): self.calls.append(("emb", aid))
    def nearest_original(self, aid, v, p, d): return ("a", 0.99) if aid == "b" else None
    def set_near_duplicate(self, aid, o, s): self.calls.append(("dup", aid, o))
    def replace_ner_mentions(self, aid, counts): self.calls.append(("ner", aid, dict(counts)))
    def clear_mentions(self, aid): self.calls.append(("clear", aid))
    def set_article_status(self, aid, s): self.status[aid] = s
    def ai_calls_today(self, day): return self.ai_used
    def add_ai_call(self, day): self.ai_used += 1
    def pending_entities(self, limit): return [] if ("canon",) in self.calls else [{"id": 1, "name": "TPHCM", "type": "LOC"}]
    def apply_canonical(self, eid, name, t): self.calls.append(("canon",)); self.calls.append(("apply", eid, name, t)); return eid
    def mark_entities_done(self, ids): self.calls.append(("done", tuple(ids)))
    def keywords_missing_embedding(self): return [{"id": 9, "term": "vàng"}]
    def set_keyword_embedding(self, kid, v): self.calls.append(("kwemb", kid))
    def seed_embeddings(self): return [E1]
    def articles_for_ai(self, limit):
        return [{"id": "a", "title": "Giá vàng", "body": "SJC", "embedding": E1},
                {"id": "d", "title": "Bóng đá", "body": "x", "embedding": E2}]
    def add_llm_mentions(self, aid, items): self.calls.append(("llm", aid, tuple(items)))
    def set_ai_status(self, aid, s): self.ai_status[aid] = s
    def articles_to_link(self, limit): return [{"id": "a", "duplicate_of": None}, {"id": "c", "duplicate_of": "x"}]
    def semantic_neighbors(self, aid, k): return {"e": 0.9, "f": 0.5}
    def entity_neighbors(self, aid, limit=50): return ["g"]
    def entity_weights(self, ids): return {"a": {1: 1.0, 2: 1.0}, "g": {1: 1.0}, "e": {}}
    def replace_article_links(self, aid, links): self.links[aid] = links
    def refresh_graph_views(self): self.calls.append(("refresh",))
    def auto_created_on(self, day): return 0
    def expansion_candidates(self, limit=200): return [{"name": "SJC", "keyword_id": 9, "keyword_depth": 0}]
    def keyword_terms(self): return {"vàng"}
    def add_auto_keyword(self, term, parent_id, depth): self.added.append((term, parent_id, depth)); return True
    def apply_auto_lifecycle(self, now, days): self.calls.append(("life", days))
    def active_keyword_rows(self): return []
    def deactivate_keywords(self, ids): self.deactivated.append(ids)


class FakeEmbedder:
    def encode(self, texts):
        return [E1 if ("vàng" in t.lower() or "giá" in t.lower()) else E2 for t in texts]


class FakeLlm:
    def __init__(self):
        self.n = 0

    def complete(self, system, user):
        self.n += 1
        if '"items"' in user:
            return '{"canonical": [{"id": 1, "name": "Thành phố Hồ Chí Minh", "type": "LOC"}]}'
        return '{"topics": ["Giá vàng"], "events": [], "entities": [{"name": "SJC", "type": "ORG"}]}'


def make(db, budget=300):
    cfg = Config()
    cfg.ai.daily_budget = budget
    return Pipeline(db=db, cfg=cfg, trends_fetch=list, news_fetch=lambda t: [], resolver=lambda u: u, fetcher=None,
                    extractor=None, sleep=lambda s: None, now=lambda: T0, rand=lambda a, b: a,
                    embedder=FakeEmbedder(), llm=FakeLlm(), ner=lambda text: Counter({("SJC", "ORG"): 1}))


def test_step_enrich():
    db = GraphFakeDb()
    p = make(db)
    p.stats = {k: 0 for k in __import__("trinhsat.run", fromlist=["STAT_KEYS"]).STAT_KEYS}
    p.step_enrich()
    assert ("dup", "b", "a") in db.calls
    assert ("ner", "a", {("SJC", "ORG"): 1}) in db.calls
    assert ("clear", "b") in db.calls and ("clear", "c") in db.calls
    assert db.status == {"a": "enriched", "b": "enriched", "c": "enriched"}
    assert p.stats["enriched"] == 3 and p.stats["near_dup"] == 1


def test_step_ai_canonical_relevance_and_budget():
    db = GraphFakeDb()
    p = make(db)
    p.stats = {k: 0 for k in __import__("trinhsat.run", fromlist=["STAT_KEYS"]).STAT_KEYS}
    p.step_ai()
    assert ("apply", 1, "Thành phố Hồ Chí Minh", "LOC") in db.calls
    assert ("kwemb", 9) in db.calls
    assert db.ai_status == {"a": "done", "d": "skipped"}
    assert ("llm", "a", (("Giá vàng", "TOPIC"), ("SJC", "ORG"))) in db.calls
    assert p.stats["ai_calls"] == 2 and db.ai_used == 2


def test_step_ai_budget_exhausted_queues():
    db = GraphFakeDb()
    db.ai_used = 300
    p = make(db)
    p.stats = {k: 0 for k in __import__("trinhsat.run", fromlist=["STAT_KEYS"]).STAT_KEYS}
    p.step_ai()
    assert db.ai_status == {"a": "queued", "d": "skipped"}
    assert p.stats["ai_calls"] == 0


def test_step_link():
    db = GraphFakeDb()
    p = make(db)
    p.stats = {k: 0 for k in __import__("trinhsat.run", fromlist=["STAT_KEYS"]).STAT_KEYS}
    p.step_link()
    links = {l.other_id: l for l in db.links["a"]}
    assert set(links) == {"e", "g"}  # "f" bị loại vì cosine 0,5 < 0,80
    assert links["g"].entity_score == 0.5 and links["g"].semantic_score == 0.0
    assert db.status == {"a": "linked", "c": "linked"}
    assert "c" not in db.links


def test_step_graph():
    db = GraphFakeDb()
    p = make(db)
    p.stats = {k: 0 for k in __import__("trinhsat.run", fromlist=["STAT_KEYS"]).STAT_KEYS}
    p.step_graph()
    assert ("refresh",) in db.calls and ("life", 7) in db.calls
    assert db.added == [("sjc", 9, 1)]
    assert p.stats["keywords_added"] == 1
```

- [ ] **Step 2: Chạy test để thấy thất bại**

Run: `.venv\Scripts\python -m pytest tests/test_run_graph.py -v`
Expected: FAIL với `TypeError: Pipeline.__init__() got an unexpected keyword argument 'embedder'`.

- [ ] **Step 3: Viết code**

Trong `trinhsat/run.py`:

1. Thêm import (sau các import `trinhsat` hiện có):
```python
from trinhsat.embeddings import article_text, cosine
from trinhsat.entities.llm import (CANON_SYSTEM, TOPICS_SYSTEM, Budget, BudgetedLlm, BudgetExhausted, CanonicalOut,
                                   TopicsOut, call_json, canon_prompt, topics_prompt)
from trinhsat.expander import over_cap, pick_expansions
from trinhsat.graph import LinkCandidate, select_links, weighted_jaccard
from trinhsat.textnorm import nfc
```

2. Thay `STAT_KEYS` bằng:
```python
STAT_KEYS = ["trends", "trend_news_new", "keywords_called", "news_new", "fetched_ok", "no_fulltext",
             "unresolved", "failed", "articles_new", "articles_updated", "dup_url", "dup_hash", "quarantined",
             "enriched", "near_dup", "enrich_failed", "ai_calls", "linked", "keywords_added"]
```

3. Thay chữ ký `Pipeline.__init__` và thêm 3 thuộc tính:
```python
    def __init__(self, *, db, cfg: Config, trends_fetch, news_fetch, resolver, fetcher, extractor,
                 sleep=time.sleep, now=lambda: datetime.now(timezone.utc), rand=random.uniform,
                 embedder=None, llm=None, ner=None):
```
và ở cuối thân `__init__`:
```python
        self.embedder = embedder
        self.llm = llm
        self.ner = ner
```

4. Thêm các phương thức vào class `Pipeline` (ngay sau `step_clean`):
```python
    # --- Kế hoạch 3: sơ đồ tri thức ---
    def _enrich_one(self, r: dict, vec) -> None:
        self.db.set_embedding(r["id"], vec)
        dup = r["duplicate_of"]
        if dup is None:
            near = self.db.nearest_original(r["id"], vec, r["published_at"], self.cfg.dedup.near_dup_window_days)
            if near is not None and near[1] >= self.cfg.dedup.near_dup_cosine:
                self.db.set_near_duplicate(r["id"], near[0], near[1])
                dup = near[0]
                self.stats["near_dup"] += 1
        if dup is None:
            self.db.replace_ner_mentions(r["id"], self.ner(f"{r['title']}\n{r['body']}"))
        else:
            self.db.clear_mentions(r["id"])
        self.db.set_article_status(r["id"], "enriched")
        self.stats["enriched"] += 1

    def step_enrich(self) -> None:
        rows = self.db.articles_to_enrich(self.cfg.crawl.max_fetch_per_run)
        for i in range(0, len(rows), 16):
            batch = rows[i : i + 16]
            vecs = self.embedder.encode([article_text(r["title"], r["body"]) for r in batch])
            for r, v in zip(batch, vecs):
                try:
                    self._enrich_one(r, v)
                except Exception as e:
                    if type(e).__module__.startswith("psycopg"):
                        raise
                    log.exception("Lỗi khi làm giàu bài %s", r["id"])
                    self.stats["enrich_failed"] += 1

    def _canonicalize(self, llm) -> None:
        while True:
            pending = self.db.pending_entities(self.cfg.ai.canonical_batch_size)
            if not pending:
                return
            ids = {p["id"] for p in pending}
            out = call_json(llm, CANON_SYSTEM, canon_prompt(pending), CanonicalOut)
            if out is not None:
                for it in out.canonical:
                    if it.id in ids:
                        self.db.apply_canonical(it.id, nfc(it.name).strip(), it.type)
            self.db.mark_entities_done(list(ids))

    def _ai_articles(self, llm, budget: Budget) -> None:
        for kw in self.db.keywords_missing_embedding():
            self.db.set_keyword_embedding(kw["id"], self.embedder.encode([kw["term"]])[0])
        seeds = self.db.seed_embeddings()
        for a in self.db.articles_for_ai(self.cfg.crawl.max_fetch_per_run):
            relevance = max((cosine(a["embedding"], s) for s in seeds), default=0.0)
            if relevance < self.cfg.ai.relevance_threshold:
                self.db.set_ai_status(a["id"], "skipped")
                continue
            if budget.left <= 0:
                self.db.set_ai_status(a["id"], "queued")
                continue
            out = call_json(llm, TOPICS_SYSTEM, topics_prompt(a["title"], a["body"]), TopicsOut)
            if out is None:
                self.db.set_ai_status(a["id"], "queued")
                continue
            items = ([(t, "TOPIC") for t in out.topics] + [(e, "EVENT") for e in out.events]
                     + [(x.name, x.type) for x in out.entities])
            self.db.add_llm_mentions(a["id"], items)
            self.db.set_ai_status(a["id"], "done")

    def step_ai(self) -> None:
        day = self.now().date()
        budget = Budget(self.db.ai_calls_today(day), self.cfg.ai.daily_budget)
        start = budget.used
        llm = BudgetedLlm(self.llm, budget, lambda: self.db.add_ai_call(day))
        try:
            if budget.left > 0:
                self._canonicalize(llm)
            self._ai_articles(llm, budget)
        except BudgetExhausted:
            log.info("Hết ngân sách AI hôm nay")
        self.stats["ai_calls"] += budget.used - start

    def step_link(self) -> None:
        L = self.cfg.links
        for r in self.db.articles_to_link(self.cfg.crawl.max_fetch_per_run):
            if r["duplicate_of"] is None:
                sem = {k: v for k, v in self.db.semantic_neighbors(r["id"], L.semantic_top_k).items()
                       if v >= L.semantic_min_cosine}
                cands = set(sem) | set(self.db.entity_neighbors(r["id"]))
                weights = self.db.entity_weights([r["id"], *cands]) if cands else {}
                mine = weights.get(r["id"], {})
                links = select_links(
                    [LinkCandidate(c, weighted_jaccard(mine, weights.get(c, {})), sem.get(c, 0.0)) for c in cands],
                    L.min_strength, L.max_per_article)
                self.db.replace_article_links(r["id"], links)
                self.stats["linked"] += 1
            self.db.set_article_status(r["id"], "linked")

    def step_graph(self) -> None:
        self.db.refresh_graph_views()
        now = self.now()
        E = self.cfg.expansion
        picks = pick_expansions(self.db.expansion_candidates(200), self.db.keyword_terms(), E.per_run,
                                E.per_day - self.db.auto_created_on(now.date()), E.max_depth)
        for pick in picks:
            if self.db.add_auto_keyword(pick["term"], pick["parent_id"], pick["depth"]):
                self.stats["keywords_added"] += 1
        self.db.apply_auto_lifecycle(now, E.inactive_after_days)
        drop = over_cap(self.db.active_keyword_rows(), self.cfg.crawl.max_active_keywords)
        if drop:
            self.db.deactivate_keywords(drop)
```

5. Trong `Pipeline.run`, sau `self.step_clean()` thêm:
```python
            if self.embedder is not None:
                self.step_enrich()
                if self.llm is not None:
                    self.step_ai()
                self.step_link()
                self.step_graph()
```

6. Thay hàm `build_pipeline` bằng:
```python
def build_pipeline(cfg: Config, client: httpx.Client, db, *, embedder=None, llm=None, ner=None) -> Pipeline:
    from trinhsat.extractor import extract
    from trinhsat.feeds import fetch_news
    from trinhsat.fetcher import Fetcher
    from trinhsat.resolver import resolve
    from trinhsat.trends import fetch_trends

    fetcher = Fetcher(client, user_agent=cfg.fetch.user_agent, per_domain_delay=cfg.fetch.per_domain_delay_seconds,
                      retries=cfg.fetch.retries)
    return Pipeline(db=db, cfg=cfg,
                    trends_fetch=lambda: fetch_trends(client, cfg.trends.url),
                    news_fetch=lambda term: fetch_news(client, term, cfg.rss),
                    resolver=resolve, fetcher=fetcher, extractor=extract,
                    embedder=embedder, llm=llm, ner=ner)
```

7. Trong `main`, thay đoạn tạo `db` và `p` bằng:
```python
                embedder = llm = ner = None
                if args.dry_run:
                    from trinhsat.memdb import MemoryDb
                    db = MemoryDb()
                else:
                    from trinhsat.db import Db
                    from trinhsat.embeddings import BgeM3Embedder
                    from trinhsat.entities.ner import extract_entities
                    db = Db.connect(os.environ["SUPABASE_DB_URL"])
                    embedder = BgeM3Embedder(cfg.embeddings.model)
                    ner = extract_entities
                    if os.environ.get("ANTHROPIC_API_KEY"):
                        from trinhsat.entities.llm import AnthropicLlm
                        llm = AnthropicLlm(cfg.ai.model)
                    else:
                        log.warning("Chưa có ANTHROPIC_API_KEY: bỏ qua bước AI")
                p = build_pipeline(cfg, client, db, embedder=embedder, llm=llm, ner=ner)
```

- [ ] **Step 4: Chạy test để thấy thành công**

Run: `.venv\Scripts\python -m pytest tests/test_run_graph.py tests/test_run.py tests/test_run_clean.py -v`
Expected: 21 passed (5 mới + 16 cũ).

- [ ] **Step 5: ⛔ DỪNG — hỏi người dùng khóa AI**

Hỏi người dùng tạo khóa tại console.anthropic.com (*Settings → API Keys*) và tự dán vào `.env` dòng `ANTHROPIC_API_KEY=`. Không tự tạo, không in giá trị. Kiểm tra:
```powershell
.venv\Scripts\python -c "from dotenv import dotenv_values as d; print(bool(d('.env').get('ANTHROPIC_API_KEY')))"
```
Expected: `True`.

Run: `.venv\Scripts\python -m pytest tests/entities/test_llm.py -v -m slow`
Expected: 1 passed.

- [ ] **Step 6: Chạy thật một lượt nhỏ**

Run: `.venv\Scripts\python -X utf8 -m trinhsat.run --max-keywords 2 --limit 3`
Expected: exit code 0. Kiểm tra trên Supabase:
```sql
SELECT status, stats->>'enriched' AS enriched, stats->>'ai_calls' AS ai, stats->>'linked' AS linked,
       stats->>'keywords_added' AS added FROM runs ORDER BY id DESC LIMIT 1;
SELECT e.name, e.type, h.n_articles, h.n_sources, round(h.score_norm::numeric, 2) AS hot
FROM hotness h JOIN entities e ON e.id = h.entity_id WHERE time_window = '24h' ORDER BY h.score DESC LIMIT 15;
SELECT count(*) FROM article_links;
SELECT term, depth, origin FROM keywords WHERE origin = 'auto';
```
Expected: `enriched` > 0, `linked` > 0, `hotness` có thực thể, có từ khóa `auto` độ sâu 1.

- [ ] **Step 7: Chạy toàn bộ test**

Run: `.venv\Scripts\python -m pytest -v`
Expected: tất cả passed.

- [ ] **Step 8: Commit**

```powershell
git add trinhsat/run.py tests/test_run_graph.py
git commit -m "feat: làm giàu, AI, liên kết, độ nóng và tự mở rộng trong mỗi lượt"
```

---

## Kết quả của Kế hoạch 3

- Mỗi lượt: bài mới có vector, được đánh dấu gần trùng, có thực thể (NER + AI), được nối với tối đa 15 bài liên quan; thực thể được chuẩn hóa tên; `hotness`, `search_hotness`, `entity_links` được làm mới; từ khóa tự mở rộng tới độ sâu 2 với đầy đủ giới hạn.

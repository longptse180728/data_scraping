# Kế hoạch 1/4 — Nền tảng & Cào sâu (Implementation Plan)

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Mỗi lượt `python -m trinhsat.run` lấy từ khóa hot từ Google Trends (+ từ khóa tự nhập), gọi Google News RSS, giải mã link, tải trang, bóc toàn văn và lưu vào bảng `raw_articles` trên Supabase.

**Architecture:** Gói Python `trinhsat/` gồm các module thuần (trends, feeds, resolver, fetcher, extractor, keywords) và một lớp `Db` duy nhất nói chuyện với Postgres. `Pipeline` trong `run.py` nhận mọi phụ thuộc qua tham số, nên test dùng `MemoryDb` và các fake; `--dry-run` cũng dùng `MemoryDb`.

**Tech Stack:** Python 3.13, httpx, feedparser, googlenewsdecoder, trafilatura (+ lxml), psycopg 3, pydantic 2, PyYAML, python-dotenv, pytest.

**Spec:** `docs/superpowers/specs/2026-12-02-trinh-sat-design.md`

**Thứ tự các kế hoạch:** P1 (file này) → P2 làm sạch → P3 sơ đồ tri thức → P4 bản đồ + heatmap.

## Global Constraints

- Windows 11; mọi lệnh trong kế hoạch là PowerShell, chạy từ thư mục gốc dự án `C:\Users\LENOVO\Desktop\Trinh Sát`.
- Python chạy qua `.venv\Scripts\python`; luôn thêm `-X utf8` khi chạy script in tiếng Việt ra console (console Windows mặc định cp1252).
- Văn bản lưu ở dạng Unicode **NFC**; thời gian lưu `timestamptz` **UTC**, hiểu chuỗi không có múi giờ là `Asia/Ho_Chi_Minh`.
- Nghỉ **3–5 giây** giữa hai lần gọi Google News RSS; **≥ 1 giây** giữa hai lần tải cùng tên miền; tôn trọng `robots.txt`; User-Agent `Mozilla/5.0 (compatible; TrinhSatBot/0.1)`.
- **Không** vượt CAPTCHA, tường phí hay trang kiểm tra bot (ví dụ trang đặt cookie bằng JavaScript rồi `location.reload`): ghi nhận là `no_fulltext`.
- Google chặn (429/503/“unusual traffic”): chờ 30 giây → 2 phút → 8 phút; vẫn bị chặn thì ngừng phần RSS của lượt, `runs.status='blocked'`.
- Tối đa **40** lần gọi Google News RSS / lượt; tối đa **10** từ khóa tự nhập.
- Bí mật chỉ nằm trong `.env` (đã nằm trong `.gitignore`). **Khi tới bước cần khóa, dừng lại và hỏi người dùng** — không tự tạo, không đoán.
- Mỗi commit kết thúc bằng dòng `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`.

---

## Cấu trúc file

| File | Trách nhiệm |
|---|---|
| `pyproject.toml` | Khai báo gói, phụ thuộc, cấu hình pytest |
| `config.yaml` | Cấu hình chạy (theo spec mục 15) |
| `.env.example` | Danh sách biến môi trường cần có (không có giá trị) |
| `trinhsat/__init__.py` | Đánh dấu gói |
| `trinhsat/textnorm.py` | `nfc()`, `norm_term()` |
| `trinhsat/config.py` | Model cấu hình + `load_config()` |
| `trinhsat/google_http.py` | `GoogleBlocked`, `google_get()` có chờ tăng dần |
| `trinhsat/trends.py` | Đọc Google Trends RSS → `TrendItem` |
| `trinhsat/feeds.py` | Dựng URL và đọc Google News RSS → `NewsItem` |
| `trinhsat/resolver.py` | Giải mã link Google News → link gốc |
| `trinhsat/fetcher.py` | Tải trang: robots.txt, giãn cách theo miền, thử lại, phát hiện trang kiểm tra bot |
| `trinhsat/extractor.py` | Bóc nội dung + metadata bằng trafilatura/lxml |
| `trinhsat/keywords.py` | `order_keywords()` — thứ tự ưu tiên gọi RSS |
| `trinhsat/memdb.py` | `MemoryDb` — DB trong bộ nhớ cho test và `--dry-run` |
| `trinhsat/db.py` | `Db` — Postgres/Supabase, cùng giao diện với `MemoryDb` |
| `trinhsat/migrate.py` | Áp dụng `sql/migrations/*.sql` theo thứ tự |
| `sql/migrations/001_crawl.sql` | Bảng `keywords`, `trend_snapshots`, `raw_articles`, `runs` |
| `trinhsat/run.py` | `Pipeline`, khóa chạy, logging, CLI |
| `scripts/register_task.ps1` | Đăng ký Task Scheduler |
| `tests/…` | Test tương ứng từng module |

### Giao diện DB dùng chung (`MemoryDb` và `Db` phải có đúng các hàm này)

```python
start_run(now: datetime) -> int
finish_run(run_id: int, status: str, stats: dict, warnings: list[str], db_size: int | None) -> None
db_size_bytes() -> int | None
sync_manual(terms: list[str]) -> None
upsert_trend(term: str, traffic: int | None, seen_at: datetime) -> int
apply_trend_lifecycle(now: datetime, inactive_after_days: int) -> None
active_keyword_rows() -> list[dict]   # khóa: id, term, depth, origin, pinned_manual, root_traffic, last_called_at
mark_called(keyword_id: int, now: datetime, got_new: bool) -> None
insert_raw_news(keyword_id: int, item: NewsItem) -> bool
insert_raw_trend_news(keyword_id: int, news: TrendNews, published: datetime | None = None) -> bool
    # published = TrendItem.published, lưu vào rss_published dạng ISO để làm ngày dự phòng
pending_raw(limit: int) -> list[dict]  # khóa: id, google_url, resolved_url, attempts, fetch_status
save_fetch(raw_id, *, status: str, resolved_url: str | None = None, raw_text: str | None = None, meta: dict | None = None) -> None
```

---

### Task 1: Khung dự án, chuẩn hóa chuỗi và cấu hình

**Files:**
- Create: `pyproject.toml`, `config.yaml`, `.env.example`, `trinhsat/__init__.py`, `trinhsat/textnorm.py`, `trinhsat/config.py`
- Test: `tests/test_textnorm.py`, `tests/test_config.py`

**Interfaces:**
- Produces: `nfc(s: str) -> str`; `norm_term(s: str) -> str`; `load_config(path: str | Path = "config.yaml") -> Config`; các model `Config`, `TrendsCfg`, `CrawlCfg`, `RssCfg`, `FetchCfg`, `ExpansionCfg`, `AiCfg`, `EmbeddingsCfg`, `DedupCfg`, `LinksCfg`, `StorageCfg`.

- [ ] **Step 1: Tạo `pyproject.toml`**

```toml
[build-system]
requires = ["setuptools>=68"]
build-backend = "setuptools.build_meta"

[project]
name = "trinhsat"
version = "0.1.0"
requires-python = ">=3.12"
dependencies = [
  "httpx>=0.28",
  "feedparser>=6.0.11",
  "googlenewsdecoder>=0.2.2",
  "trafilatura>=2.0",
  "psycopg[binary]>=3.2",
  "pydantic>=2.9",
  "pyyaml>=6.0",
  "python-dotenv>=1.0",
]

[project.optional-dependencies]
dev = ["pytest>=8"]

[tool.setuptools.packages.find]
include = ["trinhsat*"]

[tool.pytest.ini_options]
testpaths = ["tests"]
markers = [
  "slow: chạy model/thư viện nặng (underthesea, bge-m3)",
  "db: cần TEST_DATABASE_URL trỏ tới dự án Supabase test",
]
```

- [ ] **Step 2: Tạo môi trường ảo và cài đặt**

Run:
```powershell
python -m venv .venv
.venv\Scripts\python -m pip install -U pip
.venv\Scripts\python -m pip install -e ".[dev]"
```
Expected: kết thúc bằng `Successfully installed ... trinhsat-0.1.0`.

- [ ] **Step 3: Viết test thất bại**

`tests/test_textnorm.py`:
```python
import unicodedata
from trinhsat.textnorm import nfc, norm_term


def test_nfc_composes_vietnamese():
    decomposed = unicodedata.normalize("NFD", "Hà Nội")
    assert decomposed != "Hà Nội"
    assert nfc(decomposed) == "Hà Nội"


def test_norm_term_lowercases_and_collapses_spaces():
    assert norm_term("  Bệnh   Viện\tĐa Khoa ") == "bệnh viện đa khoa"


def test_norm_term_nfc():
    assert norm_term(unicodedata.normalize("NFD", "Đấu Giá")) == "đấu giá"
```

`tests/test_config.py`:
```python
from pathlib import Path

import pytest
from pydantic import ValidationError

from trinhsat.config import load_config


def test_defaults_when_file_missing(tmp_path):
    cfg = load_config(tmp_path / "khong-co.yaml")
    assert cfg.manual_keywords == []
    assert cfg.crawl.max_news_calls_per_run == 40
    assert cfg.crawl.max_active_keywords == 60
    assert cfg.rss.delay_seconds == (3.0, 5.0)
    assert cfg.ai.model == "claude-haiku-5-5"


def test_manual_keywords_normalized_and_deduped(tmp_path):
    p = tmp_path / "c.yaml"
    p.write_text('manual_keywords: ["  Xe  Điện ", "xe điện", "Bất động sản"]\n', encoding="utf-8")
    assert load_config(p).manual_keywords == ["xe điện", "bất động sản"]


def test_manual_keywords_empty_value_is_list(tmp_path):
    p = tmp_path / "c.yaml"
    p.write_text("manual_keywords:\n", encoding="utf-8")
    assert load_config(p).manual_keywords == []


def test_manual_keywords_max_10(tmp_path):
    p = tmp_path / "c.yaml"
    terms = ", ".join(f'"kw {i}"' for i in range(11))
    p.write_text(f"manual_keywords: [{terms}]\n", encoding="utf-8")
    with pytest.raises(ValidationError):
        load_config(p)


def test_repo_config_loads():
    cfg = load_config(Path(__file__).resolve().parents[1] / "config.yaml")
    assert cfg.trends.url == "https://trends.google.com/trending/rss?geo=VN"
    assert cfg.manual_keywords == []
```

- [ ] **Step 4: Chạy test để thấy thất bại**

Run: `.venv\Scripts\python -m pytest tests/test_textnorm.py tests/test_config.py -v`
Expected: FAIL với `ModuleNotFoundError: No module named 'trinhsat.textnorm'`.

- [ ] **Step 5: Viết code**

`trinhsat/__init__.py`:
```python
"""Trinh Sát — cào Google Trends/News và dựng sơ đồ tri thức."""
```

`trinhsat/textnorm.py`:
```python
import re
import unicodedata

_WS = re.compile(r"\s+")


def nfc(s: str) -> str:
    return unicodedata.normalize("NFC", s)


def norm_term(s: str) -> str:
    """NFC + gộp khoảng trắng + bỏ khoảng trắng đầu/cuối + chữ thường."""
    return _WS.sub(" ", nfc(s)).strip().lower()
```

`trinhsat/config.py`:
```python
from __future__ import annotations

from pathlib import Path

import yaml
from pydantic import BaseModel, Field, field_validator

from trinhsat.textnorm import norm_term


class TrendsCfg(BaseModel):
    url: str = "https://trends.google.com/trending/rss?geo=VN"
    inactive_after_days: int = 3


class CrawlCfg(BaseModel):
    max_active_keywords: int = 60
    max_news_calls_per_run: int = 40
    max_fetch_per_run: int = 200


class RssCfg(BaseModel):
    hl: str = "vi"
    gl: str = "VN"
    ceid: str = "VN:vi"
    delay_seconds: tuple[float, float] = (3.0, 5.0)


class FetchCfg(BaseModel):
    timeout_seconds: float = 15.0
    per_domain_delay_seconds: float = 1.0
    retries: int = 2
    min_fulltext_chars: int = 300
    user_agent: str = "Mozilla/5.0 (compatible; TrinhSatBot/0.1)"


class ExpansionCfg(BaseModel):
    per_run: int = 5
    per_day: int = 10
    max_depth: int = 2
    inactive_after_days: int = 7


class AiCfg(BaseModel):
    model: str = "claude-haiku-5-5"
    daily_budget: int = 300
    canonical_batch_size: int = 50
    relevance_threshold: float = 0.45


class EmbeddingsCfg(BaseModel):
    model: str = "BAAI/bge-m3"
    dim: int = 1024


class DedupCfg(BaseModel):
    near_dup_cosine: float = 0.95
    near_dup_window_days: int = 7


class LinksCfg(BaseModel):
    semantic_min_cosine: float = 0.80
    semantic_top_k: int = 10
    min_strength: float = 0.25
    max_per_article: int = 15
    entity_min_co_articles: int = 2


class StorageCfg(BaseModel):
    db_warn_ratio: float = 0.8
    db_limit_bytes: int = 524_288_000


class Config(BaseModel):
    schedule_hours: int = 2
    manual_keywords: list[str] = Field(default_factory=list)
    trends: TrendsCfg = Field(default_factory=TrendsCfg)
    crawl: CrawlCfg = Field(default_factory=CrawlCfg)
    rss: RssCfg = Field(default_factory=RssCfg)
    fetch: FetchCfg = Field(default_factory=FetchCfg)
    expansion: ExpansionCfg = Field(default_factory=ExpansionCfg)
    ai: AiCfg = Field(default_factory=AiCfg)
    embeddings: EmbeddingsCfg = Field(default_factory=EmbeddingsCfg)
    dedup: DedupCfg = Field(default_factory=DedupCfg)
    links: LinksCfg = Field(default_factory=LinksCfg)
    storage: StorageCfg = Field(default_factory=StorageCfg)

    @field_validator("manual_keywords", mode="before")
    @classmethod
    def _clean_manual(cls, v):
        if v is None:
            return []
        out: list[str] = []
        for raw in v:
            if raw is None:
                continue
            term = norm_term(str(raw))
            if term and term not in out:
                out.append(term)
        if len(out) > 10:
            raise ValueError("manual_keywords: tối đa 10 từ khóa")
        return out


def load_config(path: str | Path = "config.yaml") -> Config:
    p = Path(path)
    data = yaml.safe_load(p.read_text(encoding="utf-8")) if p.exists() else None
    return Config.model_validate(data or {})
```

`config.yaml`:
```yaml
schedule_hours: 2
manual_keywords: []      # để trống; muốn tìm thêm chủ đề thì điền, ví dụ ["xe điện", "bất động sản"]
trends:
  url: "https://trends.google.com/trending/rss?geo=VN"
  inactive_after_days: 3
crawl:
  max_active_keywords: 60
  max_news_calls_per_run: 40
  max_fetch_per_run: 200
rss:
  hl: vi
  gl: VN
  ceid: "VN:vi"
  delay_seconds: [3, 5]
fetch:
  timeout_seconds: 15
  per_domain_delay_seconds: 1
  retries: 2
  min_fulltext_chars: 300
  user_agent: "Mozilla/5.0 (compatible; TrinhSatBot/0.1)"
expansion:
  per_run: 5
  per_day: 10
  max_depth: 2
  inactive_after_days: 7
ai:
  model: claude-haiku-5-5
  daily_budget: 300
  canonical_batch_size: 50
  relevance_threshold: 0.45
embeddings:
  model: BAAI/bge-m3
  dim: 1024
dedup:
  near_dup_cosine: 0.95
  near_dup_window_days: 7
links:
  semantic_min_cosine: 0.80
  semantic_top_k: 10
  min_strength: 0.25
  max_per_article: 15
  entity_min_co_articles: 2
storage:
  db_warn_ratio: 0.8
  db_limit_bytes: 524288000
```

`.env.example`:
```dotenv
# Chuỗi kết nối Postgres của dự án Supabase chính (Session pooler, cổng 5432)
SUPABASE_DB_URL=
# Chuỗi kết nối Postgres của dự án Supabase dùng để test
TEST_DATABASE_URL=
# Dùng từ Kế hoạch 3
ANTHROPIC_API_KEY=
```

- [ ] **Step 6: Chạy test để thấy thành công**

Run: `.venv\Scripts\python -m pytest tests/test_textnorm.py tests/test_config.py -v`
Expected: 8 passed.

- [ ] **Step 7: Commit**

```powershell
git add pyproject.toml config.yaml .env.example trinhsat tests
git commit -m "feat: khung dự án, chuẩn hóa chuỗi và cấu hình"
```

---

### Task 2: Gọi Google có chờ tăng dần + đọc Google Trends RSS

**Files:**
- Create: `trinhsat/google_http.py`, `trinhsat/trends.py`
- Test: `tests/test_google_http.py`, `tests/test_trends.py`

**Interfaces:**
- Consumes: `norm_term` (Task 1).
- Produces:
  - `class GoogleBlocked(Exception)`; `looks_blocked(r: httpx.Response) -> bool`; `google_get(client: httpx.Client, url: str, waits=(30, 120, 480), sleep=time.sleep) -> httpx.Response`.
  - `@dataclass(frozen=True) TrendNews(url: str, title: str | None, source: str | None)`.
  - `@dataclass(frozen=True) TrendItem(term: str, traffic: int | None, published: datetime | None, news: tuple[TrendNews, ...])`.
  - `parse_traffic(raw: str | None) -> int | None`; `parse_trends(xml: bytes) -> list[TrendItem]`; `fetch_trends(client, url, sleep=time.sleep) -> list[TrendItem]`.

- [ ] **Step 1: Viết test thất bại**

`tests/test_google_http.py`:
```python
import httpx
import pytest

from trinhsat.google_http import GoogleBlocked, google_get


def _client(codes):
    seq = iter(codes)

    def handler(request):
        code = next(seq)
        body = b"unusual traffic from your computer network" if code == 200.5 else b"ok"
        return httpx.Response(200 if code == 200.5 else code, content=body)

    return httpx.Client(transport=httpx.MockTransport(handler))


def test_returns_after_retries():
    slept = []
    r = google_get(_client([429, 503, 200]), "https://news.google.com/x", sleep=slept.append)
    assert r.status_code == 200
    assert slept == [30, 120]


def test_raises_blocked_after_all_waits():
    slept = []
    with pytest.raises(GoogleBlocked):
        google_get(_client([429, 429, 429, 429]), "https://news.google.com/x", sleep=slept.append)
    assert slept == [30, 120, 480]


def test_unusual_traffic_page_counts_as_blocked():
    slept = []
    r = google_get(_client([200.5, 200]), "https://news.google.com/x", sleep=slept.append)
    assert r.content == b"ok"
    assert slept == [30]


def test_other_http_error_raises_immediately():
    with pytest.raises(httpx.HTTPStatusError):
        google_get(_client([404]), "https://news.google.com/x", sleep=lambda s: None)
```

`tests/test_trends.py`:
```python
from datetime import datetime, timezone

import httpx

from trinhsat.trends import TrendNews, fetch_trends, parse_traffic, parse_trends

FIXTURE = """<?xml version="1.0" encoding="UTF-8"?>
<rss xmlns:atom="http://www.w3.org/2005/Atom" xmlns:ht="https://trends.google.com/trending/rss" version="2.0">
<channel><title>Daily Search Trends</title>
<item><title>Bệnh  Viện</title><ht:approx_traffic>2,000+</ht:approx_traffic>
<pubDate>Tue, 1 Dec 2026 20:50:00 -0800</pubDate>
<ht:news_item><ht:news_item_title>Tin A</ht:news_item_title><ht:news_item_url>https://vnexpress.net/a-1.html</ht:news_item_url><ht:news_item_source>VnExpress</ht:news_item_source></ht:news_item>
<ht:news_item><ht:news_item_title>Tin B</ht:news_item_title><ht:news_item_url> https://kenh14.vn/b.chn </ht:news_item_url><ht:news_item_source>Kenh14.vn</ht:news_item_source></ht:news_item>
</item>
<item><title>uefa</title><ht:approx_traffic>10K+</ht:approx_traffic><pubDate>Tue, 1 Dec 2026 19:00:00 -0800</pubDate></item>
<item><title>   </title></item>
</channel></rss>""".encode("utf-8")


def test_parse_traffic():
    assert parse_traffic("100+") == 100
    assert parse_traffic("2,000+") == 2000
    assert parse_traffic("10K+") == 10000
    assert parse_traffic("1.5K+") == 1500
    assert parse_traffic("2M+") == 2_000_000
    assert parse_traffic("") is None
    assert parse_traffic(None) is None
    assert parse_traffic("nhiều") is None


def test_parse_trends_items():
    items = parse_trends(FIXTURE)
    assert [i.term for i in items] == ["bệnh viện", "uefa"]
    first = items[0]
    assert first.traffic == 2000
    assert first.published == datetime(2026, 12, 2, 4, 50, tzinfo=timezone.utc)
    assert first.news == (
        TrendNews("https://vnexpress.net/a-1.html", "Tin A", "VnExpress"),
        TrendNews("https://kenh14.vn/b.chn", "Tin B", "Kenh14.vn"),
    )
    assert items[1].news == ()


def test_fetch_trends_uses_client():
    client = httpx.Client(transport=httpx.MockTransport(lambda req: httpx.Response(200, content=FIXTURE)))
    items = fetch_trends(client, "https://trends.google.com/trending/rss?geo=VN", sleep=lambda s: None)
    assert len(items) == 2
```

- [ ] **Step 2: Chạy test để thấy thất bại**

Run: `.venv\Scripts\python -m pytest tests/test_google_http.py tests/test_trends.py -v`
Expected: FAIL với `ModuleNotFoundError`.

- [ ] **Step 3: Viết code**

`trinhsat/google_http.py`:
```python
import time

import httpx


class GoogleBlocked(Exception):
    """Google đang chặn (429/503/trang 'unusual traffic')."""


def looks_blocked(r: httpx.Response) -> bool:
    if r.status_code in (429, 503):
        return True
    if "/sorry/" in str(r.url):
        return True
    return b"unusual traffic" in r.content[:5000]


def google_get(client: httpx.Client, url: str, waits=(30, 120, 480), sleep=time.sleep) -> httpx.Response:
    for attempt in range(len(waits) + 1):
        r = client.get(url)
        if not looks_blocked(r):
            r.raise_for_status()
            return r
        if attempt < len(waits):
            sleep(waits[attempt])
    raise GoogleBlocked(url)
```

`trinhsat/trends.py`:
```python
import re
import time
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from datetime import datetime
from email.utils import parsedate_to_datetime

import httpx

from trinhsat.google_http import google_get
from trinhsat.textnorm import nfc, norm_term

HT = "{https://trends.google.com/trending/rss}"
_TRAFFIC = re.compile(r"(\d+(?:[.,]\d+)*)([KM]?)")


@dataclass(frozen=True)
class TrendNews:
    url: str
    title: str | None
    source: str | None


@dataclass(frozen=True)
class TrendItem:
    term: str
    traffic: int | None
    published: datetime | None
    news: tuple[TrendNews, ...]


def parse_traffic(raw: str | None) -> int | None:
    if not raw:
        return None
    s = raw.strip().upper().replace("+", "").replace(" ", "")
    m = _TRAFFIC.fullmatch(s)
    if not m:
        return None
    num, suffix = m.groups()
    if suffix:
        return int(float(num.replace(",", ".")) * {"K": 1_000, "M": 1_000_000}[suffix])
    return int(num.replace(",", "").replace(".", ""))


def _text(el, tag: str) -> str | None:
    v = el.findtext(tag)
    if v is None:
        return None
    v = nfc(v).strip()
    return v or None


def parse_trends(xml: bytes) -> list[TrendItem]:
    root = ET.fromstring(xml)
    out: list[TrendItem] = []
    for item in root.iter("item"):
        term = norm_term(item.findtext("title") or "")
        if not term:
            continue
        pub = item.findtext("pubDate")
        try:
            published = parsedate_to_datetime(pub) if pub else None
        except (TypeError, ValueError):
            published = None
        news = []
        for n in item.iter(f"{HT}news_item"):
            url = _text(n, f"{HT}news_item_url")
            if url:
                news.append(TrendNews(url, _text(n, f"{HT}news_item_title"), _text(n, f"{HT}news_item_source")))
        out.append(TrendItem(term, parse_traffic(item.findtext(f"{HT}approx_traffic")), published, tuple(news)))
    return out


def fetch_trends(client: httpx.Client, url: str, sleep=time.sleep) -> list[TrendItem]:
    return parse_trends(google_get(client, url, sleep=sleep).content)
```

- [ ] **Step 4: Chạy test để thấy thành công**

Run: `.venv\Scripts\python -m pytest tests/test_google_http.py tests/test_trends.py -v`
Expected: 7 passed.

- [ ] **Step 5: Commit**

```powershell
git add trinhsat/google_http.py trinhsat/trends.py tests/test_google_http.py tests/test_trends.py
git commit -m "feat: đọc Google Trends RSS và gọi Google có chờ tăng dần"
```

---

### Task 3: Google News RSS + giải mã link

**Files:**
- Create: `trinhsat/feeds.py`, `trinhsat/resolver.py`
- Test: `tests/test_feeds.py`, `tests/test_resolver.py`

**Interfaces:**
- Consumes: `RssCfg` (Task 1), `google_get` (Task 2).
- Produces:
  - `@dataclass(frozen=True) NewsItem(guid: str, title: str, google_url: str, published_raw: str | None, source_name: str | None, source_url: str | None, description: str | None)`.
  - `build_news_url(term: str, rss: RssCfg) -> str`; `parse_news(content: bytes) -> list[NewsItem]`; `fetch_news(client, term, rss, sleep=time.sleep) -> list[NewsItem]`.
  - `is_google_news_url(url: str) -> bool`; `resolve(url: str, decoder=None) -> str | None`.

- [ ] **Step 1: Viết test thất bại**

`tests/test_feeds.py`:
```python
import httpx

from trinhsat.config import RssCfg
from trinhsat.feeds import NewsItem, build_news_url, fetch_news, parse_news

FIXTURE = """<?xml version="1.0" encoding="UTF-8"?><rss version="2.0"><channel><title>x</title>
<item><title>Phát hiện 21 bệnh nhân vắng mặt - Laodong.vn</title>
<link>https://news.google.com/rss/articles/CBMiAAA?oc=5</link><guid isPermaLink="false">CBMiAAA</guid>
<pubDate>Wed, 02 Dec 2026 00:26:34 GMT</pubDate>
<description>&lt;a href="x"&gt;Phát hiện&lt;/a&gt;</description><source url="https://laodong.vn">Laodong.vn</source></item>
<item><title>Không có link</title><guid isPermaLink="false">X</guid></item>
</channel></rss>""".encode("utf-8")


def test_build_news_url():
    assert build_news_url("bệnh viện", RssCfg()) == (
        "https://news.google.com/rss/search?q=b%E1%BB%87nh+vi%E1%BB%87n&hl=vi&gl=VN&ceid=VN:vi"
    )


def test_parse_news():
    assert parse_news(FIXTURE) == [
        NewsItem(
            guid="CBMiAAA",
            title="Phát hiện 21 bệnh nhân vắng mặt - Laodong.vn",
            google_url="https://news.google.com/rss/articles/CBMiAAA?oc=5",
            published_raw="Wed, 02 Dec 2026 00:26:34 GMT",
            source_name="Laodong.vn",
            source_url="https://laodong.vn",
            description='<a href="x">Phát hiện</a>',
        )
    ]


def test_fetch_news():
    seen = []

    def handler(req):
        seen.append(str(req.url))
        return httpx.Response(200, content=FIXTURE)

    client = httpx.Client(transport=httpx.MockTransport(handler))
    assert len(fetch_news(client, "bệnh viện", RssCfg(), sleep=lambda s: None)) == 1
    assert seen[0].startswith("https://news.google.com/rss/search?q=")
```

`tests/test_resolver.py`:
```python
from trinhsat.resolver import is_google_news_url, resolve

G = "https://news.google.com/rss/articles/CBMiAAA?oc=5"


def test_is_google_news_url():
    assert is_google_news_url(G)
    assert not is_google_news_url("https://laodong.vn/a.ldo")


def test_non_google_url_returned_as_is():
    assert resolve("https://laodong.vn/a.ldo", decoder=lambda u: 1 / 0) == "https://laodong.vn/a.ldo"


def test_decoder_success():
    assert resolve(G, decoder=lambda u: {"success": True, "decoded_url": "https://laodong.vn/a.ldo"}) == "https://laodong.vn/a.ldo"


def test_decoder_failure_returns_none():
    assert resolve(G, decoder=lambda u: {"success": False, "message": "x"}) is None


def test_decoder_exception_returns_none():
    def boom(u):
        raise RuntimeError("network")

    assert resolve(G, decoder=boom) is None
```

- [ ] **Step 2: Chạy test để thấy thất bại**

Run: `.venv\Scripts\python -m pytest tests/test_feeds.py tests/test_resolver.py -v`
Expected: FAIL với `ModuleNotFoundError`.

- [ ] **Step 3: Viết code**

`trinhsat/feeds.py`:
```python
import time
from dataclasses import dataclass
from urllib.parse import urlencode

import feedparser
import httpx

from trinhsat.config import RssCfg
from trinhsat.google_http import google_get
from trinhsat.textnorm import nfc


@dataclass(frozen=True)
class NewsItem:
    guid: str
    title: str
    google_url: str
    published_raw: str | None
    source_name: str | None
    source_url: str | None
    description: str | None


def build_news_url(term: str, rss: RssCfg) -> str:
    q = urlencode({"q": term, "hl": rss.hl, "gl": rss.gl, "ceid": rss.ceid}, safe=":")
    return f"https://news.google.com/rss/search?{q}"


def parse_news(content: bytes) -> list[NewsItem]:
    out: list[NewsItem] = []
    for e in feedparser.parse(content).entries:
        link = e.get("link")
        guid = e.get("id") or link
        if not link or not guid:
            continue
        src = e.get("source") or {}
        out.append(
            NewsItem(
                guid=guid,
                title=nfc(e.get("title", "")).strip(),
                google_url=link,
                published_raw=e.get("published"),
                source_name=src.get("title"),
                source_url=src.get("href"),
                description=e.get("summary"),
            )
        )
    return out


def fetch_news(client: httpx.Client, term: str, rss: RssCfg, sleep=time.sleep) -> list[NewsItem]:
    return parse_news(google_get(client, build_news_url(term, rss), sleep=sleep).content)
```

`trinhsat/resolver.py`:
```python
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
```

- [ ] **Step 4: Chạy test để thấy thành công**

Run: `.venv\Scripts\python -m pytest tests/test_feeds.py tests/test_resolver.py -v`
Expected: 8 passed.

- [ ] **Step 5: Commit**

```powershell
git add trinhsat/feeds.py trinhsat/resolver.py tests/test_feeds.py tests/test_resolver.py
git commit -m "feat: đọc Google News RSS và giải mã link gốc"
```

---

### Task 4: Tải trang (robots, giãn cách, thử lại, trang kiểm tra bot) và bóc nội dung

**Files:**
- Create: `trinhsat/fetcher.py`, `trinhsat/extractor.py`
- Test: `tests/test_fetcher.py`, `tests/test_extractor.py`

**Interfaces:**
- Produces:
  - `@dataclass(frozen=True) FetchResult(status: str, url: str, html: str | None = None, http_status: int | None = None)` — `status ∈ {'ok','challenge','forbidden','robots','failed'}`.
  - `is_challenge(html: str) -> bool`.
  - `class Fetcher(client, *, user_agent, per_domain_delay=1.0, retries=2, backoff=(2, 6), sleep=time.sleep, clock=time.monotonic)` với `fetch(url: str) -> FetchResult`.
  - `@dataclass(frozen=True) Extracted(text: str, title: str | None, author: str | None, date_raw: str | None, published_meta: str | None, image: str | None, canonical: str | None, sitename: str | None)`; `extract(html: str, url: str) -> Extracted | None`.

- [ ] **Step 1: Viết test thất bại**

`tests/test_fetcher.py`:
```python
import httpx

from trinhsat.fetcher import Fetcher, is_challenge

CHALLENGE = '<html><body><script>document.cookie="D1N=abc; path=/";window.location.reload(true);</script></body></html>'
UA = "Mozilla/5.0 (compatible; TrinhSatBot/0.1)"


def make(handler_map, slept=None):
    calls = {}

    def handler(req):
        path = req.url.path
        calls[path] = calls.get(path, 0) + 1
        resp = handler_map[path]
        if callable(resp):
            resp = resp(calls[path])
        return resp

    client = httpx.Client(transport=httpx.MockTransport(handler))
    f = Fetcher(client, user_agent=UA, sleep=(slept.append if slept is not None else (lambda s: None)), clock=lambda: 0.0)
    return f, calls


ROBOTS = httpx.Response(200, text="User-agent: *\nDisallow: /private\n")


def test_is_challenge():
    assert is_challenge(CHALLENGE)
    assert not is_challenge("<html><body><p>Bài báo</p></body></html>")


def test_ok():
    f, _ = make({"/robots.txt": ROBOTS, "/ok": httpx.Response(200, text="<p>hi</p>")})
    r = f.fetch("https://a.vn/ok")
    assert (r.status, r.html, r.http_status) == ("ok", "<p>hi</p>", 200)


def test_robots_disallow():
    f, calls = make({"/robots.txt": ROBOTS})
    assert f.fetch("https://a.vn/private/x").status == "robots"
    assert "/private/x" not in calls


def test_missing_robots_allows():
    f, _ = make({"/robots.txt": httpx.Response(404), "/ok": httpx.Response(200, text="x")})
    assert f.fetch("https://a.vn/ok").status == "ok"


def test_forbidden_and_challenge():
    f, _ = make({
        "/robots.txt": ROBOTS,
        "/paywall": httpx.Response(403),
        "/bot": httpx.Response(200, text=CHALLENGE),
    })
    assert f.fetch("https://a.vn/paywall").status == "forbidden"
    assert f.fetch("https://a.vn/bot").status == "challenge"


def test_retry_5xx_then_ok():
    slept = []
    f, calls = make({
        "/robots.txt": ROBOTS,
        "/flaky": lambda n: httpx.Response(503) if n == 1 else httpx.Response(200, text="ok"),
    }, slept)
    assert f.fetch("https://a.vn/flaky").status == "ok"
    assert calls["/flaky"] == 2
    assert 2 in slept


def test_404_fails_without_retry():
    f, calls = make({"/robots.txt": ROBOTS, "/gone": httpx.Response(404)})
    r = f.fetch("https://a.vn/gone")
    assert (r.status, r.http_status) == ("failed", 404)
    assert calls["/gone"] == 1


def test_per_domain_delay():
    slept = []
    f, _ = make({"/robots.txt": ROBOTS, "/a": httpx.Response(200, text="a"), "/b": httpx.Response(200, text="b")}, slept)
    f.fetch("https://a.vn/a")
    f.fetch("https://a.vn/b")
    assert slept == [1.0]
```

`tests/test_extractor.py`:
```python
from trinhsat.extractor import extract

P = ("Giá vàng miếng SJC sáng nay tăng thêm 500.000 đồng mỗi lượng, lên mức 92,5 triệu đồng, "
     "theo bảng giá niêm yết của Công ty Vàng bạc Đá quý Sài Gòn tại Thành phố Hồ Chí Minh. ")
HTML = (
    "<html><head><title>Giá vàng</title>"
    '<link rel="canonical" href="https://vnexpress.net/bai-viet-1.html">'
    '<meta property="article:published_time" content="2026-12-02T08:30:00+07:00"></head>'
    "<body><nav>Trang chủ | Thời sự</nav><article><h1>Giá vàng hôm nay tăng mạnh</h1>"
    + "".join(f"<p>{P}Đoạn {i}.</p>" for i in range(5))
    + "</article><footer>Bản quyền</footer></body></html>"
)


def test_extract_article():
    ex = extract(HTML, "https://vnexpress.net/bai-viet-1.html")
    assert ex is not None
    assert "92,5 triệu đồng" in ex.text
    assert len(ex.text) > 300
    assert "Bản quyền" not in ex.text
    assert ex.title == "Giá vàng hôm nay tăng mạnh"
    assert ex.canonical == "https://vnexpress.net/bai-viet-1.html"
    assert ex.published_meta == "2026-12-02T08:30:00+07:00"
    assert ex.date_raw == "2026-12-02"


def test_extract_empty_page():
    assert extract("<html><body></body></html>", "https://a.vn/x") is None
```

- [ ] **Step 2: Chạy test để thấy thất bại**

Run: `.venv\Scripts\python -m pytest tests/test_fetcher.py tests/test_extractor.py -v`
Expected: FAIL với `ModuleNotFoundError`.

- [ ] **Step 3: Viết code**

`trinhsat/fetcher.py`:
```python
import time
from dataclasses import dataclass
from urllib.parse import urlparse
from urllib.robotparser import RobotFileParser

import httpx


@dataclass(frozen=True)
class FetchResult:
    status: str  # 'ok' | 'challenge' | 'forbidden' | 'robots' | 'failed'
    url: str
    html: str | None = None
    http_status: int | None = None


def is_challenge(html: str) -> bool:
    """Trang kiểm tra bot: rất ngắn, đặt cookie bằng JS rồi tải lại. Không vượt."""
    head = html[:3000].lower()
    return len(html) < 3000 and "document.cookie" in head and "location.reload" in head


class Fetcher:
    def __init__(self, client: httpx.Client, *, user_agent: str, per_domain_delay: float = 1.0,
                 retries: int = 2, backoff=(2, 6), sleep=time.sleep, clock=time.monotonic):
        self.client = client
        self.ua = user_agent
        self.delay = per_domain_delay
        self.retries = retries
        self.backoff = backoff
        self.sleep = sleep
        self.clock = clock
        self._last: dict[str, float] = {}
        self._robots: dict[str, RobotFileParser | None] = {}

    def _wait(self, domain: str) -> None:
        last = self._last.get(domain)
        if last is not None:
            gap = self.clock() - last
            if gap < self.delay:
                self.sleep(self.delay - gap)
        self._last[domain] = self.clock()

    def _allowed(self, url: str) -> bool:
        p = urlparse(url)
        base = f"{p.scheme}://{p.netloc}"
        if base not in self._robots:
            rp: RobotFileParser | None = RobotFileParser()
            try:
                r = self.client.get(base + "/robots.txt")
                if r.status_code >= 400:
                    rp = None
                else:
                    rp.parse(r.text.splitlines())
            except httpx.HTTPError:
                rp = None
            self._robots[base] = rp
        rp = self._robots[base]
        return True if rp is None else rp.can_fetch(self.ua, url)

    def fetch(self, url: str) -> FetchResult:
        if not self._allowed(url):
            return FetchResult("robots", url)
        domain = urlparse(url).netloc
        last_status = None
        for attempt in range(self.retries + 1):
            self._wait(domain)
            try:
                r = self.client.get(url)
            except httpx.HTTPError:
                r = None
            if r is not None:
                last_status = r.status_code
                final = str(r.url)
                if r.status_code in (401, 402, 403, 451):
                    return FetchResult("forbidden", final, None, r.status_code)
                if r.status_code < 400:
                    html = r.text
                    if is_challenge(html):
                        return FetchResult("challenge", final, None, r.status_code)
                    return FetchResult("ok", final, html, r.status_code)
                if r.status_code < 500 and r.status_code != 429:
                    return FetchResult("failed", final, None, r.status_code)
            if attempt < self.retries:
                self.sleep(self.backoff[min(attempt, len(self.backoff) - 1)])
        return FetchResult("failed", url, None, last_status)
```

`trinhsat/extractor.py`:
```python
import json
from dataclasses import dataclass

import lxml.html
import trafilatura


@dataclass(frozen=True)
class Extracted:
    text: str
    title: str | None
    author: str | None
    date_raw: str | None
    published_meta: str | None
    image: str | None
    canonical: str | None
    sitename: str | None


def _first(doc, xpath: str) -> str | None:
    vals = [v.strip() for v in doc.xpath(xpath) if v and v.strip()]
    return vals[0] if vals else None


def extract(html: str, url: str) -> Extracted | None:
    raw = trafilatura.extract(html, url=url, output_format="json", with_metadata=True,
                              include_comments=False, include_tables=False)
    if not raw:
        return None
    j = json.loads(raw)
    text = (j.get("text") or "").strip()
    if not text:
        return None
    try:
        doc = lxml.html.fromstring(html)
        canonical = _first(doc, '//link[@rel="canonical"]/@href')
        published_meta = _first(doc, '//meta[@property="article:published_time"]/@content') or _first(
            doc, '//meta[@itemprop="datePublished"]/@content')
    except (ValueError, lxml.etree.ParserError):
        canonical = published_meta = None
    return Extracted(text=text, title=j.get("title"), author=j.get("author"), date_raw=j.get("date"),
                     published_meta=published_meta, image=j.get("image"), canonical=canonical,
                     sitename=j.get("sitename"))
```

- [ ] **Step 4: Chạy test để thấy thành công**

Run: `.venv\Scripts\python -m pytest tests/test_fetcher.py tests/test_extractor.py -v`
Expected: 10 passed.

- [ ] **Step 5: Commit**

```powershell
git add trinhsat/fetcher.py trinhsat/extractor.py tests/test_fetcher.py tests/test_extractor.py
git commit -m "feat: tải trang lịch sự và bóc nội dung bài báo"
```

---

### Task 5: Thứ tự ưu tiên từ khóa + `MemoryDb`

**Files:**
- Create: `trinhsat/keywords.py`, `trinhsat/memdb.py`
- Test: `tests/test_keywords.py`, `tests/test_memdb.py`

**Interfaces:**
- Consumes: `NewsItem` (Task 3), `TrendNews` (Task 2).
- Produces: `order_keywords(rows: list[dict], limit: int) -> list[dict]`; `class MemoryDb` có đủ các hàm trong “Giao diện DB dùng chung”, cộng thuộc tính `keywords: dict[int, dict]`, `raw: dict[int, dict]`, `runs: dict[int, dict]`, `snapshots: list[dict]` để test đọc.

- [ ] **Step 1: Viết test thất bại**

`tests/test_keywords.py`:
```python
from datetime import datetime, timedelta, timezone

from trinhsat.keywords import order_keywords

T0 = datetime(2026, 12, 2, tzinfo=timezone.utc)


def row(id, depth=0, pinned=False, traffic=None, last=None):
    return {"id": id, "term": f"k{id}", "depth": depth, "origin": "trend", "pinned_manual": pinned,
            "root_traffic": traffic, "last_called_at": last}


def test_order():
    rows = [
        row(1, depth=1, traffic=5000),
        row(2, depth=0, traffic=100),
        row(3, depth=0, traffic=2000, last=T0),
        row(4, depth=0, traffic=2000, last=None),
        row(5, depth=0, pinned=True),
        row(6, depth=0, traffic=2000, last=T0 - timedelta(hours=5)),
    ]
    assert [r["id"] for r in order_keywords(rows, 10)] == [5, 4, 6, 3, 2, 1]


def test_limit():
    assert len(order_keywords([row(i) for i in range(1, 6)], 3)) == 3
```

`tests/test_memdb.py`:
```python
from datetime import datetime, timedelta, timezone

from trinhsat.feeds import NewsItem
from trinhsat.memdb import MemoryDb
from trinhsat.trends import TrendNews

T0 = datetime(2026, 12, 2, tzinfo=timezone.utc)
ITEM = NewsItem("g1", "Tiêu đề", "https://news.google.com/rss/articles/g1", None, "VnExpress", "https://vnexpress.net", None)


def test_trend_upsert_and_snapshot():
    db = MemoryDb()
    a = db.upsert_trend("uefa", 200, T0)
    b = db.upsert_trend("uefa", 500, T0 + timedelta(hours=2))
    assert a == b
    assert db.keywords[a]["trend_first_seen_at"] == T0
    assert [s["approx_traffic"] for s in db.snapshots] == [200, 500]
    assert db.active_keyword_rows()[0]["root_traffic"] == 500


def test_sync_manual():
    db = MemoryDb()
    t = db.upsert_trend("xe điện", 100, T0)
    db.sync_manual(["xe điện", "bất động sản"])
    by_term = {k["term"]: k for k in db.keywords.values()}
    assert by_term["xe điện"]["origin"] == "trend" and by_term["xe điện"]["pinned_manual"]
    assert by_term["bất động sản"]["origin"] == "manual"
    db.sync_manual([])
    assert not by_term["bất động sản"]["active"]
    assert db.keywords[t]["active"] and not db.keywords[t]["pinned_manual"]


def test_trend_lifecycle():
    db = MemoryDb()
    old = db.upsert_trend("cũ", None, T0 - timedelta(days=4))
    pinned = db.upsert_trend("ghim", None, T0 - timedelta(days=4))
    db.sync_manual(["ghim"])
    new = db.upsert_trend("mới", None, T0)
    db.apply_trend_lifecycle(T0, 3)
    assert not db.keywords[old]["active"]
    assert db.keywords[pinned]["active"]
    assert db.keywords[new]["active"]


def test_raw_insert_pending_and_save():
    db = MemoryDb()
    k = db.upsert_trend("uefa", None, T0)
    assert db.insert_raw_news(k, ITEM) is True
    assert db.insert_raw_news(k, ITEM) is False
    assert db.insert_raw_trend_news(k, TrendNews("https://kenh14.vn/b.chn", "B", "Kenh14.vn"), T0) is True
    assert db.raw[2]["rss_published"] == "2026-12-02T00:00:00+00:00"
    pending = db.pending_raw(10)
    assert len(pending) == 2
    rid = pending[0]["id"]
    db.save_fetch(rid, status="ok", resolved_url="https://vnexpress.net/a", raw_text="nội dung", meta={"title": "A"})
    r = db.raw[rid]
    assert (r["fetch_status"], r["attempts"], r["raw_meta"]["title"]) == ("ok", 1, "A")
    assert len(db.pending_raw(10)) == 1


def test_pending_stops_after_4_attempts():
    db = MemoryDb()
    k = db.upsert_trend("uefa", None, T0)
    db.insert_raw_news(k, ITEM)
    rid = db.pending_raw(1)[0]["id"]
    for _ in range(4):
        db.save_fetch(rid, status="unresolved")
    assert db.pending_raw(10) == []


def test_runs():
    db = MemoryDb()
    rid = db.start_run(T0)
    db.finish_run(rid, "ok", {"x": 1}, [], None)
    assert db.runs[rid]["status"] == "ok"
```

- [ ] **Step 2: Chạy test để thấy thất bại**

Run: `.venv\Scripts\python -m pytest tests/test_keywords.py tests/test_memdb.py -v`
Expected: FAIL với `ModuleNotFoundError`.

- [ ] **Step 3: Viết code**

`trinhsat/keywords.py`:
```python
from datetime import datetime, timezone

_EPOCH = datetime(1970, 1, 1, tzinfo=timezone.utc)


def order_keywords(rows: list[dict], limit: int) -> list[dict]:
    """Spec 12.4: tự nhập trước → độ sâu tăng dần → lượt tìm (gốc) giảm dần → lâu chưa gọi nhất → id."""

    def key(r: dict):
        last = r.get("last_called_at")
        return (
            0 if r.get("pinned_manual") else 1,
            r["depth"],
            -(r.get("root_traffic") or 0),
            0 if last is None else 1,
            last or _EPOCH,
            r["id"],
        )

    return sorted(rows, key=key)[:limit]
```

`trinhsat/memdb.py`:
```python
import itertools
from datetime import datetime, timedelta


class MemoryDb:
    """DB trong bộ nhớ, cùng giao diện với trinhsat.db.Db. Dùng cho test và --dry-run."""

    def __init__(self):
        self.keywords: dict[int, dict] = {}
        self.snapshots: list[dict] = []
        self.raw: dict[int, dict] = {}
        self.runs: dict[int, dict] = {}
        self._kid = itertools.count(1)
        self._rid = itertools.count(1)
        self._runid = itertools.count(1)
        self._clock = itertools.count(1)  # "thời điểm" tăng dần cho fetched_at / cleaned_at

    # --- runs ---
    def start_run(self, now: datetime) -> int:
        rid = next(self._runid)
        self.runs[rid] = {"id": rid, "started_at": now, "status": "running"}
        return rid

    def finish_run(self, run_id, status, stats, warnings, db_size) -> None:
        self.runs[run_id].update(status=status, stats=dict(stats), warnings=list(warnings), db_size_bytes=db_size)

    def db_size_bytes(self):
        return None

    # --- keywords ---
    def _by_term(self, term: str) -> dict | None:
        return next((k for k in self.keywords.values() if k["term"] == term), None)

    def _new_keyword(self, **kw) -> dict:
        kid = next(self._kid)
        row = {"id": kid, "depth": 0, "parent_id": None, "active": True, "pinned_manual": False,
               "trend_first_seen_at": None, "trend_last_seen_at": None, "last_called_at": None,
               "last_new_article_at": None, **kw}
        self.keywords[kid] = row
        return row

    def sync_manual(self, terms: list[str]) -> None:
        for term in terms:
            k = self._by_term(term)
            if k is None:
                self._new_keyword(term=term, origin="manual", pinned_manual=True)
            else:
                k.update(pinned_manual=True, active=True, depth=0, parent_id=None)
                if k["origin"] != "trend":
                    k["origin"] = "manual"
        for k in self.keywords.values():
            if k["pinned_manual"] and k["term"] not in terms:
                k["pinned_manual"] = False
                if k["origin"] == "manual":
                    k["active"] = False

    def upsert_trend(self, term, traffic, seen_at) -> int:
        k = self._by_term(term)
        if k is None:
            k = self._new_keyword(term=term, origin="trend", trend_first_seen_at=seen_at)
        k.update(origin="trend", depth=0, parent_id=None, active=True, trend_last_seen_at=seen_at)
        if k["trend_first_seen_at"] is None:
            k["trend_first_seen_at"] = seen_at
        if traffic is not None:
            self.snapshots.append({"keyword_id": k["id"], "seen_at": seen_at, "approx_traffic": traffic})
        return k["id"]

    def apply_trend_lifecycle(self, now, inactive_after_days) -> None:
        cutoff = now - timedelta(days=inactive_after_days)
        for k in self.keywords.values():
            if (k["origin"] == "trend" and k["active"] and not k["pinned_manual"]
                    and k["trend_last_seen_at"] is not None and k["trend_last_seen_at"] < cutoff):
                k["active"] = False

    def _root(self, k: dict) -> dict:
        hops = 0
        while k["parent_id"] is not None and hops < 5:
            k = self.keywords[k["parent_id"]]
            hops += 1
        return k

    def _latest_traffic(self, keyword_id: int):
        snaps = [s for s in self.snapshots if s["keyword_id"] == keyword_id]
        return max(snaps, key=lambda s: s["seen_at"])["approx_traffic"] if snaps else None

    def active_keyword_rows(self) -> list[dict]:
        out = []
        for k in self.keywords.values():
            if k["active"]:
                out.append({"id": k["id"], "term": k["term"], "depth": k["depth"], "origin": k["origin"],
                            "pinned_manual": k["pinned_manual"],
                            "root_traffic": self._latest_traffic(self._root(k)["id"]),
                            "last_called_at": k["last_called_at"]})
        return out

    def mark_called(self, keyword_id, now, got_new) -> None:
        k = self.keywords[keyword_id]
        k["last_called_at"] = now
        if got_new:
            k["last_new_article_at"] = now

    # --- raw_articles ---
    def _guid_exists(self, guid: str) -> bool:
        return any(r["google_guid"] == guid for r in self.raw.values())

    def _insert_raw(self, **row) -> bool:
        if self._guid_exists(row["google_guid"]):
            return False
        rid = next(self._rid)
        self.raw[rid] = {"id": rid, "resolved_url": None, "raw_text": None, "raw_meta": {},
                         "fetch_status": "pending", "attempts": 0, "fetched_at": None, **row}
        return True

    def insert_raw_news(self, keyword_id, item) -> bool:
        return self._insert_raw(origin="news_rss", google_guid=item.guid, google_url=item.google_url,
                                keyword_id=keyword_id, rss_title=item.title, rss_description=item.description,
                                rss_published=item.published_raw, rss_source_name=item.source_name,
                                rss_source_url=item.source_url)

    def insert_raw_trend_news(self, keyword_id, news, published=None) -> bool:
        return self._insert_raw(origin="trends", google_guid="trend:" + news.url, google_url=None,
                                keyword_id=keyword_id, rss_title=news.title, rss_description=None,
                                rss_published=published.isoformat() if published else None,
                                rss_source_name=news.source, rss_source_url=None, resolved_url_hint=news.url)

    def pending_raw(self, limit: int) -> list[dict]:
        rows = [r for r in self.raw.values()
                if r["fetch_status"] in ("pending", "unresolved", "no_fulltext", "failed") and r["attempts"] < 4]
        rows.sort(key=lambda r: r["id"])
        return [{"id": r["id"], "google_url": r["google_url"],
                 "resolved_url": r["resolved_url"] or r.get("resolved_url_hint"),
                 "attempts": r["attempts"], "fetch_status": r["fetch_status"]} for r in rows[:limit]]

    def save_fetch(self, raw_id, *, status, resolved_url=None, raw_text=None, meta=None) -> None:
        r = self.raw[raw_id]
        r["fetch_status"] = status
        if resolved_url is not None:
            r["resolved_url"] = resolved_url
        if raw_text is not None:
            r["raw_text"] = raw_text
        r["raw_meta"] = {**r["raw_meta"], **(meta or {})}
        r["attempts"] += 1
        r["fetched_at"] = next(self._clock)
```

> Ghi chú: với bài từ Trends, link gốc đã có sẵn. `MemoryDb` giữ nó ở `resolved_url_hint`; `Db` (Task 6) ghi thẳng vào cột `resolved_url` khi chèn — `pending_raw` của cả hai đều trả link này trong khóa `resolved_url`.

- [ ] **Step 4: Chạy test để thấy thành công**

Run: `.venv\Scripts\python -m pytest tests/test_keywords.py tests/test_memdb.py -v`
Expected: 8 passed.

- [ ] **Step 5: Commit**

```powershell
git add trinhsat/keywords.py trinhsat/memdb.py tests/test_keywords.py tests/test_memdb.py
git commit -m "feat: thứ tự ưu tiên từ khóa và MemoryDb"
```

---

### Task 6: Schema Supabase, migrate và lớp `Db`  ⛔ CẦN KHÓA

**Files:**
- Create: `sql/migrations/001_crawl.sql`, `trinhsat/migrate.py`, `trinhsat/db.py`, `tests/conftest.py`
- Test: `tests/test_db.py`

**Interfaces:**
- Consumes: `NewsItem`, `TrendNews`, giao diện DB dùng chung.
- Produces: `apply_migrations(conn) -> list[str]`; `connect(dsn: str) -> psycopg.Connection`; `class Db(conn)` với `Db.connect(dsn) -> Db` và đủ các hàm trong giao diện chung; fixture pytest `pg` (kết nối tới một schema tạm đã chạy migration).

- [ ] **Step 1: ⛔ DỪNG — hỏi người dùng khóa**

Hỏi người dùng (không tự tạo, không đoán):
1. Tạo **2 dự án Supabase**: `trinhsat` và `trinhsat-test` (gói miễn phí).
2. Ở mỗi dự án: *Project Settings → Database → Connection string → Session pooler* (cổng 5432), thay `[YOUR-PASSWORD]` bằng mật khẩu DB.
3. Dán vào `.env` (tự tạo từ `.env.example`): `SUPABASE_DB_URL=` (dự án chính) và `TEST_DATABASE_URL=` (dự án test).

Chỉ tiếp tục khi người dùng xác nhận đã điền. Kiểm tra (không in giá trị ra):
```powershell
.venv\Scripts\python -c "from dotenv import dotenv_values as d; v=d('.env'); print({k: bool(v.get(k)) for k in ['SUPABASE_DB_URL','TEST_DATABASE_URL']})"
```
Expected: `{'SUPABASE_DB_URL': True, 'TEST_DATABASE_URL': True}`.

- [ ] **Step 2: Viết migration**

`sql/migrations/001_crawl.sql`:
```sql
CREATE TABLE keywords (
  id                   bigserial PRIMARY KEY,
  term                 text NOT NULL UNIQUE,
  depth                smallint NOT NULL DEFAULT 0 CHECK (depth BETWEEN 0 AND 2),
  parent_id            bigint REFERENCES keywords(id) ON DELETE SET NULL,
  origin               text NOT NULL CHECK (origin IN ('trend', 'manual', 'auto')),
  active               boolean NOT NULL DEFAULT true,
  pinned_manual        boolean NOT NULL DEFAULT false,
  trend_first_seen_at  timestamptz,
  trend_last_seen_at   timestamptz,
  last_called_at       timestamptz,
  last_new_article_at  timestamptz,
  created_at           timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX keywords_parent_idx ON keywords(parent_id);
CREATE INDEX keywords_active_idx ON keywords(active);

CREATE TABLE trend_snapshots (
  keyword_id      bigint NOT NULL REFERENCES keywords(id) ON DELETE CASCADE,
  seen_at         timestamptz NOT NULL,
  approx_traffic  int NOT NULL,
  PRIMARY KEY (keyword_id, seen_at)
);

CREATE TABLE raw_articles (
  id               uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  origin           text NOT NULL CHECK (origin IN ('news_rss', 'trends')),
  google_guid      text NOT NULL UNIQUE,
  google_url       text,
  keyword_id       bigint REFERENCES keywords(id) ON DELETE SET NULL,
  rss_title        text,
  rss_description  text,
  rss_published    text,
  rss_source_name  text,
  rss_source_url   text,
  resolved_url     text,
  raw_text         text,
  raw_meta         jsonb NOT NULL DEFAULT '{}'::jsonb,
  fetch_status     text NOT NULL DEFAULT 'pending'
                   CHECK (fetch_status IN ('pending', 'ok', 'unresolved', 'no_fulltext', 'failed')),
  attempts         smallint NOT NULL DEFAULT 0,
  fetched_at       timestamptz,
  created_at       timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX raw_articles_status_idx ON raw_articles(fetch_status, attempts);
CREATE INDEX raw_articles_keyword_idx ON raw_articles(keyword_id);

CREATE TABLE runs (
  id             bigserial PRIMARY KEY,
  started_at     timestamptz NOT NULL,
  finished_at    timestamptz,
  status         text NOT NULL CHECK (status IN ('running', 'ok', 'partial', 'blocked', 'failed')),
  stats          jsonb NOT NULL DEFAULT '{}'::jsonb,
  db_size_bytes  bigint,
  warnings       text[] NOT NULL DEFAULT '{}'
);

ALTER TABLE keywords ENABLE ROW LEVEL SECURITY;
ALTER TABLE trend_snapshots ENABLE ROW LEVEL SECURITY;
ALTER TABLE raw_articles ENABLE ROW LEVEL SECURITY;
ALTER TABLE runs ENABLE ROW LEVEL SECURITY;
```

> RLS bật nhưng không có policy nào: vai trò `anon`/`authenticated` của Supabase không đọc/ghi được. Crawler kết nối bằng user `postgres` nên không bị ảnh hưởng. Quyền đọc cho trang web được mở ở Kế hoạch 4.

- [ ] **Step 3: Viết test thất bại**

`tests/conftest.py`:
```python
import os
import uuid

import pytest
from dotenv import load_dotenv

load_dotenv()


@pytest.fixture
def pg():
    dsn = os.environ.get("TEST_DATABASE_URL")
    if not dsn:
        pytest.skip("TEST_DATABASE_URL chưa được đặt trong .env")
    from trinhsat.db import connect
    from trinhsat.migrate import apply_migrations

    schema = "t_" + uuid.uuid4().hex[:10]
    conn = connect(dsn)
    conn.execute(f'CREATE SCHEMA "{schema}"')
    conn.execute(f'SET search_path TO "{schema}", public, extensions')
    apply_migrations(conn)
    try:
        yield conn
    finally:
        conn.execute(f'DROP SCHEMA "{schema}" CASCADE')
        conn.close()
```

`tests/test_db.py`:
```python
from datetime import datetime, timedelta, timezone

import pytest

from trinhsat.db import Db
from trinhsat.feeds import NewsItem
from trinhsat.trends import TrendNews

pytestmark = pytest.mark.db
T0 = datetime(2026, 12, 2, tzinfo=timezone.utc)
ITEM = NewsItem("g1", "Tiêu đề", "https://news.google.com/rss/articles/g1", "Wed, 02 Dec 2026 00:26:34 GMT",
                "VnExpress", "https://vnexpress.net", "<a>x</a>")


def test_migrations_idempotent(pg):
    from trinhsat.migrate import apply_migrations
    assert apply_migrations(pg) == []


def test_trend_upsert_snapshot_and_root_traffic(pg):
    db = Db(pg)
    a = db.upsert_trend("uefa", 200, T0)
    b = db.upsert_trend("uefa", 500, T0 + timedelta(hours=2))
    assert a == b
    pg.execute("INSERT INTO keywords(term, depth, parent_id, origin) VALUES ('real madrid', 1, %s, 'auto')", (a,))
    rows = {r["term"]: r for r in db.active_keyword_rows()}
    assert rows["uefa"]["root_traffic"] == 500
    assert rows["real madrid"]["root_traffic"] == 500


def test_sync_manual_and_lifecycle(pg):
    db = Db(pg)
    db.upsert_trend("xe điện", 100, T0 - timedelta(days=5))
    db.upsert_trend("cũ", 100, T0 - timedelta(days=5))
    db.sync_manual(["xe điện", "bất động sản"])
    db.apply_trend_lifecycle(T0, 3)
    rows = {r["term"]: r for r in pg.execute("SELECT term, origin, active, pinned_manual FROM keywords").fetchall()}
    assert rows["xe điện"] == {"term": "xe điện", "origin": "trend", "active": True, "pinned_manual": True}
    assert rows["bất động sản"]["origin"] == "manual"
    assert rows["cũ"]["active"] is False
    db.sync_manual([])
    rows = {r["term"]: r for r in pg.execute("SELECT term, active, pinned_manual FROM keywords").fetchall()}
    assert rows["bất động sản"]["active"] is False
    assert rows["xe điện"]["pinned_manual"] is False


def test_raw_flow(pg):
    db = Db(pg)
    k = db.upsert_trend("uefa", None, T0)
    assert db.insert_raw_news(k, ITEM) is True
    assert db.insert_raw_news(k, ITEM) is False
    assert db.insert_raw_trend_news(k, TrendNews("https://kenh14.vn/b.chn", "B", "Kenh14.vn")) is True
    pending = db.pending_raw(10)
    assert {p["resolved_url"] for p in pending} == {None, "https://kenh14.vn/b.chn"}
    rid = next(p["id"] for p in pending if p["resolved_url"] is None)
    db.save_fetch(rid, status="ok", resolved_url="https://vnexpress.net/a", raw_text="nội dung", meta={"title": "A"})
    db.save_fetch(rid, status="ok", meta={"author": "B"})
    r = pg.execute("SELECT fetch_status, attempts, resolved_url, raw_meta FROM raw_articles WHERE id=%s", (rid,)).fetchone()
    assert r["fetch_status"] == "ok" and r["attempts"] == 2
    assert r["resolved_url"] == "https://vnexpress.net/a"
    assert r["raw_meta"] == {"title": "A", "author": "B"}
    db.mark_called(k, T0, True)
    assert pg.execute("SELECT last_new_article_at FROM keywords WHERE id=%s", (k,)).fetchone()["last_new_article_at"] == T0


def test_runs_and_size(pg):
    db = Db(pg)
    rid = db.start_run(T0)
    db.finish_run(rid, "partial", {"news_new": 3}, ["trends_error:X"], 123)
    r = pg.execute("SELECT status, stats, warnings, db_size_bytes, finished_at FROM runs WHERE id=%s", (rid,)).fetchone()
    assert (r["status"], r["stats"], r["warnings"], r["db_size_bytes"]) == ("partial", {"news_new": 3}, ["trends_error:X"], 123)
    assert r["finished_at"] is not None
    assert db.db_size_bytes() > 0
```

- [ ] **Step 4: Chạy test để thấy thất bại**

Run: `.venv\Scripts\python -m pytest tests/test_db.py -v -m db`
Expected: FAIL với `ModuleNotFoundError: No module named 'trinhsat.db'`.

- [ ] **Step 5: Viết code**

`trinhsat/migrate.py`:
```python
import os
from pathlib import Path

from dotenv import load_dotenv

MIGRATIONS = Path(__file__).resolve().parents[1] / "sql" / "migrations"


def apply_migrations(conn) -> list[str]:
    """Chạy các file .sql chưa áp dụng, theo thứ tự tên. Trả về danh sách file vừa chạy."""
    conn.execute(
        "CREATE TABLE IF NOT EXISTS schema_migrations ("
        " version text PRIMARY KEY, applied_at timestamptz NOT NULL DEFAULT now())"
    )
    done = {r["version"] for r in conn.execute("SELECT version FROM schema_migrations").fetchall()}
    applied = []
    for f in sorted(MIGRATIONS.glob("*.sql")):
        if f.name in done:
            continue
        with conn.transaction():
            conn.execute(f.read_text(encoding="utf-8"))
            conn.execute("INSERT INTO schema_migrations(version) VALUES (%s)", (f.name,))
        applied.append(f.name)
    return applied


def main() -> None:
    from trinhsat.db import connect

    load_dotenv()
    conn = connect(os.environ["SUPABASE_DB_URL"])
    conn.execute("SET search_path TO public, extensions")
    for name in apply_migrations(conn):
        print("applied", name)
    print("done")


if __name__ == "__main__":
    main()
```

`trinhsat/db.py`:
```python
from datetime import datetime

import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb


def connect(dsn: str) -> psycopg.Connection:
    # prepare_threshold=None: tương thích pooler của Supabase.
    return psycopg.connect(dsn, autocommit=True, row_factory=dict_row, prepare_threshold=None)


class Db:
    def __init__(self, conn: psycopg.Connection):
        self.conn = conn

    @classmethod
    def connect(cls, dsn: str) -> "Db":
        conn = connect(dsn)
        conn.execute("SET search_path TO public, extensions")
        return cls(conn)

    def _one(self, sql, params=()):
        return self.conn.execute(sql, params).fetchone()

    def _all(self, sql, params=()):
        return self.conn.execute(sql, params).fetchall()

    # --- runs ---
    def start_run(self, now: datetime) -> int:
        return self._one("INSERT INTO runs(started_at, status) VALUES (%s, 'running') RETURNING id", (now,))["id"]

    def finish_run(self, run_id, status, stats, warnings, db_size) -> None:
        self.conn.execute(
            "UPDATE runs SET finished_at = now(), status = %s, stats = %s, warnings = %s, db_size_bytes = %s"
            " WHERE id = %s",
            (status, Jsonb(dict(stats)), list(warnings), db_size, run_id),
        )

    def db_size_bytes(self) -> int:
        return self._one("SELECT pg_database_size(current_database()) AS n")["n"]

    # --- keywords ---
    def sync_manual(self, terms: list[str]) -> None:
        with self.conn.transaction():
            for term in terms:
                self.conn.execute(
                    "INSERT INTO keywords(term, depth, origin, active, pinned_manual)"
                    " VALUES (%s, 0, 'manual', true, true)"
                    " ON CONFLICT (term) DO UPDATE SET pinned_manual = true, active = true, depth = 0,"
                    " parent_id = NULL,"
                    " origin = CASE WHEN keywords.origin = 'trend' THEN 'trend' ELSE 'manual' END",
                    (term,),
                )
            self.conn.execute(
                "UPDATE keywords SET pinned_manual = false,"
                " active = CASE WHEN origin = 'manual' THEN false ELSE active END"
                " WHERE pinned_manual AND NOT (term = ANY(%s))",
                (list(terms),),
            )

    def upsert_trend(self, term, traffic, seen_at) -> int:
        with self.conn.transaction():
            kid = self._one(
                "INSERT INTO keywords(term, depth, origin, active, trend_first_seen_at, trend_last_seen_at)"
                " VALUES (%s, 0, 'trend', true, %s, %s)"
                " ON CONFLICT (term) DO UPDATE SET origin = 'trend', depth = 0, parent_id = NULL, active = true,"
                " trend_first_seen_at = COALESCE(keywords.trend_first_seen_at, EXCLUDED.trend_first_seen_at),"
                " trend_last_seen_at = EXCLUDED.trend_last_seen_at"
                " RETURNING id",
                (term, seen_at, seen_at),
            )["id"]
            if traffic is not None:
                self.conn.execute(
                    "INSERT INTO trend_snapshots(keyword_id, seen_at, approx_traffic) VALUES (%s, %s, %s)"
                    " ON CONFLICT DO NOTHING",
                    (kid, seen_at, traffic),
                )
        return kid

    def apply_trend_lifecycle(self, now, inactive_after_days) -> None:
        self.conn.execute(
            "UPDATE keywords SET active = false"
            " WHERE origin = 'trend' AND active AND NOT pinned_manual"
            " AND trend_last_seen_at < %s - make_interval(days => %s)",
            (now, inactive_after_days),
        )

    def active_keyword_rows(self) -> list[dict]:
        return self._all(
            """
            WITH RECURSIVE chain AS (
              SELECT id, id AS root_id, parent_id, 0 AS hops FROM keywords WHERE active
              UNION ALL
              SELECT c.id, p.id, p.parent_id, c.hops + 1
              FROM chain c JOIN keywords p ON p.id = c.parent_id
              WHERE c.hops < 5
            ),
            roots AS (SELECT DISTINCT ON (id) id, root_id FROM chain ORDER BY id, hops DESC),
            traffic AS (
              SELECT DISTINCT ON (keyword_id) keyword_id, approx_traffic
              FROM trend_snapshots ORDER BY keyword_id, seen_at DESC
            )
            SELECT k.id, k.term, k.depth, k.origin, k.pinned_manual,
                   t.approx_traffic AS root_traffic, k.last_called_at
            FROM keywords k
            JOIN roots r ON r.id = k.id
            LEFT JOIN traffic t ON t.keyword_id = r.root_id
            WHERE k.active
            """
        )

    def mark_called(self, keyword_id, now, got_new) -> None:
        self.conn.execute(
            "UPDATE keywords SET last_called_at = %s,"
            " last_new_article_at = CASE WHEN %s THEN %s ELSE last_new_article_at END WHERE id = %s",
            (now, got_new, now, keyword_id),
        )

    # --- raw_articles ---
    def insert_raw_news(self, keyword_id, item) -> bool:
        row = self._one(
            "INSERT INTO raw_articles(origin, google_guid, google_url, keyword_id, rss_title, rss_description,"
            " rss_published, rss_source_name, rss_source_url)"
            " VALUES ('news_rss', %s, %s, %s, %s, %s, %s, %s, %s)"
            " ON CONFLICT (google_guid) DO NOTHING RETURNING id",
            (item.guid, item.google_url, keyword_id, item.title, item.description, item.published_raw,
             item.source_name, item.source_url),
        )
        return row is not None

    def insert_raw_trend_news(self, keyword_id, news, published=None) -> bool:
        row = self._one(
            "INSERT INTO raw_articles(origin, google_guid, google_url, keyword_id, rss_title, rss_source_name,"
            " resolved_url, rss_published)"
            " VALUES ('trends', %s, NULL, %s, %s, %s, %s, %s)"
            " ON CONFLICT (google_guid) DO NOTHING RETURNING id",
            ("trend:" + news.url, keyword_id, news.title, news.source, news.url,
             published.isoformat() if published else None),
        )
        return row is not None

    def pending_raw(self, limit: int) -> list[dict]:
        return self._all(
            "SELECT id, google_url, resolved_url, attempts, fetch_status FROM raw_articles"
            " WHERE fetch_status IN ('pending', 'unresolved', 'no_fulltext', 'failed') AND attempts < 4"
            " ORDER BY created_at, id LIMIT %s",
            (limit,),
        )

    def save_fetch(self, raw_id, *, status, resolved_url=None, raw_text=None, meta=None) -> None:
        self.conn.execute(
            "UPDATE raw_articles SET fetch_status = %s, resolved_url = COALESCE(%s, resolved_url),"
            " raw_text = COALESCE(%s, raw_text), raw_meta = raw_meta || %s,"
            " attempts = attempts + 1, fetched_at = now() WHERE id = %s",
            (status, resolved_url, raw_text, Jsonb(meta or {}), raw_id),
        )
```

- [ ] **Step 6: Chạy test để thấy thành công**

Run: `.venv\Scripts\python -m pytest tests/test_db.py -v -m db`
Expected: 5 passed (không có test nào bị skip).

- [ ] **Step 7: Áp migration lên dự án chính**

Run: `.venv\Scripts\python -X utf8 -m trinhsat.migrate`
Expected: `applied 001_crawl.sql` rồi `done`.

- [ ] **Step 8: Commit**

```powershell
git add sql trinhsat/migrate.py trinhsat/db.py tests/conftest.py tests/test_db.py
git commit -m "feat: schema Supabase cho phần cào, migrate và lớp Db"
```

---

### Task 7: `Pipeline`, khóa chạy, logging và CLI

**Files:**
- Create: `trinhsat/run.py`
- Test: `tests/test_run.py`

**Interfaces:**
- Consumes: mọi thứ ở Task 1–6.
- Produces:
  - `class LockHeld(Exception)`; `run_lock(path: Path, stale_seconds=10800, now=time.time)` (context manager).
  - `class Pipeline(*, db, cfg, trends_fetch, news_fetch, resolver, fetcher, extractor, sleep=time.sleep, now=..., rand=random.uniform)` với `run(*, max_keywords=None, limit=None) -> str` (trả `'ok' | 'partial' | 'blocked' | 'failed'`), thuộc tính `stats: dict[str, int]`, `warnings: list[str]`, và các bước `step_keywords()`, `step_news(max_keywords, limit)`, `step_fetch()`.
  - `main(argv=None) -> int`.

- [ ] **Step 1: Viết test thất bại**

`tests/test_run.py`:
```python
from datetime import datetime, timezone

import pytest

from trinhsat.config import Config
from trinhsat.extractor import Extracted
from trinhsat.feeds import NewsItem
from trinhsat.fetcher import FetchResult
from trinhsat.google_http import GoogleBlocked
from trinhsat.memdb import MemoryDb
from trinhsat.run import LockHeld, Pipeline, run_lock
from trinhsat.trends import TrendItem, TrendNews

T0 = datetime(2026, 12, 2, tzinfo=timezone.utc)
LONG = "Nội dung bài báo rất dài. " * 30


def news(n, term):
    return [NewsItem(f"{term}-{i}", f"Tin {i}", f"https://news.google.com/rss/articles/{term}-{i}", None,
                     "VnExpress", "https://vnexpress.net", None) for i in range(n)]


class FakeFetcher:
    def __init__(self, by_url=None):
        self.by_url = by_url or {}
        self.calls = []

    def fetch(self, url):
        self.calls.append(url)
        r = self.by_url.get(url, "ok")
        if isinstance(r, Exception):
            raise r
        return FetchResult(r, url, "<html>x</html>" if r == "ok" else None, 200)


def extractor(html, url):
    return Extracted(LONG, "Tiêu đề", None, "2026-12-02", None, None, None, None)


def make(*, trends=None, news_fn=None, resolver=None, fetcher=None, cfg=None, extract=extractor):
    db = MemoryDb()
    slept = []
    p = Pipeline(
        db=db,
        cfg=cfg or Config(),
        trends_fetch=trends or (lambda: [TrendItem("uefa", 500, T0, (TrendNews("https://kenh14.vn/b.chn", "B", "Kenh14.vn"),))]),
        news_fetch=news_fn or (lambda term: news(2, term)),
        resolver=resolver or (lambda u: u.replace("news.google.com/rss/articles", "vnexpress.net")),
        fetcher=fetcher or FakeFetcher(),
        extractor=extract,
        sleep=slept.append,
        now=lambda: T0,
        rand=lambda a, b: a,
    )
    return p, db, slept


def test_happy_path():
    p, db, slept = make()
    assert p.run() == "ok"
    assert p.stats["trends"] == 1
    assert p.stats["trend_news_new"] == 1
    assert p.stats["keywords_called"] == 1
    assert p.stats["news_new"] == 2
    assert p.stats["fetched_ok"] == 3
    assert all(r["fetch_status"] == "ok" for r in db.raw.values())
    assert db.runs[1]["status"] == "ok"


def test_manual_called_first_and_delay_between_calls():
    calls = []
    cfg = Config(manual_keywords=["xe điện"])
    p, db, slept = make(cfg=cfg, news_fn=lambda term: calls.append(term) or [])
    p.run()
    assert calls == ["xe điện", "uefa"]
    assert slept.count(3.0) == 1


def test_limit_and_max_keywords():
    p, db, _ = make(news_fn=lambda term: news(10, term), cfg=Config(manual_keywords=["a", "b"]))
    p.run(max_keywords=2, limit=3)
    assert p.stats["keywords_called"] == 2
    assert p.stats["news_new"] == 6


def test_news_blocked_stops_and_marks_blocked():
    calls = []

    def blocked(term):
        calls.append(term)
        raise GoogleBlocked(term)

    p, db, _ = make(news_fn=blocked, cfg=Config(manual_keywords=["a", "b"]))
    assert p.run() == "blocked"
    assert calls == ["a"]
    assert "news_blocked" in p.warnings


def test_trends_error_is_warning_only():
    def boom():
        raise RuntimeError("x")

    p, db, _ = make(trends=boom, cfg=Config(manual_keywords=["xe điện"]))
    assert p.run() == "partial"
    assert p.warnings == ["trends_error:RuntimeError"]
    assert p.stats["keywords_called"] == 1


def test_unresolved_and_no_fulltext_reasons():
    fetcher = FakeFetcher({"https://vnexpress.net/uefa-1": "challenge", "https://kenh14.vn/b.chn": "robots"})
    p, db, _ = make(fetcher=fetcher, resolver=lambda u: None if u.endswith("-0") else u.replace("news.google.com/rss/articles", "vnexpress.net"))
    p.run()
    st = {r["google_guid"]: (r["fetch_status"], r["raw_meta"].get("reason")) for r in db.raw.values()}
    assert st["uefa-0"] == ("unresolved", None)
    assert st["uefa-1"] == ("no_fulltext", "challenge")
    assert st["trend:https://kenh14.vn/b.chn"] == ("no_fulltext", "robots")


def test_short_text_is_no_fulltext():
    short = lambda html, url: Extracted("ngắn", None, None, None, None, None, None, None)
    p, db, _ = make(extract=short)
    p.run()
    assert {(r["fetch_status"], r["raw_meta"]["reason"]) for r in db.raw.values()} == {("no_fulltext", "short")}


def test_per_article_exception_does_not_stop_run():
    fetcher = FakeFetcher({"https://vnexpress.net/uefa-0": ValueError("boom")})
    p, db, _ = make(fetcher=fetcher)
    assert p.run() == "ok"
    st = {r["google_guid"]: r for r in db.raw.values()}
    assert st["uefa-0"]["fetch_status"] == "failed"
    assert st["uefa-0"]["raw_meta"]["reason"] == "exception:ValueError"
    assert st["uefa-1"]["fetch_status"] == "ok"


def test_db_failure_marks_failed_and_reraises():
    p, db, _ = make()

    def broken(limit):
        raise ConnectionError("db down")

    db.pending_raw = broken
    with pytest.raises(ConnectionError):
        p.run()
    assert db.runs[1]["status"] == "failed"


def test_db_size_warning():
    p, db, _ = make()
    db.db_size_bytes = lambda: 450_000_000
    assert p.run() == "partial"
    assert "db_size_over_80pct" in p.warnings


def test_run_lock(tmp_path):
    lock = tmp_path / "run.lock"
    with run_lock(lock):
        assert lock.exists()
        with pytest.raises(LockHeld):
            with run_lock(lock):
                pass
    assert not lock.exists()


def test_run_lock_removes_stale(tmp_path):
    lock = tmp_path / "run.lock"
    lock.write_text("123")
    import os
    os.utime(lock, (0, 0))
    with run_lock(lock):
        pass
```

- [ ] **Step 2: Chạy test để thấy thất bại**

Run: `.venv\Scripts\python -m pytest tests/test_run.py -v`
Expected: FAIL với `ModuleNotFoundError: No module named 'trinhsat.run'`.

- [ ] **Step 3: Viết code**

`trinhsat/run.py`:
```python
import argparse
import json
import logging
import logging.handlers
import os
import random
import sys
import time
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

import httpx
from dotenv import load_dotenv

from trinhsat.config import Config, load_config
from trinhsat.google_http import GoogleBlocked
from trinhsat.keywords import order_keywords

log = logging.getLogger("trinhsat")

STAT_KEYS = ["trends", "trend_news_new", "keywords_called", "news_new", "fetched_ok", "no_fulltext",
             "unresolved", "failed"]


class LockHeld(Exception):
    pass


@contextmanager
def run_lock(path: Path, stale_seconds: int = 3 * 3600, now=time.time):
    path = Path(path)
    if path.exists():
        if now() - path.stat().st_mtime < stale_seconds:
            raise LockHeld(str(path))
        path.unlink()
    fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    os.write(fd, str(os.getpid()).encode())
    os.close(fd)
    try:
        yield
    finally:
        path.unlink(missing_ok=True)


class Pipeline:
    def __init__(self, *, db, cfg: Config, trends_fetch, news_fetch, resolver, fetcher, extractor,
                 sleep=time.sleep, now=lambda: datetime.now(timezone.utc), rand=random.uniform):
        self.db = db
        self.cfg = cfg
        self.trends_fetch = trends_fetch
        self.news_fetch = news_fetch
        self.resolver = resolver
        self.fetcher = fetcher
        self.extractor = extractor
        self.sleep = sleep
        self.now = now
        self.rand = rand
        self.stats: dict[str, int] = {}
        self.warnings: list[str] = []
        self.blocked = False

    def warn(self, code: str) -> None:
        log.warning("cảnh báo: %s", code)
        self.warnings.append(code)

    # --- các bước ---
    def step_keywords(self) -> None:
        now = self.now()
        self.db.sync_manual(self.cfg.manual_keywords)
        try:
            items = self.trends_fetch()
        except Exception as e:  # GoogleBlocked cũng chỉ là cảnh báo ở bước này
            log.exception("Không lấy được Google Trends")
            self.warn(f"trends_error:{type(e).__name__}")
            items = []
        for it in items:
            kid = self.db.upsert_trend(it.term, it.traffic, now)
            for n in it.news:
                if self.db.insert_raw_trend_news(kid, n, it.published):
                    self.stats["trend_news_new"] += 1
        self.stats["trends"] = len(items)
        self.db.apply_trend_lifecycle(now, self.cfg.trends.inactive_after_days)

    def step_news(self, max_keywords: int | None, limit: int | None) -> None:
        cap = self.cfg.crawl.max_news_calls_per_run
        if max_keywords is not None:
            cap = min(cap, max_keywords)
        for i, kw in enumerate(order_keywords(self.db.active_keyword_rows(), cap)):
            if i:
                self.sleep(self.rand(*self.cfg.rss.delay_seconds))
            try:
                items = self.news_fetch(kw["term"])
            except GoogleBlocked:
                self.blocked = True
                self.warn("news_blocked")
                break
            except Exception as e:
                log.exception("Lỗi RSS cho từ khóa %s", kw["term"])
                self.warn(f"news_error:{type(e).__name__}")
                continue
            if limit is not None:
                items = items[:limit]
            new = sum(1 for it in items if self.db.insert_raw_news(kw["id"], it))
            self.db.mark_called(kw["id"], self.now(), new > 0)
            self.stats["keywords_called"] += 1
            self.stats["news_new"] += new

    def _fetch_one(self, row: dict) -> None:
        url = row["resolved_url"] or (self.resolver(row["google_url"]) if row["google_url"] else None)
        if not url:
            self.db.save_fetch(row["id"], status="unresolved")
            self.stats["unresolved"] += 1
            return
        res = self.fetcher.fetch(url)
        if res.status == "ok":
            ex = self.extractor(res.html, res.url)
            if ex is not None and len(ex.text) >= self.cfg.fetch.min_fulltext_chars:
                meta = {"title": ex.title, "author": ex.author, "date_raw": ex.date_raw,
                        "published_meta": ex.published_meta, "image": ex.image, "canonical": ex.canonical,
                        "sitename": ex.sitename, "final_url": res.url}
                self.db.save_fetch(row["id"], status="ok", resolved_url=url, raw_text=ex.text, meta=meta)
                self.stats["fetched_ok"] += 1
                return
            reason = "short"
        elif res.status == "failed":
            self.db.save_fetch(row["id"], status="failed", resolved_url=url,
                               meta={"reason": f"http:{res.http_status}", "final_url": res.url})
            self.stats["failed"] += 1
            return
        else:
            reason = res.status
        self.db.save_fetch(row["id"], status="no_fulltext", resolved_url=url,
                           meta={"reason": reason, "final_url": res.url})
        self.stats["no_fulltext"] += 1

    def step_fetch(self) -> None:
        for row in self.db.pending_raw(self.cfg.crawl.max_fetch_per_run):
            try:
                self._fetch_one(row)
            except Exception as e:
                if type(e).__module__.startswith("psycopg"):
                    raise  # lỗi DB là lỗi hệ thống: dừng lượt
                self._fail_row(row, e)

    def _fail_row(self, row: dict, e: Exception) -> None:
        log.exception("Lỗi khi tải bài %s", row["id"])
        self.db.save_fetch(row["id"], status="failed", meta={"reason": f"exception:{type(e).__name__}"})
        self.stats["failed"] += 1

    def _check_size(self) -> int | None:
        size = self.db.db_size_bytes()
        st = self.cfg.storage
        if size is not None and size > st.db_warn_ratio * st.db_limit_bytes:
            self.warn("db_size_over_80pct")
        return size

    def run(self, *, max_keywords: int | None = None, limit: int | None = None) -> str:
        self.stats = {k: 0 for k in STAT_KEYS}
        self.warnings = []
        self.blocked = False
        run_id = self.db.start_run(self.now())
        status, size = "failed", None
        try:
            self.step_keywords()
            self.step_news(max_keywords, limit)
            self.step_fetch()
            size = self._check_size()
            status = "blocked" if self.blocked else ("partial" if self.warnings else "ok")
            return status
        finally:
            try:
                self.db.finish_run(run_id, status, self.stats, self.warnings, size)
            except Exception:
                log.exception("Không ghi được kết quả lượt chạy")


def setup_logging(log_dir: Path = Path("logs")) -> None:
    log_dir.mkdir(exist_ok=True)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    fmt = logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s")
    fh = logging.handlers.RotatingFileHandler(log_dir / "trinhsat.log", maxBytes=5 * 1024 * 1024,
                                              backupCount=5, encoding="utf-8")
    fh.setFormatter(fmt)
    sh = logging.StreamHandler()
    sh.setFormatter(fmt)
    root = logging.getLogger()
    root.setLevel(logging.INFO)
    root.handlers[:] = [fh, sh]


def parse_args(argv=None):
    ap = argparse.ArgumentParser(prog="python -m trinhsat.run")
    ap.add_argument("--config", default="config.yaml")
    ap.add_argument("--dry-run", action="store_true", help="chạy thật trên mạng nhưng không ghi DB")
    ap.add_argument("--max-keywords", type=int, default=None)
    ap.add_argument("--limit", type=int, default=None, help="số tin tối đa mỗi từ khóa")
    return ap.parse_args(argv)


def build_pipeline(cfg: Config, client: httpx.Client, db) -> Pipeline:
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
                    resolver=resolve, fetcher=fetcher, extractor=extract)


def main(argv=None) -> int:
    args = parse_args(argv)
    setup_logging()
    load_dotenv()
    cfg = load_config(args.config)
    try:
        with run_lock(Path("run.lock")):
            headers = {"User-Agent": cfg.fetch.user_agent, "Accept-Language": "vi,en;q=0.5"}
            with httpx.Client(headers=headers, timeout=cfg.fetch.timeout_seconds, follow_redirects=True) as client:
                if args.dry_run:
                    from trinhsat.memdb import MemoryDb
                    db = MemoryDb()
                else:
                    from trinhsat.db import Db
                    db = Db.connect(os.environ["SUPABASE_DB_URL"])
                p = build_pipeline(cfg, client, db)
                status = p.run(max_keywords=args.max_keywords, limit=args.limit)
                log.info("Kết thúc lượt chạy: %s %s", status, json.dumps(p.stats, ensure_ascii=False))
                if args.dry_run:
                    print(json.dumps({"status": status, "stats": p.stats, "warnings": p.warnings},
                                     ensure_ascii=False, indent=2))
                return 0
    except LockHeld:
        log.warning("Đang có lượt chạy khác, bỏ qua.")
        return 2
    except Exception:
        log.exception("Lượt chạy thất bại")
        return 1


if __name__ == "__main__":
    sys.exit(main())
```

- [ ] **Step 4: Chạy test để thấy thành công**

Run: `.venv\Scripts\python -m pytest tests/test_run.py -v`
Expected: 12 passed.

- [ ] **Step 5: Chạy thử thật, không ghi DB**

Run: `.venv\Scripts\python -X utf8 -m trinhsat.run --dry-run --max-keywords 2 --limit 3`
Expected: in JSON có `"status": "ok"` hoặc `"partial"`; `stats.trends` ≈ 10; `stats.keywords_called` = 2; `stats.fetched_ok` > 0. Nếu `status` là `blocked`, chờ 1 giờ rồi thử lại — **không** giảm thời gian nghỉ.

- [ ] **Step 6: Commit**

```powershell
git add trinhsat/run.py tests/test_run.py
git commit -m "feat: Pipeline cào một lượt, khóa chạy, logging và CLI"
```

---

### Task 8: Chạy thật vào Supabase + đăng ký Task Scheduler

**Files:**
- Create: `scripts/register_task.ps1`, `README.md`

**Interfaces:**
- Consumes: `python -m trinhsat.run` (Task 7), `.env` có `SUPABASE_DB_URL` (Task 6).

- [ ] **Step 1: Chạy một lượt thật, nhỏ**

Run: `.venv\Scripts\python -X utf8 -m trinhsat.run --max-keywords 2 --limit 3`
Expected: exit code 0. Kiểm tra trên Supabase (SQL Editor của dự án chính):
```sql
SELECT status, stats, warnings FROM runs ORDER BY id DESC LIMIT 1;
SELECT fetch_status, count(*) FROM raw_articles GROUP BY 1;
SELECT term, origin, depth FROM keywords ORDER BY id;
```
Expected: 1 dòng `runs` trạng thái `ok`/`partial`; `raw_articles` có dòng `ok`; `keywords` có ~10 từ khóa `trend`.

- [ ] **Step 2: Viết script đăng ký Task Scheduler**

`scripts/register_task.ps1`:
```powershell
# Đăng ký tác vụ "TrinhSat" chạy mỗi 2 giờ, không chạy chồng.
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$python = Join-Path $root ".venv\Scripts\python.exe"
if (-not (Test-Path $python)) { throw "Không thấy $python — hãy tạo .venv trước." }

$action = New-ScheduledTaskAction -Execute $python -Argument "-X utf8 -m trinhsat.run" -WorkingDirectory $root
$trigger = New-ScheduledTaskTrigger -Once -At (Get-Date).AddMinutes(5) -RepetitionInterval (New-TimeSpan -Hours 2)
$settings = New-ScheduledTaskSettingsSet -MultipleInstances IgnoreNew -StartWhenAvailable `
  -ExecutionTimeLimit (New-TimeSpan -Hours 2) -DontStopIfGoingOnBatteries -AllowStartIfOnBatteries

Register-ScheduledTask -TaskName "TrinhSat" -Action $action -Trigger $trigger -Settings $settings `
  -Description "Trinh Sát: cào Google Trends/News mỗi 2 giờ" -Force | Out-Null
Write-Output "Đã đăng ký tác vụ TrinhSat. Lượt đầu chạy sau 5 phút."
```

- [ ] **Step 3: ⛔ Hỏi người dùng trước khi đăng ký**

Đăng ký Task Scheduler là thay đổi cấu hình hệ thống lâu dài: hỏi người dùng đồng ý rồi mới chạy:
```powershell
powershell -ExecutionPolicy Bypass -File scripts\register_task.ps1
```
Expected: `Đã đăng ký tác vụ TrinhSat. Lượt đầu chạy sau 5 phút.` Kiểm tra: `Get-ScheduledTask -TaskName TrinhSat | Select-Object TaskName, State` → `Ready`.

- [ ] **Step 4: Viết `README.md`**

````markdown
# Trinh Sát

Cào từ khóa hot (Google Trends VN) → đào sâu qua Google News RSS → làm sạch → sơ đồ tri thức trên Supabase → bản đồ sigma.js + heatmap.

- Thiết kế: `docs/superpowers/specs/2026-12-02-trinh-sat-design.md`
- Kế hoạch: `docs/superpowers/plans/`

## Cài đặt

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install -e ".[dev]"
Copy-Item .env.example .env   # rồi điền các khóa
.venv\Scripts\python -X utf8 -m trinhsat.migrate
```

## Chạy

```powershell
.venv\Scripts\python -X utf8 -m trinhsat.run --dry-run --max-keywords 2 --limit 3   # thử, không ghi DB
.venv\Scripts\python -X utf8 -m trinhsat.run                                        # một lượt thật
powershell -ExecutionPolicy Bypass -File scripts\register_task.ps1                  # chạy mỗi 2 giờ
```

Muốn tìm thêm chủ đề: điền `manual_keywords` trong `config.yaml` (tối đa 10).

## Test

```powershell
.venv\Scripts\python -m pytest -m "not slow and not db"   # nhanh
.venv\Scripts\python -m pytest                            # đầy đủ (cần TEST_DATABASE_URL)
```
````

- [ ] **Step 5: Chạy toàn bộ test**

Run: `.venv\Scripts\python -m pytest -v`
Expected: tất cả passed (test `db` chạy vì đã có `TEST_DATABASE_URL`).

- [ ] **Step 6: Commit**

```powershell
git add scripts/register_task.ps1 README.md
git commit -m "feat: đăng ký Task Scheduler và README"
```

---

## Kết quả của Kế hoạch 1

- Mỗi 2 giờ: ~10 từ khóa hot + từ khóa tự nhập được gọi Google News RSS; bài từ cả Trends và News được giải mã link, tải lịch sự, bóc toàn văn, lưu `raw_articles`.
- Mỗi lượt có một dòng `runs` với số liệu và cảnh báo.
- Chưa có: làm sạch (`articles`) — Kế hoạch 2; thực thể, liên kết, độ nóng, tự mở rộng từ khóa — Kế hoạch 3; trang bản đồ — Kế hoạch 4.

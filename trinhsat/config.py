from __future__ import annotations

from pathlib import Path
from typing import Literal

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
    max_roots: int = 3  # bỏ qua thực thể xuất hiện cùng từ ngần này từ khóa gốc khác nhau trở lên


class AiCfg(BaseModel):
    provider: Literal["anthropic", "gemini"] = "anthropic"
    model: str = "claude-haiku-5-5"
    min_interval_seconds: float = 0.0  # khoảng nghỉ tối thiểu giữa hai lần gọi (gói miễn phí giới hạn số lần/phút)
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

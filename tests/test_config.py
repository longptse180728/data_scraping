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

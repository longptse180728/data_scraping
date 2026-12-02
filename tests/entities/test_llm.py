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


def test_anthropic_llm_sends_low_effort_and_reads_text(monkeypatch):
    from types import SimpleNamespace

    from trinhsat.entities.llm import AnthropicLlm

    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-test")
    llm = AnthropicLlm("claude-haiku-5-5")
    seen = {}

    def fake_create(**kw):
        seen.update(kw)
        return SimpleNamespace(content=[SimpleNamespace(type="thinking", thinking=""),
                                        SimpleNamespace(type="text", text='{"topics": []}')])

    monkeypatch.setattr(llm.client.messages, "create", fake_create)
    assert llm.complete("sys", "user") == '{"topics": []}'
    assert seen["model"] == "claude-haiku-5-5"
    assert seen["output_config"] == {"effort": "low"}
    assert seen["max_tokens"] == 4000


@pytest.mark.slow
def test_anthropic_real():
    if not os.environ.get("ANTHROPIC_API_KEY"):
        pytest.skip("ANTHROPIC_API_KEY chưa đặt")
    from pathlib import Path

    from trinhsat.config import load_config

    if load_config(Path(__file__).resolve().parents[2] / "config.yaml").ai.provider != "anthropic":
        pytest.skip("config.yaml đang dùng nhà cung cấp AI khác")
    from trinhsat.entities.llm import AnthropicLlm

    out = call_json(AnthropicLlm("claude-haiku-5-5"), TOPICS_SYSTEM,
                    topics_prompt("Giá vàng SJC tăng mạnh", "Giá vàng miếng SJC sáng nay tăng 500.000 đồng mỗi lượng tại TPHCM."),
                    TopicsOut)
    assert out is not None and out.topics


def test_prompts_state_type_rules():
    for p in (TOPICS_SYSTEM, CANON_SYSTEM):
        assert "quốc gia" in p and "LOC" in p
        assert "liên đoàn" in p and "ORG" in p

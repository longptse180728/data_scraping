from types import SimpleNamespace

from trinhsat.config import AiCfg
from trinhsat.entities.llm import AnthropicLlm, GeminiLlm, make_llm


def test_make_llm_none_without_key():
    assert make_llm(AiCfg(), env={}) is None
    assert make_llm(AiCfg(provider="gemini", model="gemini-x"), env={"ANTHROPIC_API_KEY": "sk-ant-x"}) is None


def test_make_llm_picks_provider():
    assert isinstance(make_llm(AiCfg(), env={"ANTHROPIC_API_KEY": "sk-ant-x"}), AnthropicLlm)
    g = make_llm(AiCfg(provider="gemini", model="gemini-x", min_interval_seconds=4), env={"GEMINI_API_KEY": "k"})
    assert isinstance(g, GeminiLlm) and g.model == "gemini-x" and g.min_interval == 4


def test_gemini_complete_sends_system_and_json_and_spaces_calls(monkeypatch):
    slept, clock = [], iter([0.0, 1.0, 10.0])
    g = GeminiLlm("gemini-x", api_key="k", min_interval=4, sleep=slept.append, clock=lambda: next(clock))
    seen = []

    def fake_generate(**kw):
        seen.append(kw)
        return SimpleNamespace(text='{"topics": ["Y tế"]}')

    monkeypatch.setattr(g.client.models, "generate_content", fake_generate)
    assert g.complete("hệ thống", "bài báo") == '{"topics": ["Y tế"]}'
    assert g.complete("hệ thống", "bài 2") == '{"topics": ["Y tế"]}'
    cfg = seen[0]["config"]
    assert seen[0]["model"] == "gemini-x" and seen[0]["contents"] == "bài báo"
    assert cfg.system_instruction == "hệ thống"
    assert cfg.response_mime_type == "application/json"
    assert slept == [3.0]  # lần 2 gọi sau 1 giây → chờ thêm 3 giây cho đủ 4 giây


def test_gemini_empty_text_returns_empty_string(monkeypatch):
    g = GeminiLlm("gemini-x", api_key="k")
    monkeypatch.setattr(g.client.models, "generate_content", lambda **kw: SimpleNamespace(text=None))
    assert g.complete("s", "u") == ""

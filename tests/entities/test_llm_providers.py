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


def test_gemini_retries_transient_errors(monkeypatch):
    from google.genai import errors

    slept = []
    g = GeminiLlm("gemini-x", api_key="k", sleep=slept.append)
    calls = iter([errors.ServerError(503, {"error": {"message": "high demand"}}),
                  errors.ClientError(429, {"error": {"message": "rate"}}),
                  SimpleNamespace(text='{"ok": 1}')])

    def fake_generate(**kw):
        r = next(calls)
        if isinstance(r, Exception):
            raise r
        return r

    monkeypatch.setattr(g.client.models, "generate_content", fake_generate)
    assert g.complete("s", "u") == '{"ok": 1}'
    assert slept == [5, 20]


def test_gemini_gives_up_after_retries_and_not_on_bad_request(monkeypatch):
    import pytest
    from google.genai import errors

    g = GeminiLlm("gemini-x", api_key="k", sleep=lambda s: None)

    def always_503(**kw):
        raise errors.ServerError(503, {"error": {"message": "high demand"}})

    monkeypatch.setattr(g.client.models, "generate_content", always_503)
    with pytest.raises(errors.ServerError):
        g.complete("s", "u")

    n = {"calls": 0}

    def bad_request(**kw):
        n["calls"] += 1
        raise errors.ClientError(400, {"error": {"message": "bad"}})

    monkeypatch.setattr(g.client.models, "generate_content", bad_request)
    with pytest.raises(errors.ClientError):
        g.complete("s", "u")
    assert n["calls"] == 1


def test_gemini_empty_text_returns_empty_string(monkeypatch):
    g = GeminiLlm("gemini-x", api_key="k")
    monkeypatch.setattr(g.client.models, "generate_content", lambda **kw: SimpleNamespace(text=None))
    assert g.complete("s", "u") == ""

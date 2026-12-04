import pytest

from pipeline import llm


def test_extract_json_handles_think_and_fences():
    assert llm.extract_json('<think>{"no": 1}</think>```json\n{"ok": true, "s": "a}b"}\n```') == {"ok": True, "s": "a}b"}
    with pytest.raises(ValueError):
        llm.extract_json('{"cut": ')


def test_rank_prefers_and_rotates():
    ready = ["llama-3.3-70b", "gemini-2.5-pro", "deepseek-v3", "text-embed-1", "qwen3-235b", "other-1"]
    a = llm.rank(ready, ["gemini-2.5-pro", "deepseek", "qwen3", "llama"], seed=0, top=3)
    b = llm.rank(ready, ["gemini-2.5-pro", "deepseek", "qwen3", "llama"], seed=1, top=3)
    assert set(a[:3]) == set(b[:3]) == {"gemini-2.5-pro", "deepseek-v3", "qwen3-235b"}
    assert a[0] != b[0], "different videos must lead with different models"
    assert "text-embed-1" not in a


def test_session_critic_differs_from_writer(cfg, monkeypatch):
    monkeypatch.setenv("FREELLM_BASE_URL", "http://x/v1")
    monkeypatch.setenv("FREELLM_API_KEY", "k" * 10)
    monkeypatch.setattr(llm, "ready_models", lambda c: ["gemini-2.5-pro", "deepseek-v3", "qwen3-235b", "gemini-2.5-flash"])
    monkeypatch.setattr(llm, "month_usage", lambda: {})
    for seed in range(12):
        s = llm.Session(cfg, seed)
        assert s.candidates["writer"][0] != s.candidates["critic"][0]
        assert all("gemini" in m or "vl" in m for m in s.candidates["judge"])


# ready ids FreeLLMAPI listed in the 12-04 Make runs (47253294304, 47273986445) + ids of the pinned catalog that routed OK
DEAD = ["gemini-2.5-flash", "kimi-k2.6", "llama-4-maverick", "llama-4-scout"]  # HTTP 404 / "not in the catalog" / 503 there
LIVE = ["gemini-2.5-flash-lite", "gpt-oss-120b", "llama-3.3-70b", "gemini-3.5-flash", "gemini-3-flash-preview", "gemini-3.1-flash-lite-preview"]


@pytest.mark.parametrize("ready", [DEAD[:1] + LIVE[:3] + DEAD[1:], DEAD + LIVE])
def test_models_that_404_never_lead_a_role(cfg, monkeypatch, ready):
    """12-04: writer=['llama-3.3-70b', 'gemini-2.5-flash', 'kimi-k2.6'], judge=['gemini-2.5-flash-lite', 'gemini-2.5-flash',
    'llama-4-maverick']: dead ids led the lists and the judge ran out of the per-video request budget."""
    monkeypatch.setenv("FREELLM_BASE_URL", "http://x/v1")
    monkeypatch.setenv("FREELLM_API_KEY", "k" * 10)
    monkeypatch.setattr(llm, "ready_models", lambda c: list(ready))
    monkeypatch.setattr(llm, "month_usage", lambda: {})
    for seed in range(12):
        s = llm.Session(cfg, seed)
        for role in ("writer", "critic", "director"):
            order = s.candidates[role]
            preferred = [m for m in order if any(p in m for p in cfg["freellm"]["roles"][role]["prefer"])]
            assert preferred and not set(preferred) & set(DEAD), (role, order)
            assert max(order.index(m) for m in preferred) < min(order.index(m) for m in DEAD), (role, order)  # dead = last resort
        assert s.candidates["judge"] and not set(s.candidates["judge"]) & set(DEAD)


def test_a_404_model_is_not_asked_again(cfg, monkeypatch):
    """kimi-k2.6 answered 404 on every call of a video and used up max_calls_per_video (run 46678565698)."""
    import io
    import urllib.error

    monkeypatch.setenv("FREELLM_BASE_URL", "http://x/v1")
    monkeypatch.setenv("FREELLM_API_KEY", "k" * 10)
    monkeypatch.setattr(llm, "ready_models", lambda c: ["kimi-k2.6", "deepseek-v3"])
    monkeypatch.setattr(llm, "month_usage", dict)
    monkeypatch.setattr(llm, "_record", lambda routed, usage: None)
    asked = []

    def fake_http(f, path, body=None, timeout=60):
        asked.append(body["model"])
        if body["model"] == "kimi-k2.6":
            raise urllib.error.HTTPError(path, 404, "nf", {}, io.BytesIO(b'{"error":"not in the catalog"}'))
        return {"choices": [{"message": {"content": "{}"}}]}, body["model"]

    monkeypatch.setattr(llm, "_http", fake_http)
    s = llm.Session(cfg, 0)
    s.candidates["writer"] = ["kimi-k2.6", "deepseek-v3"]
    s.candidates["critic"] = ["kimi-k2.6", "deepseek-v3"]
    left = s.budget.left
    s.chat("writer", [])
    s.chat("critic", [])
    assert asked == ["kimi-k2.6", "deepseek-v3", "deepseek-v3"]
    assert s.budget.left == left - 3

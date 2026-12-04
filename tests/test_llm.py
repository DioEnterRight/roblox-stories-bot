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


# FreeLLMAPI 429 texts from roblox Make 47415328482 (12-04 20:07 UTC); its revision ran out of max_calls_per_video
COOL = b'{"error":{"message":"All models exhausted: 1 route checked (1 rate-limited or on cooldown). Add more API keys or wait for cooldown"}}'
COOL2 = b'{"error":{"message":"All models exhausted: 2 routes checked (2 rate-limited or on cooldown). Add more API keys or wait for cooldown"}}'
VISION = b'{"error":{"message":"All vision-capable models are rate-limited or unavailable for this image request: 1 route checked ()"}}'
TRIED = b'{"error":{"message":"All models rate-limited after 1 attempt. Soonest cooldown reset ~63s. Attempt trail: google/gemini-3.5-flash"}}'
GONE = b'{"error":{"message":"Every routed provider reports the model as not found or removed upstream (3 attempt(s))."}}'


def test_cooldown_refusals_are_local():
    assert llm.cooling_refusal(429, COOL.decode()) and llm.cooling_refusal(429, COOL2.decode()) and llm.cooling_refusal(429, VISION.decode())
    assert not llm.cooling_refusal(429, TRIED.decode())  # that one did ask a provider
    assert not llm.cooling_refusal(404, GONE.decode()) and not llm.cooling_refusal(429, "rate limit from provider")


def scripted(cfg, monkeypatch, script):
    """a Session whose FreeLLMAPI answers model by model from script ({model: [HTTP code or "ok", ...]}, then "ok")"""
    import io
    import urllib.error

    monkeypatch.setenv("FREELLM_BASE_URL", "http://x/v1")
    monkeypatch.setenv("FREELLM_API_KEY", "k" * 10)
    monkeypatch.setattr(llm, "ready_models", lambda c: sorted(script))
    monkeypatch.setattr(llm, "month_usage", dict)
    monkeypatch.setattr(llm, "_record", lambda routed, usage: None)
    monkeypatch.setattr(llm.time, "sleep", lambda s: None)
    asked = []
    texts = {404: GONE, 429: COOL, 4290: COOL2, 4291: VISION, 4292: TRIED, 502: b'{"error":{"message":"upstream error"}}'}

    def fake_http(f, path, body=None, timeout=60):
        m = body["model"]
        asked.append(m)
        out = script[m].pop(0) if script[m] else "ok"
        if out == "ok":
            return {"choices": [{"message": {"content": "{}"}}]}, m
        raise urllib.error.HTTPError(path, int(str(out)[:3]), "x", {}, io.BytesIO(texts[out]))

    monkeypatch.setattr(llm, "_http", fake_http)
    return llm.Session(cfg, 0), asked


def test_a_cooldown_429_costs_no_request_and_is_not_retried(cfg, monkeypatch):
    s, asked = scripted(cfg, monkeypatch, {"gemini-3-flash-preview": [429], "gpt-oss-120b": []})
    s.candidates["writer"] = ["gemini-3-flash-preview", "gpt-oss-120b"]
    s.candidates["critic"] = ["gemini-3-flash-preview", "gpt-oss-120b"]
    left = s.budget.left
    s.chat("writer", [])
    s.chat("critic", [])  # still cooling: skipped
    assert asked == ["gemini-3-flash-preview", "gpt-oss-120b", "gpt-oss-120b"]
    assert s.budget.left == left - 2


def test_every_model_cooling_still_asks(cfg, monkeypatch):
    """the cooldown skip must never leave a role with no model: that would send the writer to the offline bank"""
    s, asked = scripted(cfg, monkeypatch, {"gemini-3-flash-preview": [429], "gpt-oss-120b": [429]})
    s.candidates["writer"] = ["gemini-3-flash-preview", "gpt-oss-120b"]
    with pytest.raises(llm.LLMUnavailable):
        s.chat("writer", [])
    s.chat("writer", [])
    assert asked == ["gemini-3-flash-preview", "gpt-oss-120b", "gemini-3-flash-preview"]


def test_run_47415328482_keeps_budget_for_the_revision(cfg, monkeypatch):
    """that Make's calls, answer by answer (a model on cooldown answers the same to the 4 s retry). Before: the 429 retries
    used 25 of the 26 requests and the revision's director hit the cap. Now the local refusals cost nothing."""
    import io
    import urllib.error

    phases = [  # (role, {model: answer}); a model not named answers OK
        ("writer", {"llama-3.3-70b": GONE}),
        ("critic", {}),
        ("writer", {"gemini-3-flash-preview": COOL, "gemini-3.5-flash": TRIED}),
        ("critic", {"gemini-3.5-flash": COOL}),
        ("director", {"gemini-3-flash-preview": COOL, "gpt-oss-120b": COOL2, "gemini-3.5-flash": COOL, "gemini-2.5-flash-lite": b"upstream error"}),
        ("judge", {"gemini-3-flash-preview": VISION, "gemini-3.5-flash": VISION}),
        ("director", {"gemini-3-flash-preview": COOL}),  # the revision
    ]
    codes = {GONE: 404, b"upstream error": 502}
    now = {"phase": 0}

    def fake_http(f, path, body=None, timeout=60):
        ans = phases[now["phase"]][1].get(body["model"])
        if ans is None:
            return {"choices": [{"message": {"content": "{}"}}]}, body["model"]
        raise urllib.error.HTTPError(path, codes.get(ans, 429), "x", {}, io.BytesIO(ans))

    monkeypatch.setenv("FREELLM_BASE_URL", "http://x/v1")
    monkeypatch.setenv("FREELLM_API_KEY", "k" * 10)
    monkeypatch.setattr(llm, "ready_models", lambda c: ["gpt-oss-120b"])
    monkeypatch.setattr(llm, "month_usage", dict)
    monkeypatch.setattr(llm, "_record", lambda routed, usage: None)
    monkeypatch.setattr(llm.time, "sleep", lambda s: None)
    monkeypatch.setattr(llm, "_http", fake_http)
    s = llm.Session(cfg, 0)
    s.candidates.update(
        writer=["llama-3.3-70b", "gemini-3-flash-preview", "gemini-3.5-flash", "gpt-oss-120b"],
        critic=["gemini-3.5-flash", "gpt-oss-120b", "llama-3.3-70b"],
        director=["gemini-3-flash-preview", "gpt-oss-120b", "gemini-3.5-flash", "gemini-2.5-flash-lite", "auto"],
        judge=["gemini-3-flash-preview", "gemini-3.5-flash", "gemini-3.1-flash-lite-preview"],
    )
    s.budget.left = 26
    for k, (role, _) in enumerate(phases):
        now["phase"] = k
        if k == len(phases) - 1:
            assert s.budget.left >= 6, s.budget.left  # room for the revision's director + judge
        s.chat(role, [])

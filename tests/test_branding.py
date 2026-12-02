"""Dio's Stories outro: the CEO says "Follow @outrichguy", the FOLLOW card (handle big, channel small) gets >= 3 s,
captions hide under it, and @outrichguy sits in the corner of every frame."""
from pipeline import branding, compiler, languages, variety, writer
from tests.conftest import fake_words


def _made(cfg, code="en"):
    lp = languages.profile(cfg, code)
    s = writer.bank(lp)[0]
    writer.validate(s, lp, cfg["writing"])
    s = branding.add_outro(cfg, s, code)
    w = fake_words(s)
    look = variety.pick(3, {"videos": []})
    shots, _ = compiler.check_shots(branding.force_outro_shot(compiler.auto_director(s, w, look), s), w, look)
    return s, w, compiler.compile_plan(shots, w, s, look, compiler.punchline_ref(s, w), cfg)


def test_outro_line_spoken_and_shown(cfg):
    for code in ("en", "hi"):
        s, w, plan = _made(cfg, code)
        last = s["lines"][-1]
        assert last["outro"] and "@outrichguy" in last["caption"] and "out rich guy" in last["text"]
        assert last["caption"].startswith(s["comment_hook"]["caption"]) and s["comment_hook"]["caption"].endswith("?")
        brand = plan["meta"]["brand"]
        assert brand["corner"] == "@outrichguy"
        assert brand["outro"]["headline"] == "@outrichguy" and brand["outro"]["sub"] == "Dio's Stories"
        assert brand["outro"]["question"] == s["comment_hook"]["caption"]
        ws = w["lines"][-1]["words"]
        assert ws[-1]["e"] - ws[0]["s"] + plan["tailSec"] >= cfg["brand"]["outro_seconds"] - 1e-6
        outro_scenes = [sc for sc in plan["scenes"] if sc.get("captions", {}).get("hidden")]
        assert len(outro_scenes) == 1 and outro_scenes[0]["cast"][0]["action"] == "point"


def test_add_outro_is_idempotent(cfg):
    lp = languages.profile(cfg, "en")
    s = branding.add_outro(cfg, branding.add_outro(cfg, writer.bank(lp)[0], "en"), "en")
    assert sum(1 for l in s["lines"] if l.get("outro")) == 1


def test_comment_hook_kept_or_replaced():
    good = {"comment_hook": {"text": "Would you hire this CEO?", "caption": "Would you hire this CEO?"}}
    assert branding.comment_hook(good, "en")["caption"] == "Would you hire this CEO?"
    assert branding.comment_hook({"comment_hook": "Comment below your answer?"}, "en") == branding.FALLBACK_HOOK["en"]
    assert branding.comment_hook({"comment_hook": {"text": "Would you hire him?", "caption": "Would you hire him?"}}, "hi") == branding.FALLBACK_HOOK["hi"]


def _refs(node):
    """every time reference in a plan: dicts with "line" or "sec" (sfx at, anchors, scene starts, music mutes)"""
    if isinstance(node, dict):
        if "line" in node or "sec" in node:
            yield node
        for v in node.values():
            yield from _refs(v)
    elif isinstance(node, list):
        for v in node:
            yield from _refs(v)


def test_every_plan_ref_is_one_the_engine_can_resolve(cfg):
    """plan.mjs only knows line ids "l1".."lN"; a raw shot ref ({"line": 7}) makes it refuse the plan (Dec 1 Hindi fails)."""
    from pipeline.common import locations
    split = 0
    for wps, loc in [(2.6, None), *((wps, l) for wps in (2.6, 1.5) for l in locations())]:
        for code in ("en", "hi"):
            lp = languages.profile(cfg, code)
            for k in range(len(writer.bank(lp))):
                s = writer.bank(lp)[k]
                writer.validate(s, lp, cfg["writing"])
                s = branding.add_outro(cfg, s, code)
                w = fake_words(s, wps=wps)   # slow speech: the long outro line is split into two shots
                look = variety.pick(k, {"videos": []}, [loc] if loc else None)
                if loc:   # one place only: no location change (whoosh) right before the outro shot
                    look["locations"], look["moods"] = [loc], {loc: locations()[loc]["moods"][0]}
                shots, _ = compiler.check_shots(branding.force_outro_shot(compiler.auto_director(s, w, look), s), w, look)
                plan = compiler.compile_plan(shots, w, s, look, compiler.punchline_ref(s, w), cfg)
                ids = {l["id"] for l in w["lines"]}
                for r in _refs(plan):
                    assert "sec" in r or r["line"] in ids, f"{code} bank {k} at {loc}: unresolvable ref {r}"
                outro_dings = [x for x in plan["audio"]["sfx"] if x["file"] == "sfx/ding.wav"
                               and x["at"].get("line") == f"l{len(s['lines'])}"]
                assert len(outro_dings) <= 1, "one ding when the FOLLOW card comes in, not one per outro shot"
                split += len([sc for sc in plan["scenes"] if sc.get("captions", {}).get("hidden")]) > 1
    assert split, "no case split the outro shot: the one-ding check above tested nothing"

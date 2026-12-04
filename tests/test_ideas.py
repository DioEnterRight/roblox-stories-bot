from pipeline import ideas


def test_reworded_idea_is_a_duplicate():
    a = "A CEO's calendar is full of meetings with himself that he cancels himself"
    b = "The founder cancels every meeting in his calendar because they are all with himself"
    assert ideas.similarity(a, b) >= 0.5


def test_different_jokes_are_not():
    a = "A CEO's calendar is full of meetings with himself that he cancels himself"
    b = "A founder's premium office is actually a cafe"
    assert ideas.similarity(a, b) < 0.5


def test_niche_lives_in_the_channel_skill_per_language(cfg):
    """the repo config has no niche: each language reads its channel skill's NICHE.md; Hindi = Indian-life theme"""
    from pipeline import languages

    assert "categories" not in cfg["ideas"]
    en, hi = languages.categories(cfg, "en"), languages.categories(cfg, "hi")
    assert en[:3] == ["morning routine", "meetings", "team and hiring"] and len(en) == 16
    assert len(hi) >= 10 and not set(en) & set(hi)
    assert any("chai" in c for c in hi) and any("Sharma" in c for c in hi)
    import re

    assert not any(re.search(r"\b[A-Z]{2,}\b", c) for c in hi), "capital acronyms make the Hindi voice redraft"


def test_spare_ideas_stay_in_their_language(cfg, monkeypatch):
    """English and Hindi pitch from different niches: a spare idea is kept for its own language only"""
    from pipeline import languages

    seen = {}

    class S:
        def json(self, role, system, user):
            seen["user"] = user
            return {"ideas": [{"canonical_en": f"idea {k}", "category": "x", "hook": "h", "twist": "t", "scores": {"funny": 9 - k}} for k in range(3)]}

    monkeypatch.setattr(ideas, "load", lambda: {"ideas": [], "backlog": []})
    best = ideas.generate(cfg, S(), {"videos": []}, languages.profile(cfg, "hi"), "")
    assert best["canonical_en"] == "idea 0" and all(s["language"] == "hi" for s in best["_spare"])
    assert "Sharma" in seen["user"] and "morning routine" not in seen["user"]


def test_old_spares_without_a_language_are_english(monkeypatch):
    """spares saved before 12-03 have language None and came from the English situations: only English takes them"""
    led = {
        "backlog": [
            {
                "canonical_en": "a cafe he calls his office",
                "hook": "h",
                "twist": "t",
                "scores": {"funny": 8},
                "language": None,
                "added": "2099-01-01T00:00+05:30",
            }
        ]
    }
    assert ideas.from_backlog(led, "hi", [], 0.5) is None
    assert ideas.from_backlog(led, "en", [], 0.5)["canonical_en"] == "a cafe he calls his office"


def test_choose_ranks_and_rejects():
    cands = [
        {"canonical_en": "office is a cafe", "hook": "h", "twist": "t", "scores": {"funny": 9}},
        {"canonical_en": "office is a cafe again", "hook": "h", "twist": "t", "scores": {"funny": 5}},
        {"canonical_en": "incomplete"},
    ]
    best, rejected = ideas.choose(cands, [], 0.5)
    assert best["scores"]["funny"] == 9
    assert len(rejected) == 2

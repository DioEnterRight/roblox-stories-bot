import datetime as dt

import pytest

from pipeline import publish


def _now(cfg):
    from pipeline import schedule

    # a moment just after the 04:30 IST slot (Hindi when languages = [en, hi] and 01:30 is English)
    day = dt.datetime(2026, 12, 2, 4, 40, tzinfo=dt.timezone(dt.timedelta(hours=5, minutes=30)))
    hit = schedule.due(cfg, set(), day)
    assert hit, "fixture slot must be due"
    return day, hit[1]


def test_strict_languages_never_posts_the_other_language(cfg, monkeypatch):
    monkeypatch.setattr(publish, "save_history", lambda h: None)
    issues = []
    monkeypatch.setattr(publish, "open_issue_once", lambda t, b: issues.append(t))
    now, lang = _now(cfg)
    other = "en" if lang == "hi" else "hi"
    history = {"videos": [{"id": "a", "status": "queued", "language": other, "created": "2026-12-02T01:00"}]}
    cfg["schedule"]["strict_languages"] = True
    with pytest.raises(SystemExit):
        publish.pick(cfg, history, now)
    assert history["missed_slots"] and issues
    cfg["schedule"]["strict_languages"] = False
    history = {"videos": [{"id": "a", "status": "queued", "language": other, "created": "2026-12-02T01:00"}]}
    assert publish.pick(cfg, history, now)["id"] == "a"  # the old behaviour stays available


def test_missed_slot_issue_is_named_after_the_slot_day_not_the_run_day(cfg, monkeypatch):
    """Issue #24: the 2026-12-01 22:30 slot, checked at 00:07 the next day, was reported as 'No video ready on 02 Dec'."""
    monkeypatch.setattr(publish, "save_history", lambda h: None)
    issues = []
    monkeypatch.setattr(publish, "open_issue_once", lambda t, b: issues.append(t))
    now = dt.datetime(2026, 12, 2, 0, 7, tzinfo=dt.timezone(dt.timedelta(hours=5, minutes=30)))
    with pytest.raises(SystemExit, match="2026-12-01 22:30"):
        publish.pick(cfg, {"videos": []}, now)
    assert issues == ["⚠️ No video ready on 01 Dec"]

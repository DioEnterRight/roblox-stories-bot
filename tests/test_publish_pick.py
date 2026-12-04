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
    assert publish.pick(cfg, history, now) is None  # the slot just started: the running Make may bring its language
    assert "missed_slots" not in history and not issues
    monkeypatch.setattr(publish.schedule, "WAIT_FOR_MAKE", dt.timedelta(0))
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


def _post(cfg, monkeypatch, tmp_path, ig_ok=True, issues=None, list_fails=False):
    """publish.main() for one queued video with every outside call faked. -> (video, gh commands run, exit code)"""
    import json
    from types import SimpleNamespace

    cfg["publish"].update(instagram=True, youtube_mode="off")
    v = {"id": "x", "tag": "vid-x", "status": "queued", "language": "hi", "slot": "2026-12-04 16:30", "created": "2026-12-04T09:58+05:30"}
    history = {"videos": [v]}
    monkeypatch.setattr(publish, "load_config", lambda: cfg)
    monkeypatch.setattr(publish, "load_history", lambda: history)
    monkeypatch.setattr(publish, "save_history", lambda h: None)
    monkeypatch.setattr(publish, "OUT", tmp_path)
    monkeypatch.setattr(publish, "pick", lambda c, h, now, force=False: v)

    def post_instagram(v, meta, video, cfg, history):
        if ig_ok:
            v["ig_state"] = "posted"
            return None
        return "Instagram failed (attempt 1/2, will retry next run)"

    monkeypatch.setattr(publish, "post_instagram", post_instagram)
    ran = []

    def fake_run(cmd, check=True, capture=False, **kw):
        cmd = [str(c) for c in cmd]
        ran.append(cmd)
        if cmd[:3] == ["gh", "release", "download"]:
            (tmp_path / "x" / "meta.json").write_text("{}", encoding="utf-8")
        if cmd[:3] == ["gh", "issue", "list"]:
            if list_fails:
                raise OSError("gh: not found")
            return SimpleNamespace(returncode=0, stdout=json.dumps(issues or []))
        return SimpleNamespace(returncode=0, stdout="")

    monkeypatch.setattr(publish, "run", fake_run)
    try:
        publish.main()
    except SystemExit as e:
        return v, ran, e.code
    return v, ran, None


def test_a_posted_video_closes_the_no_video_ready_issue(cfg, monkeypatch, tmp_path):
    """Issue #25 ('No video ready on 03 Dec') stayed open after the next six slots were posted: nothing ever closed it."""
    open_issues = [{"number": 25, "title": "⚠️ No video ready on 03 Dec"}, {"number": 4, "title": "📱 Post to YouTube: Heavy Backpacks 🎒"}]
    v, ran, _ = _post(cfg, monkeypatch, tmp_path, issues=open_issues)
    closed = [c for c in ran if c[:3] == ["gh", "issue", "close"]]
    assert v["status"] == "published"
    assert [c[3] for c in closed] == ["25"] and "x" in closed[0][-1]  # the YouTube by-hand notice is another cause


def test_no_issue_is_closed_while_the_video_is_not_posted(cfg, monkeypatch, tmp_path):
    v, ran, _ = _post(cfg, monkeypatch, tmp_path, ig_ok=False, issues=[{"number": 25, "title": "⚠️ No video ready on 03 Dec"}])
    assert v["status"] == "queued" and not [c for c in ran if c[:2] == ["gh", "issue"]]


def test_closing_issues_never_fails_a_post(cfg, monkeypatch, tmp_path):
    v, _, code = _post(cfg, monkeypatch, tmp_path, list_fails=True)
    assert v["status"] == "published" and code is None

import datetime as dt
import itertools

from pipeline import schedule
from pipeline.common import IST


def test_slots_every_3h(cfg):
    assert schedule.times(cfg) == ["01:30", "04:30", "07:30", "10:30", "13:30", "16:30", "19:30", "22:30"]


def test_each_slot_gets_the_language_whose_audience_is_awake(cfg):
    """language_at: English slots while the US/UK audience is up (01:30-10:30 IST), Hindi slots in India's day and
    7-11 PM prime time (13:30-22:30 IST); still 4 + 4 a day, the same every day"""
    by_time = {t: schedule.language_of(cfg, dt.date(2026, 12, 3), t) for t in schedule.times(cfg)}
    assert by_time == {"01:30": "en", "04:30": "en", "07:30": "en", "10:30": "en", "13:30": "hi", "16:30": "hi", "19:30": "hi", "22:30": "hi"}
    assert by_time == {t: schedule.language_of(cfg, dt.date(2026, 12, 4), t) for t in schedule.times(cfg)}


def test_languages_alternate_without_a_time_map(cfg):
    import copy

    c = copy.deepcopy(cfg)
    c["schedule"].pop("language_at")
    c["schedule"]["languages"] = ["en", "hi"]
    now = dt.datetime(2026, 11, 26, 0, 0, tzinfo=IST)
    langs = [l for _, l in schedule.upcoming(c, now, 20)]
    assert all(a != b for a, b in itertools.pairwise(langs)), "two slots in a row share a language"


def test_language_at_must_name_real_slots(cfg):
    import copy

    import pytest

    c = copy.deepcopy(cfg)
    c["schedule"]["language_at"] = {"12:00": "hi"}
    with pytest.raises(ValueError):
        schedule.times(c)


def test_to_make_counts_ready_videos(cfg):
    now = dt.datetime(2026, 11, 26, 2, 0, tzinfo=IST)
    ahead = int(cfg["schedule"]["make_ahead"])
    nxt = [l for _, l in schedule.upcoming(cfg, now, ahead)]
    assert schedule.to_make(cfg, [], now) == nxt[:1]
    assert schedule.to_make(cfg, [{"language": nxt[0]}], now) == nxt[1:2]
    assert schedule.to_make(cfg, [{"language": l} for l in nxt], now) == []  # all make_ahead slots covered


def test_a_due_slot_takes_its_ready_video_before_it_covers_a_later_one(cfg):
    """shorts-bot 12-04: a ready video waiting for its due slot's Post was also counted for a later slot -> no Make"""
    now = dt.datetime(2026, 11, 26, 4, 35, tzinfo=IST)
    sid, lang = schedule.due(cfg, set(), now)
    done = {"2026-11-26 " + t for t in schedule.times(cfg) if t < sid[-5:]} | {"2026-11-25 " + t for t in schedule.times(cfg)}
    past = [{"status": "published", "slot": s} for s in sorted(done)]
    ready = [{"status": "queued", "language": l} for _, l in schedule.upcoming(cfg, now, int(cfg["schedule"]["make_ahead"]))]
    assert schedule.make_list(cfg, {"videos": past + ready}, now) == [lang]  # the due slot takes a ready video
    assert schedule.make_list(cfg, {"videos": past + ready, "missed_slots": [sid]}, now) == []
    assert schedule.make_now(cfg, {"videos": past + ready}, now) is True


def test_due_window(cfg):
    at = dt.datetime(2026, 11, 26, 4, 40, tzinfo=IST)
    sid, _ = schedule.due(cfg, set(), at)
    assert sid == "2026-11-26 04:30"
    assert schedule.due(cfg, {sid}, at) is None


def test_a_due_slot_waits_for_make_in_its_own_language(cfg):
    """Post runs on the slot minute: with nothing ready in the slot's language (strict_languages) the slot waits up to
    WAIT_FOR_MAKE for the running Make (no idle Post run), then the Post run reports the miss"""
    cfg["schedule"]["strict_languages"] = True
    day = dt.datetime(2026, 12, 2, 4, 30, tzinfo=IST)
    sid, lang = schedule.due(cfg, set(), day)
    other = "en" if lang == "hi" else "hi"
    history = {"videos": [{"status": "queued", "language": other}]}
    assert schedule.waiting(cfg, history, sid, lang, day + dt.timedelta(minutes=10))
    assert not schedule.work_now(cfg, history, day + dt.timedelta(minutes=10))
    assert schedule.work_now(cfg, history, day + dt.timedelta(minutes=50))  # past the wait: report the missed slot
    history["videos"].append({"status": "queued", "language": lang})
    assert schedule.work_now(cfg, history, day + dt.timedelta(minutes=1))  # a ready video posts at once

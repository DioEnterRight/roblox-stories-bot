"""Upload slots from config.yaml `schedule:` (India time). Pure functions, no I/O.

  schedule:
    every_minutes: 180        # one upload every 3 h = 8 a day
    first: "01:30"            # the first upload of the day; the rest follow every_minutes
    languages: [en, hi]       # slot by slot in this order: en, hi, en, hi ... (continues across midnight)
    language_at: {"19:30": hi}   # optional: these slot times always get this language (the rest follow `languages`)
    make_ahead: 2             # keep the next 2 uploads ready
    make_per_run: 1           # each Make run makes at most this many

Making: each Make run makes the languages of the next `make_ahead` slots that no ready video covers yet.
Posting: the Post workflow runs on the slot minutes and posts the slot that is due (up to one slot interval late, max
3 h). With nothing ready it waits WAIT_FOR_MAKE for the running Make before the slot counts as missed.
A video is tied to its slot (v["slot"] = "YYYY-MM-DD HH:MM") the moment it is picked, so retries never double-post.
"""

import datetime as dt
import re

TIME = re.compile(r"([01]\d|2[0-3]):[0-5]\d")
EPOCH = dt.date(2026, 1, 1)
WAIT_FOR_MAKE = dt.timedelta(minutes=45)  # a slot with nothing ready waits this long for the running Make before it is missed


def _hm(t, what):
    if not TIME.fullmatch(str(t)):
        raise ValueError(f"schedule {what}: time must look like \"09:30\" (24h, India time), got {t!r}")
    return int(t[:2]) * 60 + int(t[3:])


def settings(cfg):
    s = cfg.get("schedule")
    if not isinstance(s, dict):
        raise ValueError("config.yaml schedule: must be the every_minutes / first / languages block (see SETUP.md)")
    every = int(s.get("every_minutes", 180))
    if not 30 <= every <= 1440:
        raise ValueError("schedule every_minutes must be 30-1440")
    langs = s.get("languages") or ["en"]
    enabled = cfg["languages"]["enabled"]
    for l in langs:
        if l not in enabled:
            raise ValueError(f"schedule languages: {l!r} is not in languages.enabled {enabled}")
    return s, every, list(langs)


def times(cfg):
    """-> ["HH:MM", ...] of one day."""
    s, every, _ = settings(cfg)
    first = _hm(s.get("first", "01:30"), "first")
    out, m = [], first % every
    while m < 1440:
        out.append(f"{m // 60:02d}:{m % 60:02d}")
        m += every
    special = language_at(cfg)
    if set(special) - set(out):
        raise ValueError(f"schedule language_at {sorted(set(special) - set(out))}: not upload times ({', '.join(out)})")
    return out


def language_at(cfg):
    """{"HH:MM": lang} slot times that always get one language (by audience activity), {} if not set"""
    special = {str(k): v for k, v in ((cfg.get("schedule") or {}).get("language_at") or {}).items()}
    enabled = cfg["languages"]["enabled"]
    for t, l in special.items():
        _hm(t, "language_at")
        if l not in enabled:
            raise ValueError(f"schedule language_at {t}: {l!r} is not in languages.enabled {enabled}")
    return special


def language_of(cfg, day, t):
    """The language of the slot on `day` at "HH:MM": its language_at entry, else the languages list repeats slot after
    slot, across days."""
    _, _, langs = settings(cfg)
    day_times = times(cfg)
    if t in language_at(cfg):
        return language_at(cfg)[t]
    k = (day - EPOCH).days * len(day_times) + day_times.index(t)
    return langs[k % len(langs)]


def late(cfg):
    """how late a slot may still be posted: one slot interval, at most 3 h"""
    return dt.timedelta(minutes=min(180, settings(cfg)[1]))


def upcoming(cfg, now, n):
    """the next n slots still ahead of now: [(slot id, language)]"""
    out, day = [], now.date()
    while len(out) < n:
        for t in times(cfg):
            start = dt.datetime.combine(day, dt.time(int(t[:2]), int(t[3:])), tzinfo=now.tzinfo)
            if start > now and len(out) < n:
                out.append((f"{day:%Y-%m-%d} {t}", language_of(cfg, day, t)))
        day += dt.timedelta(days=1)
    return out


def to_make(cfg, queued, now, done=None):
    """languages to make now: the next `make_ahead` slots minus what ready videos already cover, at most `make_per_run`.
    done: slot ids already used (done_slots). Given, a due slot that is not done yet comes first: the ready video about
    to be posted there must not also count as cover for a later slot. None = no due check."""
    s, _, _ = settings(cfg)
    have = {}
    for v in queued:
        have[v.get("language", "en")] = have.get(v.get("language", "en"), 0) + 1
    need = []
    ahead = upcoming(cfg, now, int(s.get("make_ahead", 2)))
    hit = due(cfg, done, now) if done is not None else None
    for _, lang in ([hit] if hit else []) + ahead:
        if have.get(lang, 0) > 0:
            have[lang] -= 1
        else:
            need.append(lang)
    return need[: int(s.get("make_per_run", 1))]


def due(cfg, done, now):
    """-> (slot id, language) of the earliest slot whose time has come (at most late() ago) and is not done, else None.
    done = slot ids already used. Looks at yesterday too (slots just after midnight)."""
    for day in (now.date() - dt.timedelta(days=1), now.date()):
        for t in times(cfg):
            start = dt.datetime.combine(day, dt.time(int(t[:2]), int(t[3:])), tzinfo=now.tzinfo)
            sid = f"{day:%Y-%m-%d} {t}"
            if start <= now < start + late(cfg) and sid not in done:
                return sid, language_of(cfg, day, t)
    return None


def waiting(cfg, history, sid, lang, now):
    """True while no video is ready for the due slot `sid` (with strict_languages: none in its language `lang`) and the
    slot is younger than WAIT_FOR_MAKE: the running Make may still finish (it starts Post when its video is ready), so
    the slot is not given up yet. Post runs on the slot minutes, which leaves Make no slack from a late cron."""
    strict = cfg["schedule"].get("strict_languages", False)
    if any(v.get("status") == "queued" and not v.get("slot") and (not strict or v.get("language", "en") == lang) for v in history["videos"]):
        return False
    start = dt.datetime.strptime(sid, "%Y-%m-%d %H:%M").replace(tzinfo=now.tzinfo)
    return now - start < min(WAIT_FOR_MAKE, late(cfg))


def work_now(cfg, history, now):
    """True when a Post run has something to do: a half-posted video to finish, or a due slot (with a video, or past
    the wait for one)."""
    if any(v.get("status") == "queued" and v.get("slot") for v in history["videos"]):
        return True
    hit = due(cfg, done_slots(history), now)
    return hit is not None and not waiting(cfg, history, hit[0], hit[1], now)


def done_slots(history):
    """slot ids already used: every video tied to a slot (posted or half-posted) + the slots reported missed"""
    return {v["slot"] for v in history["videos"] if v.get("slot")} | set(history.get("missed_slots", []))


def make_list(cfg, history, now):
    """languages a Make run makes now (to_make on the history): ready videos not tied to a slot are the cover, and a
    due slot not done yet takes one of them first"""
    free = [v for v in history["videos"] if v.get("status") == "queued" and not v.get("slot")]
    return to_make(cfg, free, now, done_slots(history))


def make_now(cfg, history, now):
    return bool(make_list(cfg, history, now))


if __name__ == "__main__":  # workflow gates, cheap (only pyyaml): post -> due=true|false, make -> make=true|false stats=true|false
    import os
    import sys

    from .common import load_config, load_history, now_ist

    cfg, now = load_config(), now_ist()
    if sys.argv[1:] == ["make"]:
        out = {"make": not cfg.get("paused") and make_now(cfg, load_history(), now), "stats": now.hour in (4, 5)}
    else:
        out = {"due": not cfg.get("paused") and work_now(cfg, load_history(), now)}
    for k, v in out.items():
        print(f"{k}={'true' if v else 'false'}")
        if os.environ.get("GITHUB_OUTPUT"):
            with open(os.environ["GITHUB_OUTPUT"], "a") as f:
                f.write(f"{k}={'true' if v else 'false'}\n")

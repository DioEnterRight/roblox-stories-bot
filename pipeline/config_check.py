"""Fail fast on a broken config.yaml: every value the pipeline reads is checked once, at load, with a message that says
which line to fix. (Only the standard library: the cheap workflow gates import this too.)"""

import pathlib
import re

LANGS = ("en", "hi")
ROOT = pathlib.Path(__file__).resolve().parent.parent

# The final 1080x1920 render on GitHub's free 4-core runners (Make logs 26 Nov - 4 Dec, 57 renders): ~8 s per frame on
# the fast machines (AWS us-east-1, Azure southcentralus), 9-15 s on the other Azure ones. The slowest run averaged
# 15.3 s per frame and its slowest tenth 17.1 s (run 47273986445, timed out at 200 min). The length cap and the render
# timeout are checked against this worst case, so a Make never runs into its timeout. 30 fps = engine plan.mjs default.
RENDER_FPS = 30
WORST_SECONDS_PER_FRAME = 17.5


class ConfigError(ValueError):
    pass


def _need(cond, msg):
    if not cond:
        raise ConfigError(f"config.yaml: {msg}")


def _num(d, key, lo, hi, where):
    v = d.get(key)
    _need(isinstance(v, (int, float)) and not isinstance(v, bool) and lo <= v <= hi, f"{where}.{key} must be a number {lo}-{hi} (got {v!r})")


def validate(cfg):
    _need(isinstance(cfg, dict), "the file is empty or not a mapping")
    _need(isinstance(cfg.get("paused", False), bool), "paused must be true or false")
    s = cfg.get("schedule") or {}
    _num(s, "every_minutes", 30, 1440, "schedule")
    _num(s, "make_ahead", 1, 6, "schedule")
    _num(s, "make_per_run", 1, 3, "schedule")
    _need(isinstance(s.get("languages"), list) and s["languages"], "schedule.languages must be a list like [en, hi]")
    langs = cfg.get("languages") or {}
    enabled = langs.get("enabled") or []
    _need(enabled and all(l in LANGS for l in enabled), f"languages.enabled must use {LANGS}")
    for l in enabled:
        p = langs.get(l) or {}
        for k in ("name", "prompt", "edge_voice", "kokoro_voice", "tts_lang"):
            _need(isinstance(p.get(k), str) and p[k], f"languages.{l}.{k} is missing")
        _num(p, "words_per_second", 1.5, 4.0, f"languages.{l}")
        if "max_words" in p:
            _num(p, "max_words", 30, 200, f"languages.{l}")
            _need(p["max_words"] > (cfg.get("writing") or {}).get("min_words", 0), f"languages.{l}.max_words must be above writing.min_words")
    for l in s["languages"]:
        _need(l in enabled, f"schedule.languages uses {l!r}, which is not in languages.enabled")
    v = cfg.get("voice") or {}
    _need(v.get("engine") in ("gemini", "edge", "kokoro"), "voice.engine must be gemini, edge or kokoro")
    if v["engine"] == "gemini":
        g = v.get("gemini") or {}
        for k in ("model", "voice"):
            _need(isinstance(g.get(k), str) and g[k], f"voice.gemini.{k} is missing")
        style = g.get("style") or {}
        for l in enabled:
            _need(isinstance(style.get(l), str) and style[l].strip(), f"voice.gemini.style.{l} is missing")
    for k, lo, hi in (("gap_seconds", 0, 2), ("punch_pause", 0, 2), ("edge_pause", 0, 10), ("lead_in", 0, 2)):
        _num(v, k, lo, hi, "voice")
    for l in enabled:  # the niche lives in the channel skill: languages.<l>.niche -> a NICHE.md with >= 3 situations
        rel = (langs.get(l) or {}).get("niche")
        f = ROOT / str(rel or "")
        _need(isinstance(rel, str) and rel and f.is_file(), f"languages.{l}.niche must point at the channel skill's NICHE.md (got {rel!r})")
        block = re.search(r"<!-- packet:niche -->\n(.*?)<!-- /packet -->", f.read_text(encoding="utf-8"), re.DOTALL)
        _need(
            block and sum(x.startswith("- ") for x in block.group(1).splitlines()) >= 3,
            f"{rel}: needs a <!-- packet:niche --> block with at least 3 '- situation' lines",
        )
    lat = s.get("language_at") or {}
    _need(isinstance(lat, dict) and all(v in enabled for v in lat.values()), "schedule.language_at must map \"HH:MM\" to an enabled language")
    i = cfg.get("ideas") or {}
    _num(i, "candidates", 3, 15, "ideas")
    _num(i, "similarity_threshold", 0.2, 0.95, "ideas")
    w = cfg.get("writing") or {}
    for k, lo, hi in (
        ("min_lines", 3, 10),
        ("max_lines", 3, 12),
        ("min_words", 20, 150),
        ("max_words", 30, 200),
        ("good_enough", 1, 10),
        ("rewrite_rounds", 0, 3),
    ):
        _num(w, k, lo, hi, "writing")
    _need(w["min_lines"] <= w["max_lines"] and w["min_words"] < w["max_words"], "writing: min must be below max")
    st = cfg.get("studio") or {}
    for k, lo, hi in (("revise_rounds", 0, 3), ("good_enough", 1, 10), ("max_stills", 4, 20), ("render_timeout_minutes", 20, 330)):
        _num(st, k, lo, hi, "studio")
    f = cfg.get("freellm") or {}
    roles = f.get("roles") or {}
    for r in ("writer", "critic", "director", "judge"):
        _need(isinstance(roles.get(r), dict) and isinstance(roles[r].get("prefer"), list), f"freellm.roles.{r}.prefer must be a list")
    _num(f, "max_calls_per_video", 4, 80, "freellm")
    _num(f, "monthly_token_cap", 100_000, 10_000_000_000, "freellm")
    b = cfg.get("brand") or {}
    _need(str(b.get("corner_handle", "")).startswith("@"), "brand.corner_handle must look like @name")
    _need(b.get("outro_headline") and b.get("channel_name"), "brand.outro_headline and brand.channel_name are required")
    _need(isinstance(b.get("outro"), dict) and all(k in (b["outro"].get("en") or {}) for k in ("caption", "spoken")), "brand.outro.en needs caption and spoken")
    p = cfg.get("publish") or {}
    _need(p.get("youtube_mode") in ("api", "manual", "off"), "publish.youtube_mode must be api, manual or off")
    _need(isinstance(p.get("instagram"), bool), "publish.instagram must be true or false")
    vid = cfg.get("video") or {}
    _num(vid, "min_seconds", 5, 60, "video")
    _num(vid, "max_seconds", 15, 89, "video")
    worst = render_minutes(vid["max_seconds"])
    _need(
        worst <= st["render_timeout_minutes"],
        f"video.max_seconds {vid['max_seconds']} can take {worst:.0f} min to render on a slow runner, more than "
        f"studio.render_timeout_minutes {st['render_timeout_minutes']}: lower max_seconds (or raise the timeout, and the "
        "Make job's timeout-minutes in .github/workflows/make-video.yml with it)",
    )
    return cfg


def render_minutes(seconds):
    """Worst-case minutes for the final render of a video this long (the slowest runner measured)."""
    return seconds * RENDER_FPS * WORST_SECONDS_PER_FRAME / 60

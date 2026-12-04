"""Gemini Flash TTS (primary voice): offline tests only, nothing here reaches Google."""

import json

import numpy as np
import pytest

from pipeline import gemini_tts, voice

SR = gemini_tts.SR


def _tone(sec):
    t = np.arange(int(sec * SR)) / SR
    return (0.3 * np.sin(2 * np.pi * 220 * t)).astype(np.float32)


def _gap(sec):
    return np.zeros(int(sec * SR), dtype=np.float32)


@pytest.fixture
def no_ffmpeg(monkeypatch):
    """synthesize() resamples to 48 kHz with ffmpeg at the end: not needed to check the timeline"""
    monkeypatch.setattr(voice.subprocess, "run", lambda *a, **k: None)
    monkeypatch.setattr(voice.time, "sleep", lambda s: None)


def _cfg(engine="gemini"):
    return {
        "voice": {
            "engine": engine,
            "gap_seconds": 0.2,
            "punch_pause": 0.45,
            "lead_in": 0.12,
            "edge_retries": 1,
            "gemini": {"voice": "Puck", "model": "gemini-3.1-flash-tts-preview", "style": {"en": "Deadpan CEO.", "hi": "गंभीर सीईओ की तरह बोलिए।"}},
        }
    }


HI_SCRIPT = {
    "punch_line": 1,
    "lines": [
        {"text": "मैं सुबह 6:00 बजे उठता हूँ।", "caption": "Main subah 6:00 baje uthta hoon."},
        {"text": "फिर वापस सो जाता हूँ।", "caption": "Phir wapas so jaata hoon."},
    ],
}
HI = {"code": "hi", "edge_voice": "hi-IN-MadhurNeural", "kokoro_voice": "hm_omega", "tts_lang": "hi"}


def test_split_lines_cuts_at_the_longest_pauses():
    # 3 lines with 0.9 s pauses, plus a short 0.2 s breath inside line 2 that must NOT become a cut
    audio = np.concatenate([_gap(0.3), _tone(1.5), _gap(0.9), _tone(0.8), _gap(0.2), _tone(0.7), _gap(0.9), _tone(1.2), _gap(0.4)])
    spans = gemini_tts.split_lines(audio, 3)
    lens = [(b - a) / SR for a, b in spans]
    assert len(spans) == 3 and abs(lens[0] - 1.5) < 0.05 and abs(lens[1] - 1.7) < 0.06 and abs(lens[2] - 1.2) < 0.05


def _breath(sec):
    rng = np.random.default_rng(1)
    return (0.03 * rng.standard_normal(int(sec * SR))).astype(np.float32)  # soft noise, rms 0.03


TORN = [
    "A torn hundred-dollar bill can be worth zero, or a hundred.",
    "Imagine you're Dana.",
    "At your kitchen table, your hundred-dollar bill rips, and you keep the bigger piece.",
]


def test_a_breath_in_the_line_end_pause_and_a_comma_pause_do_not_move_the_cuts():
    """12-04 torn cash: the 1.2 s pause after line 1 had a breath in it (two 0.5 s halves) while line 1 had a 0.55 s
    comma pause, so 'the longest pauses' cut inside line 1 and merged lines -> captions up to 7 s late"""
    share = gemini_tts.shares(TORN)
    secs = [share[0] * 12 * 1.1, share[1] * 12, share[2] * 12 * 0.9]
    line1 = np.concatenate([_tone(secs[0] * 0.6), _gap(0.55), _tone(secs[0] * 0.4)])
    audio = np.concatenate([_gap(0.2), line1, _gap(0.5), _breath(0.2), _gap(0.5), _tone(secs[1]), _gap(0.8), _tone(secs[2]), _gap(0.3)])
    spans = gemini_tts.split_lines(audio, 3, share)
    lens = [(b - a) / SR for a, b in spans]
    assert abs(lens[0] - (secs[0] + 0.55)) < 0.06 and abs(lens[1] - secs[1]) < 0.06 and abs(lens[2] - secs[2]) < 0.06
    assert len(gemini_tts.cut(audio, TORN)) == 3  # passes the per-line check too


def test_a_reply_whose_pauses_do_not_fit_the_lines_falls_back():
    """a merged line cannot be hidden by the per-word limit any more (1.2 s a word used to pass): raise -> edge-tts"""
    lines = ["One short line.", "This is a much longer second line with many words in it.", "And a third long line with many words as well."]
    audio = np.concatenate([_tone(1.0), _gap(0.9), _tone(5.4), _gap(0.25), _tone(0.5), _gap(0.2)])  # lines 2+3 merged
    with pytest.raises(gemini_tts.GeminiError, match="split failed"):
        gemini_tts.cut(audio, lines)


def test_a_soft_consonant_next_to_a_short_closure_stays_in_its_line():
    """only real pauses (>= PAUSE_SIDE) on both sides join around a breath: 'pause, soft s, 60 ms closure, word' is a
    line start, and cutting the s would clip the word"""
    soft_s = _breath(0.12)
    audio = np.concatenate([_tone(1.5), _gap(0.9), soft_s, _gap(0.06), _tone(1.4), _gap(0.3)])
    spans = gemini_tts.split_lines(audio, 2)
    assert abs((spans[1][1] - spans[1][0]) / SR - (0.12 + 0.06 + 1.4)) < 0.05  # the s is still in line 2


def test_one_line_is_the_whole_speech():
    audio = np.concatenate([_gap(0.2), _tone(1.0), _gap(0.4), _tone(1.0), _gap(0.2)])
    ((a, b),) = gemini_tts.split_lines(audio, 1)
    assert abs((b - a) / SR - 2.4) < 0.05 and len(gemini_tts.cut(audio, ["one two three four five"])) == 1


def test_hindi_shares_count_matras():
    lines = ["ये फ़ोन गैजेट नहीं, आपकी सोशल करेंसी का बैंक है।", "कल्पना कीजिए।"]
    share = gemini_tts.shares(lines)
    assert abs(sum(share) - 1) < 1e-9 and share[0] > 3 * share[1]


def test_split_lines_refuses_when_pauses_are_missing():
    with pytest.raises(gemini_tts.GeminiError):
        gemini_tts.split_lines(np.concatenate([_tone(2.0), _gap(0.5), _tone(2.0)]), 4)


def test_speak_script_rejects_a_line_that_is_too_long_for_its_words(monkeypatch):
    """a merged or skipped line shows up as a crazy seconds-per-word: refuse, so the video falls back to edge-tts"""
    monkeypatch.setattr(gemini_tts, "_request", lambda *a, **k: np.concatenate([_tone(6.0), _gap(0.9), _tone(1.0)]))
    with pytest.raises(gemini_tts.GeminiError):
        gemini_tts.speak_script(["one two", "three four"], "Puck", "m", "style", "k")


def test_key_comes_from_freellmapi_keys(monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.setenv("FREELLMAPI_KEYS", json.dumps([{"platform": "groq", "key": "g"}, {"platform": "Google", "key": "AIza-x"}]))
    assert gemini_tts.api_key() == "AIza-x"
    monkeypatch.setenv("FREELLMAPI_KEYS", json.dumps([{"platform": "groq", "key": "g"}]))
    assert gemini_tts.api_key() is None
    monkeypatch.setenv("FREELLMAPI_KEYS", "not json")
    assert gemini_tts.api_key() is None
    monkeypatch.setenv("GEMINI_API_KEY", "AIza-direct")
    assert gemini_tts.api_key() == "AIza-direct"


def test_gemini_voice_builds_the_timeline_from_the_exact_spoken_text(monkeypatch, tmp_path, no_ffmpeg):
    sent = {}

    def speak(lines, voice_name, model, style, key):
        sent.update(lines=lines, voice=voice_name, model=model, style=style)
        return [_tone(1.6), _tone(1.0)]

    monkeypatch.setattr(gemini_tts, "api_key", lambda: "k")
    monkeypatch.setattr(gemini_tts, "speak_script", speak)
    words, secs, eng = voice.synthesize(_cfg(), HI_SCRIPT, HI, tmp_path)
    assert eng == "gemini"
    # the same Devanagari text edge-tts / Kokoro would speak (clock time in words), one request, Puck, Hindi style
    assert sent["lines"] == [voice.speakable(l["text"], "hi") for l in HI_SCRIPT["lines"]]
    assert sent["voice"] == "Puck" and sent["model"] == "gemini-3.1-flash-tts-preview" and sent["style"].startswith("गंभीर")
    l1, l2 = words["lines"]
    assert [w["w"] for w in l1["words"]] == HI_SCRIPT["lines"][0]["caption"].split()  # captions shown, Roman Hinglish
    assert [w["w"] for w in l2["words"]] == HI_SCRIPT["lines"][1]["caption"].split()
    assert l1["start"] >= 0.12 and l2["start"] - l1["end"] >= 0.45 + 0.2 - 0.05  # gap + punch-line beat
    ts = [w["s"] for w in words["words"]]
    assert ts == sorted(ts) and words["duration"] == round(secs, 3) and secs > 2.6
    assert (tmp_path / "words.json").exists()


def test_any_gemini_failure_makes_the_whole_video_with_edge(monkeypatch, tmp_path, no_ffmpeg):
    monkeypatch.setattr(gemini_tts, "api_key", lambda: "k")
    monkeypatch.setattr(gemini_tts, "speak_script", lambda *a, **k: (_ for _ in ()).throw(gemini_tts.GeminiError("HTTP 429")))
    edged = []

    def edge(text, lp, vcfg):
        edged.append(text)
        return _tone(1.0), [(w, 0.1 * i, 0.1 * i + 0.08) for i, w in enumerate(text.split())]

    monkeypatch.setattr(voice, "_line_edge", edge)
    _, _, eng = voice.synthesize(_cfg(), HI_SCRIPT, HI, tmp_path)
    assert eng == "edge" and len(edged) == 2  # every line, never a mix of voices


def test_no_key_falls_back_without_a_request(monkeypatch, tmp_path, no_ffmpeg):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("FREELLMAPI_KEYS", raising=False)
    monkeypatch.setattr(gemini_tts, "_request", lambda *a, **k: pytest.fail("Gemini called without a key"))
    monkeypatch.setattr(voice, "_line_edge", lambda text, lp, vcfg: (_tone(1.0), [(w, 0.0, 0.1) for w in text.split()]))
    assert voice.synthesize(_cfg(), HI_SCRIPT, HI, tmp_path)[2] == "edge"


def test_test_mode_never_calls_gemini(monkeypatch, tmp_path, no_ffmpeg):
    """produce --test passes allow_edge=False: offline Kokoro only, even with a key around"""
    monkeypatch.setattr(gemini_tts, "api_key", lambda: "k")
    monkeypatch.setattr(gemini_tts, "_request", lambda *a, **k: pytest.fail("Gemini called in test mode"))
    monkeypatch.setattr(voice, "_line_edge", lambda *a: pytest.fail("edge-tts called in test mode"))
    (tmp_path / "models").mkdir()
    (tmp_path / "models" / "kokoro.onnx").write_bytes(b"")
    monkeypatch.setattr(voice, "MODELS", tmp_path / "models")
    monkeypatch.setattr(voice, "_kokoro", lambda: None)
    monkeypatch.setattr(voice, "_line_kokoro", lambda k, text, lp: (_tone(1.0), [(w, 0.0, 0.1) for w in text.split()]))
    assert voice.synthesize(_cfg(), HI_SCRIPT, HI, tmp_path, allow_edge=False)[2] == "kokoro"


def test_config_ships_gemini_puck_for_both_languages(cfg):
    g = cfg["voice"]["gemini"]
    assert cfg["voice"]["engine"] == "gemini" and g["voice"] == "Puck" and g["model"] == "gemini-3.1-flash-tts-preview"
    assert any("ऀ" <= ch <= "ॿ" for ch in g["style"]["hi"]) and g["style"]["en"]

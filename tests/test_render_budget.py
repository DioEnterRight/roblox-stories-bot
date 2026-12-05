"""The final render never runs into a timeout. Run 47273986445 (12-04): a 36.5 s Hindi video (1096 frames) was killed
at 200 min with 70 % rendered on a slow runner (15.3 s per frame) and the whole Make was lost."""

import copy
import json
import math
import shutil
import subprocess

import pytest
import yaml

from pipeline import config_check, engine, produce, qc
from pipeline.common import ROOT

GITHUB_MAX_JOB_MINUTES = 360
BEFORE_RENDER_MINUTES = 25  # setup + script + voice + stills: up to 22.3 min in the Make logs 26 Nov - 4 Dec


def _make_job_timeout():
    wf = yaml.safe_load((ROOT / ".github" / "workflows" / "make-video.yml").read_text(encoding="utf-8"))
    return wf["jobs"]["make"]["timeout-minutes"]


def test_the_longest_allowed_video_renders_inside_both_timeouts(cfg):
    worst = cfg["video"]["max_seconds"] * config_check.RENDER_FPS * config_check.WORST_SECONDS_PER_FRAME / 60
    render_timeout = cfg["studio"]["render_timeout_minutes"]
    assert worst <= render_timeout, f"{cfg['video']['max_seconds']} s can take {worst:.0f} min on a slow runner"
    assert render_timeout + BEFORE_RENDER_MINUTES <= _make_job_timeout() <= GITHUB_MAX_JOB_MINUTES


def test_the_worst_case_is_not_below_the_slowest_runner_measured():
    # run 47273986445: 70 % of 1096 frames in 195.2 min = 15.3 s per frame; its slowest tenth (40-50 %) took 31.2 min
    assert config_check.WORST_SECONDS_PER_FRAME >= 31.2 * 60 / 109.6


def test_config_refuses_a_length_the_render_timeout_cannot_cover(cfg):
    bad = copy.deepcopy(cfg)
    bad["video"]["max_seconds"] = 60
    with pytest.raises(config_check.ConfigError, match="render"):
        config_check.validate(bad)


def _project(monkeypatch, tmp_path, seconds):
    monkeypatch.setattr(engine, "PROJECTS", tmp_path / "projects")
    monkeypatch.setattr(engine, "RENDERS", tmp_path / "renders")
    d = tmp_path / "projects" / "v-x"
    d.mkdir(parents=True)
    (d / "reel.json").write_text(json.dumps({"durationSec": seconds, "fps": 30}), encoding="utf-8")


def test_render_final_refuses_a_video_the_timeout_cannot_cover(monkeypatch, tmp_path):
    _project(monkeypatch, tmp_path, 36.53)
    monkeypatch.setattr(engine, "_stream", lambda cmd, timeout_s: pytest.fail("started a render that cannot finish"))
    with pytest.raises(RuntimeError, match="1096 frames"):
        engine.render_final("v-x", 315)


def test_render_final_renders_what_fits(monkeypatch, tmp_path):
    _project(monkeypatch, tmp_path, 35.7)  # the longest video that was posted (12-03, 1071 frames)
    started = []

    def fake_stream(cmd, timeout_s):
        started.append(timeout_s)
        (tmp_path / "renders" / "v-x").mkdir(parents=True)
        (tmp_path / "renders" / "v-x" / "v-x.master.mp4").write_bytes(b"x")
        return 0, ""

    monkeypatch.setattr(engine, "_stream", fake_stream)
    assert engine.render_final("v-x", 315)[0].name == "v-x.master.mp4" and started == [315 * 60]


def _words(voice_seconds):
    """A voice track of this length whose last line is the ~4 s outro (tail = the 0.35 s minimum)."""
    end = voice_seconds - 0.2
    lines = [
        {"id": "l1", "speaker": "NARRATOR", "text": "a", "start": 0.12, "end": end - 4.3, "words": [{"w": "a", "s": 0.12, "e": end - 4.3}]},
        {"id": "l2", "speaker": "NARRATOR", "text": "b", "start": end - 4.1, "end": end, "words": [{"w": "b", "s": end - 4.1, "e": end}]},
    ]
    return {"duration": voice_seconds, "lines": lines, "words": [w for l in lines for w in l["words"]]}


@pytest.mark.parametrize("voice_seconds,renders", [(38.5, True), (36.2, True), (35.35, True), (21.3, True), (45.0, False)])
def test_the_length_gate_runs_right_after_the_voice(cfg, monkeypatch, tmp_path, voice_seconds, renders):
    """36.2 s of voice = the 36.5 s video that timed out; 38.5 s = the Hindi voice refused by Make 47341859250 (12-04):
    both now play up to MAX_SPEEDUP faster and fit. 35.35 s = the 35.7 s one posted on 12-03 (the longest, no speed-up).
    45 s would need 1.27x: still refused before any rendering."""
    script = {"title": "Startup pitch", "topic": "startup pitch", "lines": [{"text": "a", "caption": "a"}]}
    look = {"main": "ceo", "main_mood": "calm", "locations": ["office"], "music_style": "keys"}
    monkeypatch.setattr(produce, "OUT", tmp_path)
    monkeypatch.setattr(produce, "get_script", lambda *a: (copy.deepcopy(script), None))
    monkeypatch.setattr(produce.variety, "pick", lambda seed, history: look)
    monkeypatch.setattr(produce.engine, "project_dir", lambda slug: tmp_path)
    monkeypatch.setattr(produce.engine, "cleanup", lambda slug: None)
    monkeypatch.setattr(produce.voice, "synthesize", lambda *a, **k: (_words(voice_seconds), voice_seconds, "edge"))
    monkeypatch.setattr(produce.voice, "speed_up", lambda project_dir, words, f: produce.voice.scale_words(words, f))

    class Reached(Exception):
        pass

    def studio(cfg, script, words, *a, **k):
        seconds = produce.compiler.reel_seconds(cfg, script, words)
        assert seconds <= cfg["video"]["max_seconds"] - produce.LENGTH_MARGIN
        assert (seconds < voice_seconds) == (voice_seconds > 35.4)  # sped up only when it had to be
        raise Reached

    monkeypatch.setattr(produce.studio, "make", studio)
    with pytest.raises(Reached if renders else RuntimeError, match=None if renders else "too long"):
        produce.produce_one(cfg, {"videos": []}, {}, "hi", test=True)


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="needs ffmpeg")
def test_a_video_at_the_gate_limit_passes_the_quality_check(cfg, tmp_path):
    """The gate keeps LENGTH_MARGIN under video.max_seconds; the mp4 (frames + AAC) must still fit qc.check's max."""
    seconds = cfg["video"]["max_seconds"] - produce.LENGTH_MARGIN
    n = math.ceil(seconds * 30)
    out = tmp_path / "v.mp4"
    subprocess.run(
        ["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "color=c=gray:s=108x192:r=30", "-f", "lavfi", "-i", "aevalsrc=0.3*sin(2*PI*440*t):s=48000"]
        + ["-frames:v", str(n), "-t", f"{n / 30:.4f}", "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", "-c:a", "aac", out],
        check=True,
    )
    assert qc.check(out, cfg["video"]["min_seconds"], cfg["video"]["max_seconds"], size=(108, 192)) <= cfg["video"]["max_seconds"]

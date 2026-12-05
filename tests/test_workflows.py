import yaml

from pipeline.common import ROOT

WF = ROOT / ".github" / "workflows"


def _load(name):
    return yaml.safe_load((WF / name).read_text())


def test_every_job_has_a_timeout_and_least_privilege():
    for f in WF.glob("*.yml"):
        wf = yaml.safe_load(f.read_text())
        assert "permissions" in wf, f.name
        for name, job in wf["jobs"].items():
            assert "timeout-minutes" in job, (f.name, name)


def test_secrets_only_reach_the_steps_that_need_them():
    for f in WF.glob("*.yml"):
        wf = yaml.safe_load(f.read_text())
        for job in wf["jobs"].values():
            assert "secrets." not in yaml.safe_dump(job.get("env", {})), f"{f.name}: secrets in job-level env"
            for step in job.get("steps", []):
                env = yaml.safe_dump(step.get("env", {}))
                if "FREELLMAPI_KEYS" in env:  # FreeLLMAPI itself, or the video step (its Google key = the Gemini voice)
                    run = step.get("run", "")
                    assert "start_freellmapi" in run or "pipeline.produce" in run, f.name


def test_the_voice_step_gets_the_gemini_key_but_test_mode_does_not():
    step = next(s for s in _load("make-video.yml")["jobs"]["make"]["steps"] if s.get("name") == "Make the video")
    key = step["env"]["FREELLMAPI_KEYS"]
    assert "secrets.FREELLMAPI_KEYS" in key and "env.TEST != 'true'" in key


def test_make_and_post_have_separate_queues():
    assert _load("make-video.yml")["concurrency"]["group"] != _load("post-video.yml")["concurrency"]["group"]


def test_make_chains_itself_only_while_slots_need_videos():
    """GitHub's cron fires hours late: a real Make that queued a NEW video starts the next one while the gate still wants
    one. A chained run is never a test and still passes the gate. The chain is its own job: actions: write never sits on
    the runner that ran third-party code."""
    wf = _load("make-video.yml")
    assert wf[True]["workflow_dispatch"]["inputs"]["chain"]["default"] is False and "actions" not in wf["permissions"]
    gate = wf["jobs"]["gate"]
    assert "!inputs.chain" in gate["outputs"]["make"] and "inputs.chain" in next(s for s in gate["steps"] if s.get("id") == "gate")["if"]
    make = wf["jobs"]["make"]
    assert "!inputs.chain" in make["env"]["TEST"] and "actions" not in make.get("permissions", {})
    names = [s.get("name", "") for s in make["steps"]]
    assert names.index("Count the ready videos before making") < names.index("Make the video")
    chain = wf["jobs"]["chain"]
    assert chain["needs"] == "make" and chain["permissions"] == {"contents": "read", "actions": "write"}
    assert "needs.make.result == 'success'" in chain["if"] and "needs.make.outputs.test != 'true'" in chain["if"]
    assert chain["steps"][0]["with"]["persist-credentials"] is False
    run = chain["steps"][-1]["run"]
    assert chain["steps"][-1]["env"]["BEFORE"] == "${{ needs.make.outputs.before }}" and "not in b" in run
    assert "-f chain=true -f test=false" in run and "-f scheduled=true" in run and "::warning::" in run


def test_post_can_be_started_like_the_timer():
    """a finished Make (and anyone covering a stalled cron) can start Post in 'scheduled' mode: it posts only if a slot
    is due, under that slot's id, so a late cron run never posts the same slot twice"""
    wf = _load("post-video.yml")
    assert wf[True]["workflow_dispatch"]["inputs"]["scheduled"]["default"] is False
    st = [s for job in wf["jobs"].values() for s in job["steps"]]
    gate = next(s for s in st if s.get("id") == "gate")["run"]
    assert 'inputs.scheduled }}" != "true"' in gate and "python -m pipeline.schedule" in gate
    assert "!inputs.scheduled && '--now'" in next(s for s in st if "pipeline.publish" in s.get("run", ""))["run"]
    assert "-f scheduled=true" in _load("make-video.yml")["jobs"]["chain"]["steps"][-1]["run"]

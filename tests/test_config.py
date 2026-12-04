import copy

import pytest

from pipeline import config_check


def test_repo_config_is_valid(cfg):
    assert cfg["schedule"]["languages"] == ["en", "hi"]
    assert sorted(cfg["schedule"]["language_at"].values()) == ["en"] * 4 + ["hi"] * 4


def test_missing_niche_file_fails_fast(cfg):
    bad = copy.deepcopy(cfg)
    bad["languages"]["hi"]["niche"] = "nope/NICHE.md"
    with pytest.raises(config_check.ConfigError):
        config_check.validate(bad)


@pytest.mark.parametrize(
    "path,value",
    [
        (("schedule", "every_minutes"), 5),
        (("schedule", "languages"), ["fr"]),
        (("voice", "engine"), "siri"),
        (("publish", "youtube_mode"), "auto"),
        (("writing", "min_words"), 500),
        (("languages", "hi", "max_words"), 20),
        (("languages", "hi", "max_words"), 38),
    ],
)
def test_bad_values_fail_fast(cfg, path, value):
    bad = copy.deepcopy(cfg)
    d = bad
    for k in path[:-1]:
        d = d[k]
    d[path[-1]] = value
    with pytest.raises(config_check.ConfigError):
        config_check.validate(bad)

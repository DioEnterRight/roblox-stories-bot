"""Language profiles (config.yaml -> languages). One video = one language.

The repo config has no niche: `languages.<lang>.niche` points at that language's NICHE.md in the channel skill
(.claude/skills/dios-stories/channels/<language>/), whose `<!-- packet:niche -->` block lists the situations the
jokes come from, one per line. English = the office/startup world; Hindi = the same CEO in Indian everyday life.
"""

import re

from .common import ROOT

PACKET = re.compile(r"<!-- packet:(\w+) -->\n(.*?)<!-- /packet -->", re.DOTALL)


def profile(cfg, code):
    langs = cfg["languages"]
    if code not in langs.get("enabled", []) or code not in langs:
        raise ValueError(f"Language '{code}' is not enabled in config.yaml -> languages")
    p = dict(langs[code])
    p["code"] = code
    return p


def niche_lines(rel):
    """the bullet lines of a NICHE.md `niche` packet, in order"""
    path = ROOT / rel
    if not path.is_file():
        raise ValueError(f"niche file not found: {rel}")
    packets = dict(PACKET.findall(path.read_text(encoding="utf-8")))
    if "niche" not in packets:
        raise ValueError(f"{rel}: no <!-- packet:niche --> block")
    return [l[2:].strip() for l in packets["niche"].splitlines() if l.startswith("- ") and l[2:].strip()]


def categories(cfg, code):
    """the situations this language's jokes come from (its channel skill's niche)"""
    return niche_lines(profile(cfg, code)["niche"])

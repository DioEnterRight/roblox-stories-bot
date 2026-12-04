"""Channel branding (config.yaml `brand`): @outrichguy in the top-right corner of every frame (inside the 9:16 safe
zone), and a last-~4-seconds outro where the CEO turns to camera, asks the skit's comment question and says the follow
line, while the question (speech bubble) and a big "FOLLOW @outrichguy" card (Dio's Stories underneath) take the screen.

  add_outro(cfg, script, language)   -> script with the outro line appended (spoken by the CEO's voice)
  force_outro_shot(shots, script)    -> the director's shot list with one fixed shot for the outro line
  meta(cfg, script, words)           -> reel.meta.brand for the engine (corner tag + outro timing)
"""

import copy
import re

DEVANAGARI = re.compile(r"[\u0900-\u097F]")
FALLBACK_HOOK = {
    "en": {"text": "Would you have done the same?", "caption": "Would you have done the same?"},
    "hi": {"text": "आप होते तो क्या करते?", "caption": "Aap hote toh kya karte?"},
}


def comment_hook(script, language):
    """the skit's outro question {text (voice), caption (Latin letters)}: 3-9 words ending in '?', else a safe one"""
    h = script.get("comment_hook")
    h = h if isinstance(h, dict) else {"text": h, "caption": h} if isinstance(h, str) else {}
    text = re.sub(r"\s+", " ", str(h.get("text") or "")).strip()
    cap = re.sub(r"\s+", " ", str(h.get("caption") or "")).strip()
    ok = (
        text.endswith("?")
        and cap.endswith("?")
        and 3 <= len(text.split()) <= 9
        and 3 <= len(cap.split()) <= 9
        and not DEVANAGARI.search(cap)
        and (language != "hi" or DEVANAGARI.search(text))
        and not re.search(r"comment|subscribe|let me know|like and", cap, re.IGNORECASE)
    )
    return {"text": text, "caption": cap} if ok else dict(FALLBACK_HOOK.get(language, FALLBACK_HOOK["en"]))


def add_outro(cfg, script, language):
    b = cfg["brand"]
    o = b["outro"].get(language) or b["outro"]["en"]
    script = copy.deepcopy(script)
    if script["lines"] and script["lines"][-1].get("outro"):
        return script
    q = comment_hook(script, language)
    script["comment_hook"] = q
    script["lines"].append(
        {"text": q["text"] + " " + o["spoken"], "caption": q["caption"] + " " + o["caption"], "outro": True, "ceo": {"action": "point", "expression": "happy"}}
    )
    return script


def outro_index(script):
    i = len(script["lines"]) - 1
    return i if i >= 0 and script["lines"][i].get("outro") else None


def force_outro_shot(shots, script):
    """Drop whatever the director planned for the outro line and add one shot: the CEO, medium, facing camera."""
    oi = outro_index(script)
    if oi is None or not isinstance(shots, list):
        return shots
    line_no = oi + 1
    keep = [s for s in shots if isinstance(s, dict) and int((s.get("start") or {}).get("line", 0) or 0) < line_no]
    base = keep[0] if keep else {}
    keep.append(
        {
            "start": {"line": line_no, "word": 0},
            "location": base.get("location"),
            "spot": base.get("spot"),
            "framing": "medium",
            "move": "push_in",
            "ceo": {"action": "point", "expression": "happy", "hold": "none"},
            "events": [{"word": {"line": line_no, "word": 0}, "do": "hop"}],
            "outro": True,
        }
    )
    return keep


def meta(cfg, script, words):
    b = cfg["brand"]
    out = {"corner": b["corner_handle"]}
    oi = outro_index(script)
    if oi is not None and oi < len(words["lines"]):
        ws = words["lines"][oi]["words"]
        out["outro"] = {
            "start": ws[0]["s"],
            "headline": b["outro_headline"],
            "sub": b["channel_name"],
            "minSec": float(b["outro_seconds"]),
            "question": (script.get("comment_hook") or {}).get("caption", ""),
        }
    return out


def tail_seconds(cfg, script, words, base=0.35):
    """Hold the end so the outro lasts at least `brand.outro_seconds`."""
    oi = outro_index(script)
    if oi is None:
        return base
    ws = words["lines"][oi]["words"]
    return max(base, float(cfg["brand"]["outro_seconds"]) - (ws[-1]["e"] - ws[0]["s"]))

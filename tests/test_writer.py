import pytest

from pipeline import languages, writer


@pytest.mark.parametrize("code", ["en", "hi"])
def test_bank_scripts_are_valid(cfg, code):
    lp = languages.profile(cfg, code)
    for s in writer.bank(lp):
        problems = writer.validate(s, lp, writer.word_rules(cfg, lp))
        assert not problems, (s["title"], problems)
        for l in s["lines"]:
            assert l["caption"] and l["caption"].isascii(), l
            if code == "hi":
                assert len(l["caption"].split()) == len(l["text"].split()), l
            else:
                assert l["caption"] == l["text"]
            assert l["emphasis"]


def test_validate_rejects_devanagari_in_english(cfg):
    lp = languages.profile(cfg, "en")
    s = {"title": "t", "lines": [{"text": "मैं CEO हूँ और meeting है " * 2}] * 5}
    assert any("Devanagari" in p for p in writer.validate(s, lp, cfg["writing"]))


def test_validate_rejects_latin_in_hindi_voice_text(cfg):
    """Latin words inside a Hindi voice line get spelled out / mangled by the Hindi TTS: the writer must redraft."""
    lp = languages.profile(cfg, "hi")
    line = {"text": "मैं अपनी company का बॉस हूँ और टीम भी मैं ही हूँ", "caption": "main apni company ka boss hoon aur team bhi main hi hoon"}
    s = {"title": "t", "lines": [dict(line) for _ in range(5)]}
    assert any("Latin letters" in p and "company" in p for p in writer.validate(s, lp, cfg["writing"]))
    for l in s["lines"]:
        l["text"] = l["text"].replace("company", "कंपनी")
    assert not any("Latin letters" in p for p in writer.validate(s, lp, cfg["writing"]))


def test_validate_spells_acronyms_and_k_numbers_in_devanagari(cfg):
    """The usual Latin leftovers from free models (CEO, AI, KPI, Q3, 50k) are fixed in place, not a failed draft."""
    lp = languages.profile(cfg, "hi")
    line = {"text": "मेरा CEO बोला AI से Q3 में 50k और 2K बचेंगे भाई", "caption": "mera CEO bola AI se Q3 mein 50k aur 2K bachenge bhai"}
    s = {"title": "t", "lines": [dict(line) for _ in range(5)]}
    assert not any("Latin letters" in p for p in writer.validate(s, lp, cfg["writing"]))
    assert s["lines"][0]["text"] == "मेरा सीईओ बोला एआई से क्यू3 में 50 हज़ार और 2 हज़ार बचेंगे भाई"
    assert s["lines"][0]["caption"] == line["caption"]  # the screen keeps the Roman words


def test_only_known_short_forms_become_letter_names(cfg):
    """an all-caps English word (NO, WAIT) is not an acronym: spelling it out letter by letter is wrong, so it still
    gets a redraft; money suffixes are spoken (10L -> लाख, 5Cr -> करोड़); 2k25 is not touched"""
    fix = writer.devanagari_leftovers
    assert fix("NO यार WAIT करो") == "NO यार WAIT करो"
    assert fix("10L की गाड़ी 5Cr का घर 3M views") == "10 लाख की गाड़ी 5 करोड़ का घर 3 मिलियन views"
    assert fix("2k25 में 5G और EMI") == "2k25 में 5जी और ईएमआई"
    lp = languages.profile(cfg, "hi")
    s = {"title": "t", "lines": [{"text": "NO यार मैं ही बॉस हूँ और टीम भी मैं ही हूँ", "caption": "NO yaar main hi boss hoon aur team bhi main hi hoon"}] * 5}
    assert any("Latin letters ['NO']" in p for p in writer.validate(s, lp, cfg["writing"]))


def test_hindi_scripts_get_their_own_word_cap(cfg):
    """Hindi is read slower: two 12-04 Hindi videos ran 36-39 s on the shared 80-word cap (video max 36 s)."""
    hi, en = (writer.word_rules(cfg, languages.profile(cfg, c)) for c in ("hi", "en"))
    assert en["max_words"] == cfg["writing"]["max_words"]
    assert cfg["writing"]["min_words"] < hi["max_words"] == cfg["languages"]["hi"]["max_words"] < en["max_words"]
    script = {"lines": [{"text": " ".join(["शब्द"] * 15), "caption": " ".join(["shabd"] * 15)} for _ in range(5)]}
    assert any("75 spoken words" in p for p in writer.validate(script, languages.profile(cfg, "hi"), hi))

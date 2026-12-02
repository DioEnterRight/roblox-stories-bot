import pytest

from pipeline import languages, writer


@pytest.mark.parametrize("code", ["en", "hi"])
def test_bank_scripts_are_valid(cfg, code):
    lp = languages.profile(cfg, code)
    for s in writer.bank(lp):
        problems = writer.validate(s, lp, cfg["writing"])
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
    assert s["lines"][0]["caption"] == line["caption"]   # the screen keeps the Roman words

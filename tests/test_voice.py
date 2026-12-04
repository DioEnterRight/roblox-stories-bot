import json
import shutil

import pytest
import soundfile as sf

from pipeline import voice


def test_align_words_spreads_unmatched_numbers():
    words = ["I", "woke", "at", "5:00", "today."]
    marks = [(0.0, 0.1, "I"), (0.12, 0.4, "woke"), (0.42, 0.5, "at"), (0.52, 0.7, "five"), (0.72, 0.9, "o'clock"), (0.95, 1.3, "today")]
    spans = voice.align_words(words, marks, 1.4)
    assert len(spans) == 5
    assert all(a <= b for a, b in spans)
    assert all(spans[i][0] <= spans[i + 1][0] for i in range(4))


def test_caption_words_one_to_one_and_spread():
    spoken = [("मैं", 0.0, 0.2), ("CEO", 0.2, 0.5), ("हूँ", 0.5, 0.7)]
    assert [w for w, _, _ in voice.caption_words("main CEO hoon", spoken)] == ["main", "CEO", "hoon"]
    spread = voice.caption_words("main to CEO hoon", spoken)
    assert len(spread) == 4 and spread[0][1] == 0.0 and spread[-1][2] <= 0.7


def test_hindi_phonemes_stop_on_language_switch():
    """A '(en)' switch means English words reached the Hindi voice: stop instead of mispronouncing them."""
    import pytest

    class Tok:
        def __init__(self, out):
            self.out = out

        def phonemize(self, text, lang):
            return self.out

    class K:
        def __init__(self, out):
            self.tokenizer = Tok(out)

    assert voice._phonemes(K("mɛ̃ bˈɒs hũ"), "मैं बॉस हूँ", "hi") == "mɛ̃ bˈɒs hũ"
    with pytest.raises(RuntimeError):
        voice._phonemes(K("mɛ̃ (en)bˈɒs(hi) hũ"), "मैं boss हूँ", "hi")


def test_clock_times_are_spoken_not_read_as_digits():
    """'6:00' was read as 'six zero zero' / 'छह शून्य शून्य'. The caption keeps 6:00; the voice gets words."""
    hi = voice.speakable
    assert hi("मैं सुबह 6:00 बजे उठता हूँ", "hi") == "मैं सुबह 6 बजे उठता हूँ"
    assert hi("6 : 00 पर", "hi") == "6 बजे पर"
    assert hi("4:30 बजे", "hi") == "साढ़े 4 बजे"
    assert hi("1:30", "hi") == "डेढ़ बजे" and hi("2:30", "hi") == "ढाई बजे"
    assert hi("6:15", "hi") == "सवा 6 बजे" and hi("12:45", "hi") == "पौने 1 बजे"
    assert hi("18:20 बजे", "hi") == "6 बजकर 20 मिनट"
    assert hi("I wake up at 6:00", "en") == "I wake up at 6 o'clock"
    assert hi("at 5:00 am", "en") == "at 5 am"
    assert hi("6:30 and 6:05", "en") == "6 30 and 6 oh 5"
    assert hi("score 99:99", "hi") == "score 99:99"


def _words():
    lines = [
        {
            "id": "l1",
            "speaker": "NARRATOR",
            "text": "a b",
            "start": 0.12,
            "end": 1.0,
            "words": [{"w": "a", "s": 0.12, "e": 0.5}, {"w": "b", "s": 0.6, "e": 1.0}],
        },
        {"id": "l2", "speaker": "NARRATOR", "text": "c", "start": 1.2, "end": 2.2, "words": [{"w": "c", "s": 1.2, "e": 2.2}]},
    ]
    return {"duration": 2.4, "lines": lines, "words": [w for l in lines for w in l["words"]]}


def test_scale_words_keeps_every_word_in_step_with_the_faster_voice():
    w = voice.scale_words(_words(), 1.1)
    assert w["duration"] == round(2.4 / 1.1, 3) and w["lines"][1]["words"][0]["e"] == round(2.2 / 1.1, 3)
    assert w["words"] == [x for l in w["lines"] for x in l["words"]] and len(w["words"]) == 3
    assert w["lines"][0]["start"] == round(0.12 / 1.1, 3) and w["lines"][0]["text"] == "a b"
    assert _words()["duration"] == 2.4  # the original is untouched


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="needs ffmpeg")
def test_speed_up_shortens_the_voice_file_and_its_timings(tmp_path):
    t = [i / 48000 for i in range(int(2.4 * 48000))]
    sf.write(tmp_path / "voice.wav", [0.3 * ((x * 220) % 1 - 0.5) for x in t], 48000)
    w = voice.speed_up(tmp_path, _words(), 1.1)
    assert abs(sf.info(str(tmp_path / "voice.wav")).duration - 2.4 / 1.1) < 0.03
    assert w["duration"] == round(sf.info(str(tmp_path / "voice.wav")).duration, 3)
    assert json.loads((tmp_path / "words.json").read_text(encoding="utf-8")) == w
    assert not (tmp_path / "voice_fast.wav").exists()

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

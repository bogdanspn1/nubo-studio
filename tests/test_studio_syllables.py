"""Synthetic, offline tests for editable Studio syllable timings."""

import json
import re
import unittest

try:
    import numpy as np
except ImportError:  # NumPy belongs to the optional transcription worker.
    np = None

from studio_syllables import align


def word(text, start, end, confidence=.95):
    return dict(word=text, start=start / 1000, end=end / 1000, probability=confidence)


def signal(ms, *blocks):
    """Deterministic nonperiodic noise with a specified amplitude envelope."""
    rng = np.random.default_rng(42)
    samples = np.zeros(ms * 16, dtype=np.float32)
    for start, end, level in blocks:
        samples[start * 16:end * 16] = level * rng.choice([-1, 1], (end - start) * 16)
    return samples


@unittest.skipIf(np is None, "Requires the local transcription environment")
class TestStudioSyllables(unittest.TestCase):
    def check_result(self, result, duration):
        self.assertEqual(set(result), {"text", "marks", "ends", "uncertain"})
        self.assertEqual(json.loads(json.dumps(result, allow_nan=False)), result)
        # Studio's parseText(..., "part") splits on whitespace and vertical bars.
        units = re.findall(r"[^\s|]+", result["text"])
        starts, ends = result["marks"], result["ends"]
        self.assertEqual(len(units), len(starts))
        self.assertEqual(len(starts), len(ends))
        for start, end, limit in zip(starts, ends, starts[1:] + [duration]):
            self.assertIs(type(start), int)
            self.assertIs(type(end), int)
            self.assertTrue(0 <= start < end <= limit)
        flagged = result["uncertain"]
        self.assertEqual(flagged, sorted(set(flagged)))
        self.assertTrue(all(type(i) is int and 0 <= i < len(units) for i in flagged))

    def test_empty_silent_or_unusable(self):
        empty = dict(text="", marks=[], ends=[], uncertain=[])
        records = [word("тест", 0, 300)]
        bad = [None, {}, word(" ", 5, 90), word("!", 10, 20), word("[шум]", 90, 100),
               word("<|endoftext|>", 95, 115), word("nan", 0, 100, float("nan")),
               word("bad", 150, 90), word("∞", 0, 5), word("late", 350, 450),
               {"start": float("inf"), "end": .29, "word": "inf"}]
        for samples in (None, [], signal(300), np.full(4800, np.nan), np.ones((4800, 2))):
            self.assertEqual(align(records, samples, 300), empty)
        audio = signal(300, (0, 300, .5))
        self.assertEqual(align([], audio, 300), empty)
        self.assertEqual(align(bad, audio, 300), empty)
        self.assertEqual(align(records, audio, 0), empty)

    def test_attacks_move_marks_and_gaps_stop_highlighting(self):
        records = [word(" молоко,", 0, 2000)]
        first = signal(2000, (100, 345, .8), (735, 1030, .5), (1510, 1840, .7))
        second = signal(2000, (100, 940, .8), (1010, 1220, .5), (1260, 1830, .7))
        for samples, actual in [(first, [100, 735, 1510]), (second, [100, 1010, 1260])]:
            result = align(records, samples, 2000)
            self.check_result(result, 2000)
            self.assertEqual(result["text"], "мо|ло|ко,")
            self.assertEqual(result["uncertain"], [])
            for estimate, onset in zip(result["marks"], actual):
                self.assertAlmostEqual(estimate, onset, delta=25)
        for estimate, release in zip(align(records, first, 2000)["ends"], [345, 1030, 1840]):
            self.assertAlmostEqual(estimate, release, delta=20)

    def test_stretched_vowel_then_dip_without_silence(self):
        audio = signal(1900, (0, 1350, .7), (1350, 1430, .09), (1430, 1900, .6))
        result = align([word(" Робот!", 0, 1900)], audio, 1900)
        self.check_result(result, 1900)
        self.assertEqual(result["text"], "Ро|бот!")
        self.assertAlmostEqual(result["marks"][1], 1430, delta=30)
        self.assertEqual(result["ends"], [result["marks"][1], 1900])

    def test_uncertain_flags_for_missing_landmarks_or_weak_words(self):
        audio = signal(2000, (0, 1200, .5))
        audio[10] = np.nan
        original = audio.copy()
        result = align([word("Точка", 0, 600), word("теста", 600, 1200, .2),
                        word("три", 1300, 2000)], audio, 2000)
        self.check_result(result, 2000)
        self.assertEqual(result["uncertain"], [1, 2, 3, 4])
        np.testing.assert_equal(audio, original)

    def test_joined_short_words_and_punctuation(self):
        records = [word(" в", 0, 0), word(" доме", 0, 810), word(",", 810, 810),
                   word("тест .", 860, 1190), word("Файл", 1220, 1600),
                   word(" ааа", 2400, 2850)]
        audio = signal(2900, (0, 1800, .5), (2400, 2850, .6))
        result = align(records, audio, 2900)
        self.check_result(result, 2900)
        self.assertEqual(result["text"], "в до|ме, тест.\nФайл\nааа")
        self.assertLess(result["marks"][1], 810 // 3)
        self.assertEqual(result["uncertain"], [0, 1, 2])

    def test_overlaps_repeats_clipped_edges_and_literal_bar(self):
        records = [word(" Тест", -30, 610), word(" Тест", 0, 620),
                   word(" Тест", 500, 980), word("два", 930, 1100),
                   word("т|ри", 1100, 1600), word(" stale", 0, 100)]
        result = align(records, signal(1327, (0, 1327, .4)), 1327)
        self.check_result(result, 1327)
        self.assertEqual(result["text"], "Тест Тест два три")
        self.assertEqual(result["marks"][0], 0)
        self.assertEqual(result["ends"][-1], 1327)
        self.assertEqual(result["uncertain"], [0, 1, 3])

    def test_foreign_words_grouped_by_pauses_and_screen_width(self):
        words = ["system", "test", "message", "from", "the", "control", "panel", "is", "ready"]
        records = [word(text, i * 350, (i + 1) * 350) for i, text in enumerate(words)]
        records.extend([word("[noise]", 3200, 3950), word("final check", 4100, 5200)])
        result = align(records, signal(5200, (0, 5200, .6)), 5200, language="en")
        self.check_result(result, 5200)
        self.assertEqual(result["text"].split(), words + ["final", "check"])
        lines = result["text"].splitlines()
        self.assertGreaterEqual(len(lines), 3)
        self.assertTrue(all(len(line) <= 37 for line in lines))
        self.assertEqual(lines[-1], "final check")
        self.assertEqual(result["uncertain"], [9, 10])

    def test_low_background_does_not_extend_the_last_syllable(self):
        audio = signal(4000, (500, 1000, .42), (1000, 2100, .021), (2100, 2600, .42))
        result = align([word("тест", 480, 2000), word("два", 2100, 2600)], audio, 4000)
        self.assertTrue(980 <= result["ends"][0] <= 1040)
        self.assertGreater(result["marks"][1] - result["ends"][0], 950)

    def test_spelling_and_no_invented_text(self):
        records = [word(" «Майка", 0, 500), word(" пальто", 500, 1100),
                   word(" окно»", 1100, 1800), word("!", 1800, 1800)]
        result = align(records, signal(1800, (0, 1800, .5)), 1800, "ru-RU")
        self.check_result(result, 1800)
        self.assertEqual(result["text"], "«Май|ка паль|то о|кно»!")

    def test_short_and_inconsistent_timestamps_remain_editable(self):
        rng = np.random.default_rng(817)
        audio = signal(3993, (0, 1450, .7), (1550, 1630, .2), (1760, 3993, .6))
        for _ in range(20):
            records = []
            for i in range(40):
                start = int(i * 100 + rng.integers(-180, 180))
                end = int(start + rng.integers(0, 450))
                records.append(word((" проверка", " шаг", "на", " и")[i % 4], start, end))
            result = align(records, audio, 3993)
            self.assertTrue(result["text"])
            self.check_result(result, 3993)


if __name__ == "__main__":
    unittest.main()

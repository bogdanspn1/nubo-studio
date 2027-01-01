"""Offline transcription contracts, no model weights or voice recording required."""
from __future__ import annotations

from importlib.util import find_spec
from types import SimpleNamespace as Item
from unittest import TestCase, skipUnless
from unittest.mock import patch
import json
import studio_recognition as rec
import studio_separator as sep


def example():
    return Item(text="Точка отсчёта.", words=[
        Item(word=" Точка", probability=.98, start=.1, end=.6),
        Item(word=" отсчёта.", probability=.94, start=.75, end=1.45),
    ], no_speech_prob=.01, avg_logprob=-.1, compression_ratio=1.2)


class WordFilter(TestCase):
    def test_clock_and_confidence(self):
        segment = example()
        out = rec._words([segment], 7., 1.35, lambda: False)
        self.assertEqual([w["word"] for w in out], ["Точка", "отсчёта."])
        self.assertAlmostEqual(out[0]["start"], 7.1)
        self.assertAlmostEqual(out[1]["end"], 8.35)
        segment.no_speech_prob = .97
        self.assertEqual(rec._words([segment], 0., 1.5, lambda: False), [])

    def test_retains_real_repeats_and_stops(self):
        self.assertEqual(len(rec._words([example(), example()], 0., 2., lambda: False)), 4)
        with self.assertRaises(sep.Stopped):
            rec._words([example()], 0., 2., lambda: True)

    def test_language_selection_is_bounded(self):
        with self.assertRaises(ValueError):
            rec.recognize([], "not-a-language", lambda *a:None, lambda:False)


@skipUnless(find_spec("numpy"), "Optional Studio dependency")
class TimeBase(TestCase):
    def test_no_tokens_created_for_silence(self):
        import numpy as np
        with patch.object(rec, "_acquire") as acquire:
            with self.assertRaises(rec.EmptyVoice):
                rec.recognize(np.zeros(16000), "ru", lambda *a: None, lambda: False)
            acquire.assert_not_called()

    def test_cut_on_pause_and_keep_syllable_clock(self):
        import numpy as np
        signal = np.zeros(16 * rec.RATE, dtype=np.float32)
        signal[rec.RATE:3*rec.RATE] = .3
        signal[12*rec.RATE:14*rec.RATE] = .3
        spans = rec._windows(signal)
        self.assertEqual(len(spans), 2)
        self.assertGreater(spans[0][0], 0)
        progress = []
        with patch.object(rec, "_acquire") as load, patch.object(rec, "_idle"):
            model = load.return_value
            model.transcribe.side_effect = lambda *a, **k: ([example()], Item(language="ru",language_probability=.99))
            answer = rec.recognize(signal, "auto", lambda p,s:progress.append(p), lambda:False)
        self.assertEqual(answer["word_count"], 4)
        self.assertIn("|", answer["text"])
        self.assertEqual(answer["language"], "ru")
        self.assertEqual(model.transcribe.call_count, 2)
        self.assertEqual(model.transcribe.call_args.kwargs["language"], "ru")
        self.assertTrue(model.transcribe.call_args.kwargs["word_timestamps"])
        self.assertGreater(max(answer["marks"]), 11000)
        self.assertTrue(any(b-a > 8000 for a,b in zip(answer["ends"],answer["marks"][1:])))
        self.assertEqual(progress, sorted(progress))
        json.dumps(answer)

    def test_maximum_recording_and_no_window_overlap(self):
        import numpy as np
        n = 600 * rec.RATE
        windows = rec._windows(np.full(n,.03,dtype=np.float32))
        self.assertEqual(windows[0][0],0)
        self.assertEqual(windows[-1][1],n)
        self.assertTrue(all(0 < b-a <= 30*rec.RATE for a,b in windows))
        self.assertTrue(all(b==c for (_,b),(c,_) in zip(windows,windows[1:])))

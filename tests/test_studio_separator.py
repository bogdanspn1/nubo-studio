"""No external model or recorded audio required for these tests."""
import io
import importlib.util
import unittest
import wave
from unittest.mock import patch

import studio_separator as sep


def pcm(raw):
    dst = io.BytesIO()
    with wave.open(dst, "wb") as writer:
        writer.setnchannels(2)
        writer.setsampwidth(2)
        writer.setframerate(44100)
        writer.writeframes(raw)
    return dst.getvalue()


class TestStudioAudio(unittest.TestCase):
    def test_validation_and_early_cancellation(self):
        wav = pcm(bytes(123 * 4))
        self.assertEqual(sep.frames(wav[:44], len(wav)), 123)
        for size in (len(wav) - 1, 44, sep.MAX_WAV + 4, len(wav) + 4):
            with self.assertRaises(ValueError):
                sep.frames(wav[:44], size)
        with self.assertRaises(ValueError):
            sep.frames(wav[:24] + (48000).to_bytes(4, "little") + wav[28:44], len(wav))
        with self.assertRaises(sep.Stopped):
            sep.instrumental(wav, "", lambda _: None, lambda: True)

    @unittest.skipUnless(importlib.util.find_spec("numpy"), "Optional Studio dependency")
    def test_chunk_boundaries_and_stereo(self):
        import numpy as np
        rng = np.random.default_rng(27)
        samples = rng.integers(-5000, 5000, (sep.STRIDE * 2 + sep.OVERLAP + 109, 2), dtype=np.int16)
        data = pcm(samples.tobytes())
        def identity(names, inputs):
            self.assertEqual(names, ["output"])
            self.assertEqual(inputs["input"].shape, (1, 4, 3072, 256))
            return [inputs["input"] / 1.022]
        changes = []
        with patch.object(sep, "get_model") as model:
            model.return_value.run.side_effect = identity
            result = sep.instrumental(data, "", changes.append, lambda: False)
            self.assertEqual(model.return_value.run.call_count, 3)
        self.assertEqual(result[:44], data[:44])
        self.assertEqual(len(data), len(result))
        self.assertEqual(changes, sorted(changes))
        rendered = np.frombuffer(result, "<i2", offset=44).reshape(-1, 2)
        for loc in (0, sep.STRIDE, sep.STRIDE + sep.OVERLAP // 2, 2 * sep.STRIDE):
            a = samples[loc:loc + 2048].astype(float)
            b = rendered[loc:loc + 2048].astype(float)
            self.assertLess(np.linalg.norm(a-b) / np.linalg.norm(a), .13)
        with patch.object(sep, "get_model") as model:
            model.return_value.run.side_effect = identity
            with self.assertRaises(sep.Stopped):
                sep.instrumental(data, "", lambda _: None, lambda: bool(model.return_value.run.call_count))
            self.assertEqual(model.return_value.run.call_count, 1)

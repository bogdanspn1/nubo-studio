"""Synthetic silence only. This file also runs against a standalone installation."""

from dataclasses import replace
import json
from pathlib import Path
import struct
import tempfile
import unittest
import wave

if __name__ != "__main__":
    from sdk.python import nubo_studio as sdk
else:
    import nubo_studio as sdk


class PlayerSDK(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.audio = self.root / "input.wav"
        with wave.open(str(self.audio), "wb") as out:
            out.setparams((2, 2, 48000, 0, "NONE", ""))
            out.writeframes(bytes(384000))
        self.path = self.root / "out.nbo"
        self.params = {
            "audio": self.audio, "duration_ms": 2000, "title": "Тест",
            "lines": [{"from": 0, "to": 2, "start_ms": 10, "end_ms": 500},
                      {"from": 2, "to": 3, "start_ms": 700, "end_ms": 900, "voice": 2}],
            "syllables": [{"text": "A", "start_ms": 10, "end_ms": 100},
                          {"text": "B", "start_ms": 200, "end_ms": 500},
                          {"text": "C", "start_ms": 700, "end_ms": 900}],
        }

    def test_playback(self):
        self.assertEqual(sdk.write(self.path, **self.params), self.path)
        project = sdk.read(self.path, require_complete=True)
        self.assertEqual(project.title, "Тест")
        self.assertEqual([(x.text, x.voice) for x in sdk.iter_cues(project)],
                         [("A", None), ("B", None), ("C", 2)])
        self.assertEqual(sdk.at(project, 10).progress, 0)
        self.assertEqual(sdk.at(project, 55).progress, 0.5)
        self.assertEqual(sdk.at(project, 100).line["text"], "AB")
        self.assertIsNone(sdk.at(project, 100).syllable)
        self.assertEqual(sdk.at(project, 700).syllable_index, 2)
        for pos in (-1, 0, 500, 699, 900, 2001):
            self.assertIsNone(sdk.at(project, pos).line)
        with self.assertRaises(TypeError):
            sdk.at(project, True)
        raw = self.path.read_bytes()
        length, = struct.unpack_from("<I", raw, 8)
        manifest = json.loads(raw[12:12 + length])
        self.assertEqual(manifest["editor"]["text"], "A|B\nC")
        self.assertEqual(manifest["editor"]["ends"], [100, 500, 900])
        self.assertNotIn(b"input.wav", raw)

    def test_media_and_bounds(self):
        cover = self.root / "image.png"
        cover.write_bytes(b"\x89PNG\r\n\x1a\n" + bytes(20))
        clip = self.root / "video.webm"
        clip.write_bytes(b"\x1aE\xdf\xa3" + bytes(20))
        sdk.write(self.path, cover=cover, clip=clip, **self.params)
        p = sdk.read(self.path)
        self.assertGreater(len(list(sdk.iter_media(self.path, p.audio))), 1)
        for asset, original in [(p.audio, self.audio), (p.cover, cover), (p.clip, clip)]:
            output = self.root / ("out" + asset.ext)
            sdk.extract(self.path, asset, output)
            self.assertEqual(output.read_bytes(), original.read_bytes())
            with self.assertRaises(FileExistsError):
                sdk.extract(self.path, asset, output)
        with self.assertRaises(sdk.NBOError):
            list(sdk.iter_media(self.path, replace(p.audio, offset=0)))
        with self.assertRaises(ValueError):
            sdk.extract(self.path, p.audio, self.path, overwrite=True)

    def test_draft_and_validation(self):
        sdk.write(self.path, audio=self.audio, duration_ms=2000)
        self.assertFalse(sdk.read(self.path).complete)
        with self.assertRaises(sdk.NBOError):
            sdk.read(self.path, require_complete=True)
        with self.assertRaises(FileExistsError):
            sdk.write(self.path, **self.params)
        saved = self.path.read_bytes()
        self.audio.write_bytes(b"wrong header" * 100)
        with self.assertRaises(sdk.NBOError):
            sdk.write(self.path, overwrite=True, **self.params)
        self.assertEqual(self.path.read_bytes(), saved)
        self.path.write_bytes(saved[:-1])
        with self.assertRaises(sdk.NBOError):
            sdk.read(self.path)


if __name__ == "__main__":
    unittest.main()

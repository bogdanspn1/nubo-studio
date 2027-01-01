"""Local NUBO Studio tests. Fixtures are generated text and silent PCM only."""

import io
import json
import struct
import tempfile
import unittest
import wave
from pathlib import Path

import nbo_reader as nbo


def silent_wave():
    out = io.BytesIO()
    with wave.open(out, "wb") as file:
        file.setparams((1, 1, 8000, 0, "NONE", ""))
        file.writeframes(b"\x80" * 16000)
    return out.getvalue()


AUDIO = silent_wave()
# Minimal container markers for testing offset and MIME handling, not decoding.
COVER = b"\x89PNG\r\n\x1a\n" + b"\x00" * 20
CLIP = b"\x00\x00\x00\x18ftypisom" + b"\x00" * 12


def metadata(extras=False):
    data = {
        "format": "nubo-karaoke", "version": 1, "duration_ms": 2000,
        "artist": "   Проверка  ", "title": "Тест", "complete": True,
        "audio": {"type": "audio/wav", "name": "private.wav", "bytes": len(AUDIO)},
        "editor": {"mode": "part", "text": "Раз два\nСле|дом", "marks": [0, 300, 850, 1400]},
        "lines": [
            {"from": 0, "to": 2, "start_ms": 0, "end_ms": 850, "text": "Раз два"},
            {"from": 2, "to": 4, "start_ms": 850, "end_ms": 2000, "text": "Следом"},
        ],
        "syllables": [
            {"start_ms": 0, "end_ms": 300, "text": "Раз ", "newline": True},
            {"start_ms": 300, "end_ms": 850, "text": "два", "newline": False},
            {"start_ms": 850, "end_ms": 1400, "text": "Сле", "newline": True},
            {"start_ms": 1400, "end_ms": 2000, "text": "дом", "newline": False},
        ],
    }
    if extras:
        data["vocal_reduce"] = 0.68
        data["cover"] = {"type": "image/png", "name": "private.png", "bytes": len(COVER)}
        data["clip"] = {"type": "video/mp4", "name": "private.mp4", "bytes": len(CLIP)}
        data["lines"][0]["voice"] = 1
        data["lines"][1]["voice"] = 2
    return data


def build(data, media=AUDIO):
    raw = json.dumps(data, ensure_ascii=False).encode("utf-8")
    return struct.pack("<4sII", b"NUBO", 1, len(raw)) + raw + media


class StudioReader(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.src = self.root / "project.nbo"

    def test_assets_and_metadata_are_isolated(self):
        data = metadata(extras=True)
        data["lines"][0]["secret"] = "private"
        data["syllables"][2]["path"] = "private"
        self.src.write_bytes(build(data, AUDIO + COVER + CLIP))
        p = nbo.read(self.src, require_complete=True)
        self.assertEqual(p.artist, "Проверка")
        self.assertEqual(p.vocal_reduce, 0.68)
        for name, part, expected in (("audio", p.audio, AUDIO), ("cover", p.cover, COVER), ("clip", p.clip, CLIP)):
            out = self.root / "cache" / (name + part.ext)
            self.assertEqual(nbo.extract(self.src, part, out).read_bytes(), expected)
        self.assertEqual([line["voice"] for line in p.lines], [1, 2])
        self.assertNotIn("private", json.dumps([p.meta(), p.lines, p.syllables]))
        self.assertNotIn("editor", p.meta())
        self.assertNotIn("syllables", p.meta())

    def test_editor_syllable_pause_and_review_indices(self):
        data = metadata()
        data["editor"].update(ends=[210, 620, 1300, 1920], uncertain=[1, 3])
        for i, end in enumerate(data["editor"]["ends"]):
            data["syllables"][i]["end_ms"] = end
        data["lines"][0]["end_ms"] = 620
        data["lines"][1]["end_ms"] = 1920
        self.src.write_bytes(build(data))
        parts = nbo.read(self.src, require_complete=True).syllables
        self.assertEqual(parts[2]["start_ms"] - parts[1]["end_ms"], 230)
        for key, value in (("ends", [301, 620, 1300, 1920]), ("ends", [210]),
                           ("uncertain", [4]), ("uncertain", [True])):
            altered = {**data, "editor": {**data["editor"], key: value}}
            self.src.write_bytes(build(altered))
            with self.assertRaises(nbo.NBOError):
                nbo.read(self.src)

    def test_legacy_and_draft(self):
        path = self.src.with_suffix(".nubo")
        data = metadata()
        path.write_bytes(build(data))
        p = nbo.read(path)
        self.assertEqual(p.syllables, data["syllables"])
        self.assertEqual(p.lines, data["lines"])
        self.assertEqual(p.vocal_reduce, 0)
        self.assertIsNone(p.cover)
        self.assertIsNone(p.clip)
        data.update(complete=False, lines=[], syllables=[])
        data["editor"]["marks"] = []
        path.write_bytes(build(data))
        self.assertFalse(nbo.read(path).complete)
        with self.assertRaises(nbo.NBOError):
            nbo.read(path, require_complete=True)

    def test_reject_unsafe_or_truncated_payloads(self):
        good = build(metadata())
        bad = [good[:4], good[:-1], good + b"trailing", b"JPEG" + good[4:],
               good[:4] + struct.pack("<I", 2) + good[8:],
               good[:8] + struct.pack("<I", nbo.MAX_JSON + 1) + good[12:],
               good[:12] + b"\xff" + good[13:],
               build(metadata(), b"<svg>" + AUDIO[5:]),
               build(metadata(True), AUDIO + COVER + b"X" * len(CLIP))]
        for i, data in enumerate(bad):
            with self.subTest(i=i), self.assertRaises(nbo.NBOError):
                self.src.write_bytes(data)
                nbo.read(self.src)

    def test_invalid_timing_and_types(self):
        cases = [
            ("lines.0.from", -1), ("lines.0.to", 5), ("lines.0.voice", 3), ("lines.0.start_ms", False),
            ("lines.0.end_ms", 2001), ("lines.0.text", "Нет"), ("syllables.1.start_ms", 299),
            ("syllables.2.end_ms", 850), ("syllables.2.text", "bad"), ("syllables.2.text", []),
            ("duration_ms", 0), ("vocal_reduce", 2), ("vocal_reduce", float("nan")),
            ("vocal_reduce", True), ("audio.type", "text/html"), ("audio.bytes", -1),
            ("editor.marks.2", 0), ("editor.text", "abc"), ("editor.mode", "other"),
            ("cover.type", "image/svg+xml"), ("clip.bytes", nbo.MAX_CLIP + 1),
        ]
        for key, value in cases:
            data = metadata(True)
            parts = [int(x) if x.isdecimal() else x for x in key.split(".")]
            cursor = data
            for part in parts[:-1]:
                cursor = cursor[part]
            cursor[parts[-1]] = value
            with self.subTest(key=key, value=value), self.assertRaises(nbo.NBOError):
                self.src.write_bytes(build(data, AUDIO + COVER + CLIP))
                nbo.read(self.src)

    def test_interrupted_copy_keeps_last_good_cache(self):
        self.src.write_bytes(build(metadata()))
        asset = nbo.read(self.src).audio
        out = self.root / "cache.wav"
        out.write_bytes(b"old")
        self.src.write_bytes(b"")
        with self.assertRaises(nbo.NBOError):
            nbo.extract(self.src, asset, out)
        self.assertEqual(out.read_bytes(), b"old")
        self.assertFalse(list(self.root.glob(".nbo-*")))


if __name__ == "__main__":
    unittest.main()

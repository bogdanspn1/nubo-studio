"""Check open KFNB output against synthetic audio and expected plain bytes."""

import io
import json
from pathlib import Path
import struct
import tempfile
import unittest
from unittest.mock import patch
import wave

import kfn_writer as writer


def silent_wav():
    stream = io.BytesIO()
    with wave.open(stream, "wb") as audio:
        audio.setparams((2, 2, 44100, 0, "NONE", ""))
        audio.writeframes(bytes(44100 * 2 * 4))
    return stream.getvalue()


WAV = silent_wav()
# Synthetic Layer III frames, used only to test byte-for-byte packaging.
MP3 = (b"\xff\xfb\x90\x64" + bytes(413)) * 80


def timing(*rows):
    lines, syllables = [], []
    for row in rows:
        first = len(syllables)
        for i, (start, end, text) in enumerate(row):
            syllables.append(dict(start_ms=start, end_ms=end, text=text, newline=i == 0))
        lines.append({"from": first, "to": len(syllables), "start_ms": row[0][0],
                      "end_ms": row[-1][1], "text": "".join(part[2] for part in row)})
    return dict(duration_ms=2000, lines=lines, syllables=syllables)


def project(lyrics, audio=WAV, mime="audio/wav", **extra):
    meta = {
        "format": "nubo-karaoke", "version": 1, "artist": "Испытатель", "title": "Датчик № 2",
        "audio": {"type": mime, "bytes": len(audio), "name": "private-source.wav"},
        "release_date": "2026-06", **lyrics, **extra,
    }
    raw = json.dumps(meta, ensure_ascii=False).encode()
    return struct.pack("<4sII", b"NUBO", 1, len(raw)) + raw + audio


class KfnWriterTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.src = self.root / "private-name.nbo"
        self.wav = self.root / "private-track.WAV"
        self.wav.write_bytes(WAV)
        self.dst = self.root / "export" / "track.kfn"

    def test_project_russian_duet_pauses_and_date(self):
        data = timing([(120, 240, "Про"), (360, 500, "вер"), (500, 720, "ка "), (810, 930, "раз.")],
                      [(1300, 1540, "Тест "), (1540, 1850, "два!")])
        for i, line in enumerate(data["lines"]):
            line["voice"] = i + 1
        png = b"\x89PNG\r\n\x1a\nprivate-image"
        clip = b"\x1aE\xdf\xa3private-video"
        original = project(data, cover={"type": "image/png", "bytes": len(png)},
                           clip={"type": "video/webm", "bytes": len(clip)}) + png + clip
        self.src.write_bytes(original)
        self.assertEqual(writer.export_nbo(self.src, self.dst), self.dst)
        self.assertEqual(self.src.read_bytes(), original)
        raw = self.dst.read_bytes()
        self.assertTrue(raw.startswith(b"KFNB"))
        self.assertNotIn(b"private-", raw)
        self.assertTrue(raw.endswith(WAV))
        self.assertIn("Title=Датчик № 2\r\n".encode(), raw)
        self.assertIn(b"ReleaseDate=2026-06\r\nYear=2026\r\n", raw)
        self.assertIn("Text0=1|Про/_/вер/ка _/раз./_\r\n".encode(), raw)
        self.assertIn("Text1=2|Тест два!\r\n".encode(), raw)
        self.assertIn(b"Sync0=12,24,36,50,72,81,93,130,154,185\r\n", raw)
        self.assertNotIn(b"editor", raw)

    def test_audio_only_contains_one_unencrypted_entry(self):
        self.wav.write_bytes(WAV)
        writer.export_audio(self.wav, self.dst, artist="A", title="B", release_date="2026")
        prefix = b"KFNB"
        for key, value in [(b"TITL", b"B"), (b"ARTS", b"A"), (b"DATE", b"2026"),
                           (b"SORC", b"1,0,audio.wav")]:
            prefix += key + struct.pack("<BI", 2, len(value)) + value
        prefix += b"ENDH" + struct.pack("<BIII", 1, 0, 1, 9) + b"audio.wav"
        prefix += struct.pack("<5I", 2, len(WAV), 0, len(WAV), 0)
        self.assertEqual(self.dst.read_bytes(), prefix + WAV)

    def test_mp3_rounding_and_character_escaping(self):
        src = self.root / "sample.mp3"
        src.write_bytes(MP3)
        data = timing([(125, 222, "1|A/B_"), (223, 888, "C\nNEW=1")])
        writer.export_audio(src, self.dst, title="A\nTitle=2", **data)
        raw = self.dst.read_bytes()
        self.assertIn(b"Source=1,0,audio.mp3\r\n", raw)
        self.assertIn(b"Title=A Title=2\r\n", raw)
        self.assertIn("Text0=1｜A∕B＿/C_NEW=1\r\n".encode(), raw)
        self.assertTrue(raw.endswith(b"Sync0=13,22,89\r\n" + MP3))

    def test_many_ticks_and_last_end(self):
        data = timing([(i * 20, (i + 1) * 20, "X") for i in range(65)])
        writer.export_audio(self.wav, self.dst, **data)
        raw = self.dst.read_bytes()
        self.assertIn(b"Sync0=0,2,4,6,", raw)
        self.assertTrue(raw.endswith(b",126\r\nSync1=128,130\r\n" + WAV))

    def test_dense_timing_and_invalid_inputs_keep_last_good_file(self):
        self.dst.parent.mkdir()
        self.dst.write_bytes(b"old")
        for kwargs in [timing([(0, 1, "a"), (1, 2, "b"), (2, 3, "c")]),
                       {"release_date": "2026-13"}, {"title": "a" * 151},
                       {"lines": [{}], "syllables": []}]:
            with self.subTest(kwargs=kwargs), self.assertRaises(ValueError):
                writer.export_audio(self.wav, self.dst, **kwargs)
        self.src.write_bytes(project(timing([(0, 500, "X")]), complete=False))
        with self.assertRaises(ValueError):
            writer.export_nbo(self.src, self.dst)
        with self.assertRaises(ValueError):
            writer.export_audio(self.wav, self.wav)
        self.assertEqual(self.wav.read_bytes(), WAV)
        self.wav.write_bytes(b"bad input" * 5)
        with self.assertRaises(ValueError):
            writer.export_audio(self.wav, self.dst)
        self.assertEqual(self.dst.read_bytes(), b"old")

    def test_interrupted_write_is_atomic(self):
        self.dst.parent.mkdir()
        self.dst.write_bytes(b"old")
        with patch.object(Path, "replace", side_effect=OSError), self.assertRaises(OSError):
            writer.export_audio(self.wav, self.dst)
        self.assertEqual(self.dst.read_bytes(), b"old")
        self.assertEqual(list(self.dst.parent.iterdir()), [self.dst])


if __name__ == "__main__":
    unittest.main()

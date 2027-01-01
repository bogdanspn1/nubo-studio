"""Exercise the local export endpoints using in-memory requests and generated silence."""

from email.message import Message
import io
import json
from pathlib import Path
import struct
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch
from urllib.parse import urlencode
import wave

import studio_kfn_api as api


def silent_pcm():
    result = io.BytesIO()
    with wave.open(result, "wb") as stream:
        stream.setparams((1, 2, 8000, 0, "NONE", ""))
        stream.writeframes(bytes(16000))
    return result.getvalue()


WAV = silent_pcm()
MP3 = (b"\xff\xfb\x90\x64" + bytes(413)) * 40


def project_header(audio=WAV, mime="audio/wav", complete=True):
    meta = {
        "format": "nubo-karaoke", "version": 1, "complete": complete,
        "artist": "Тест", "title": "Пример", "release_date": "2026-06",
        "audio": {"type": mime, "bytes": len(audio), "name": "example.wav"},
        "duration_ms": 1000,
        "lines": [{"from": 0, "to": 1, "start_ms": 100, "end_ms": 900}],
        "syllables": [{"text": "X", "start_ms": 100, "end_ms": 900}],
    }
    raw = json.dumps(meta).encode()
    return struct.pack("<4sII", b"NUBO", 1, len(raw)) + raw


class Request:
    def __init__(self, route, name, body, **params):
        self.path = route + "?" + urlencode({"name": name, **params})
        self.command = "POST"
        self.server = SimpleNamespace(server_address=("127.0.0.1", 8123), server_port=8123)
        self.client_address = ("127.0.0.1", 10001)
        self.connection = Mock()
        self.headers = Message()
        self.headers["Host"] = "127.0.0.1:8123"
        self.headers["Origin"] = "http://127.0.0.1:8123"
        self.headers["X-Nubo-Studio"] = "1"
        self.headers["Content-Type"] = "application/octet-stream"
        self.headers["Content-Length"] = str(len(body))
        self.rfile = io.BytesIO(body)
        self.wfile = io.BytesIO()
        self.response = {}

    def _json(self, code, result):
        self.code, self.result = code, result

    def send_response(self, code):
        self.code = code

    def send_header(self, name, value):
        self.response[name] = value

    def end_headers(self):
        pass

    def run(self):
        if not api.serve(self, self.path):
            raise AssertionError("Expected a Studio endpoint")
        return self.code


class LocalKfnAPI(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        tempdir = patch.object(tempfile, "tempdir", tmp.name)
        tempdir.start()
        self.addCleanup(tempdir.stop)
        # The editor's basic paths must work with an unmodified Python install.
        optional = patch.dict(sys.modules, {"av": None, "lameenc": None, "mutagen": None,
                                            "mutagen.id3": None})
        optional.start()
        self.addCleanup(optional.stop)

    def tearDown(self):
        self.assertEqual(list(self.root.iterdir()), [])

    def test_inspect_project_prefix_and_audio_name(self):
        req = Request(api.INSPECT, "test.nbo", project_header())
        self.assertEqual(req.run(), 200)
        self.assertEqual(req.result, {"artist": "Тест", "title": "Пример",
                                      "release_date": "2026-06", "complete": True})
        req = Request(api.INSPECT, "XX — YY.mp3", MP3)
        self.assertEqual(req.run(), 200)
        self.assertEqual(req.result, {"artist": "XX", "title": "YY",
                                      "release_date": "", "complete": False})
        self.assertEqual(Request(api.INSPECT, "test.nbo", project_header()[:-1]).run(), 422)

    def test_export_project_pcm_and_mp3_with_lyrics(self):
        for ext, audio, mime in [("nbo", WAV, "audio/wav"), ("nubo", MP3, "audio/mpeg")]:
            with self.subTest(ext=ext):
                req = Request(api.EXPORT, "test." + ext, project_header(audio, mime) + audio)
                self.assertEqual(req.run(), 200)
                data = req.wfile.getvalue()
                self.assertEqual(req.response["Content-Length"], str(len(data)))
                self.assertIn('filename="track.kfn"', req.response["Content-Disposition"])
                self.assertTrue(data.startswith(b"KFNB"))
                self.assertIn("Artist=Тест\r\nTitle=Пример\r\n".encode(), data)
                self.assertTrue(data.endswith(b"Text0=X\r\nSync0=10,90\r\n" + audio))
                self.assertNotIn(b"example.wav", data)

    def test_export_audio_streams_large_payload_without_lyrics(self):
        body = MP3 * 40
        req = Request(api.EXPORT, "test.mp3", body, artist="A", title="Track", release_date="2026")
        self.assertEqual(req.run(), 200)
        result = req.wfile.getvalue()
        self.assertTrue(result.startswith(b"KFNB"))
        self.assertTrue(result.endswith(body))
        self.assertNotIn(b"Song.ini", result)
        self.assertIn(b"Track", result)
        self.assertIn(b"2026", result)

    def test_reject_untrusted_requests_and_paths(self):
        for field, value in [("Host", "localhost"), ("Origin", "null"), ("Sec-Fetch-Site", "cross-site"),
                             ("X-Nubo-Studio", "0"), ("Transfer-Encoding", "chunked")]:
            with self.subTest(field=field):
                req = Request(api.EXPORT, "x.wav", WAV)
                del req.headers[field]
                req.headers[field] = value
                self.assertEqual(req.run(), 403)
                self.assertEqual(req.rfile.tell(), 0)
        for name in ("../track.wav", "C:\\track.wav", "a.kfn", "a.txt"):
            for route in api.ROUTES:
                with self.subTest(name=name, route=route):
                    req = Request(route, name, WAV)
                    self.assertEqual(req.run(), 400)
                    self.assertEqual(req.rfile.tell(), 0)
        self.assertFalse(api.serve(None, "/api/studio/other"))

    def test_reject_bad_audio_drafts_and_incomplete_uploads(self):
        for name, body in [("x.wav", WAV[:64]), ("x.mp3", WAV), ("x.nbo", b"bad"),
                           ("x.nbo", project_header(complete=False) + WAV)]:
            with self.subTest(name=name):
                req = Request(api.EXPORT, name, body)
                self.assertEqual(req.run(), 422)
                self.assertNotIn(str(self.root), req.result["error"])
        for size, status in [(len(WAV) + 1, 400), (api.nbo.MAX_AUDIO + 1, 413)]:
            req = Request(api.EXPORT, "x.wav", WAV)
            req.headers.replace_header("Content-Length", str(size))
            self.assertEqual(req.run(), status)


if __name__ == "__main__":
    unittest.main()

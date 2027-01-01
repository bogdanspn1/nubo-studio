"""Exercise the running local app without a browser, models or music files."""

from http.client import HTTPConnection
from http.server import ThreadingHTTPServer
import json
import os
import threading
import unittest
from unittest.mock import patch

from server import Studio, ASSETS
from tests.test_kfn_writer import project, timing, WAV


class LocalStudio(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        env = patch.dict(os.environ, {"NUBO_LOCAL_INSTRUMENTAL": ""})
        env.start()
        cls.addClassCleanup(env.stop)
        cls.httpd = ThreadingHTTPServer(("127.0.0.1", 0), Studio)
        cls.addClassCleanup(cls.httpd.server_close)
        cls.origin = f"http://127.0.0.1:{cls.httpd.server_port}"
        thread = threading.Thread(target=cls.httpd.serve_forever, daemon=True)
        thread.start()
        cls.addClassCleanup(cls.httpd.shutdown)

    def request(self, path, body=None, **headers):
        client = HTTPConnection(*self.httpd.server_address, timeout=10)
        try:
            client.request("GET" if body is None else "POST", path, body, headers)
            r = client.getresponse()
            return r.status, r.headers, r.read()
        finally:
            client.close()

    def post(self, path, body, **headers):
        default = {"Origin": self.origin, "X-Nubo-Studio": "1",
                   "Content-Type": "application/octet-stream"}
        return self.request("/api/studio/" + path, body, **(default | headers))

    def test_page_and_assets(self):
        status, headers, html = self.request("/")
        self.assertEqual(status, 200)
        self.assertIn("frame-ancestors 'none'", headers["Content-Security-Policy"])
        self.assertIn(b"data-local-kfn", html)
        self.assertNotIn(b"data-local-stems", html)
        self.assertNotIn(b"data-local-lyrics", html)
        for route, mime in ASSETS.items():
            with self.subTest(route=route):
                code, headers, data = self.request(route + "?v=1")
                self.assertEqual(code, 200)
                self.assertEqual(headers.get_content_type(), mime)
                self.assertGreater(len(data), 0)

    def test_only_the_editor_is_served(self):
        for path in ("/server.py", "/.git/config", "/.env", "/../README.md",
                     "/%2e%2e/server.py", "/player/", "/api/studio/list"):
            self.assertEqual(self.request(path)[0], 404)
        self.assertEqual(self.request("/", Host="example.invalid")[0], 403)

    def test_only_local_editor_posts(self):
        endpoint = "inspect?name=Example.wav"
        # These requests are rejected before reading any payload. An unread
        # body can cause a TCP reset on Windows when the server closes.
        self.assertEqual(self.request("/api/studio/" + endpoint, b"")[0], 403)
        for fields in ({"Origin": "https://example.invalid"}, {"X-Nubo-Studio": ""},
                       {"Sec-Fetch-Site": "cross-site"}):
            self.assertEqual(self.post(endpoint, b"", **fields)[0], 403)
        self.assertEqual(self.post("inspect?name=..%2FExample.wav", b"")[0], 400)
        self.assertEqual(self.post("instrumental", b"")[0], 503)

    def test_local_export(self):
        data = project(timing([(250, 820, "First")], [(900, 1450, "Second")]), complete=True)
        code, _, tags = self.post("inspect?name=fixture.nbo", data)
        self.assertEqual(code, 200)
        self.assertTrue(json.loads(tags)["complete"])
        code, headers, result = self.post("kfn?name=fixture.nbo", data)
        self.assertEqual(code, 200)
        self.assertIn("attachment", headers["Content-Disposition"])
        self.assertTrue(result.startswith(b"KFNB"))
        self.assertTrue(result.endswith(WAV))
        self.assertIn(b"First", result)
        self.assertIn(b"Second", result)
        self.assertEqual(self.post("kfn?name=invalid.nbo", b"invalid")[0], 422)

"""NUBO Studio on a single computer. Run with python server.py."""

from __future__ import annotations

import argparse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import sys

import studio_kfn_api as export
import studio_separator_api as audio

PLAYER = Path(__file__).resolve().parent / "player"
ASSETS = {
    "/studio.html": "text/html",
    "/studio-editor.js": "text/javascript",
    "/studio-i18n.js": "text/javascript",
    "/studio-editor.css": "text/css",
    "/studio-stems.js": "text/javascript",
    "/vocal-filter.js": "text/javascript",
}
POLICY = (
    "default-src 'none'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
    "img-src 'self' blob: data:; media-src 'self' blob:; connect-src 'self' blob:; "
    "worker-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'"
)


class Studio(BaseHTTPRequestHandler):
    timeout = 45

    def log_message(self, format, *args):
        # Even the request URL may contain the name of a private recording.
        pass

    def end_headers(self):
        self.send_header("Content-Security-Policy", POLICY)
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
        super().end_headers()
        self._responded = True

    def _send(self, status, mime, data):
        self.send_response(status)
        self.send_header("Content-Type", mime + "; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "private, no-store")
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(data)

    def _json(self, status, obj):
        self._send(status, "application/json", json.dumps(obj, ensure_ascii=False).encode())

    def _allowed(self):
        host = f"127.0.0.1:{self.server.server_port}"
        origin = "http://" + host
        h = self.headers
        if (self.client_address[0] != "127.0.0.1"
                or h.get_all("Host") != [host]
                or h.get_all("Origin", [origin]) != [origin]
                or "Transfer-Encoding" in h or "Content-Encoding" in h
                or len(h.get_all("Content-Length", [])) > 1):
            return False
        if self.command == "POST":
            return (h.get_all("Origin") == [origin]
                    and h.get_all("X-Nubo-Studio") == ["1"]
                    and h.get_all("Sec-Fetch-Site", ["same-origin"]) == ["same-origin"])
        return True

    def _dispatch(self):
        self.close_connection = True
        if not self._allowed():
            return self._json(403, {"error": "Откройте локальный адрес из терминала."})
        route = self.path.partition("?")[0]
        if route == "/":
            route = "/studio.html"
        if route in ASSETS and self.command in ("GET", "HEAD"):
            data = (PLAYER / route[1:]).read_bytes()
            if route == "/studio.html":
                flags = " data-local-kfn" + audio.capabilities()
                data = data.replace(b'<html lang="ru">', f'<html lang="ru"{flags}>'.encode(), 1)
            return self._send(200, ASSETS[route], data)
        if self.command != "HEAD":
            if export.serve(self, self.path) or audio.serve(self, route):
                return
        self._json(404, {"error": "Не найдено."})

    def do_GET(self):
        try:
            self._dispatch()
        except (ConnectionError, TimeoutError):
            pass
        except Exception as error:
            print(f"Studio request failed ({type(error).__name__})", file=sys.stderr)
            if not getattr(self, "_responded", False):
                self._json(500, {"error": "Не удалось выполнить запрос."})

    do_HEAD = do_POST = do_GET


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", default=8765, type=int, help="Local port, or 0 to pick a free port")
    args = parser.parse_args()
    if not 0 <= args.port <= 65535:
        parser.error("Choose a port between 0 and 65535.")
    try:
        httpd = ThreadingHTTPServer(("127.0.0.1", args.port), Studio)
    except OSError:
        parser.error("Cannot listen on this port. Try python server.py --port 0")
    with httpd:
        print(f"NUBO Studio  http://127.0.0.1:{httpd.server_port}/   (Ctrl+C to stop)", flush=True)
        try:
            httpd.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()

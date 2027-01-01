"""NUBO Studio desktop entry point. No account, cloud service or persistent listener."""
from __future__ import annotations

from http.client import HTTPConnection
from http.server import ThreadingHTTPServer
import io
import locale
import os
from pathlib import Path
import sys
import threading
import wave
import webbrowser

if not getattr(sys, "frozen", False):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from server import ASSETS, Studio

VERSION = "1.0.0"
HOST = "127.0.0.1"


def smoke_test(httpd, origin):
    """Exercise the actual packaged files and export path without opening a browser."""
    import tkinter

    tkinter.Tcl().eval("info patchlevel")

    def fetch(route, body=None):
        conn = HTTPConnection(HOST, httpd.server_port, timeout=10)
        try:
            headers = {"Origin": origin, "X-Nubo-Studio": "1", "Content-Type": "application/octet-stream"}
            conn.request("GET" if body is None else "POST", route, body, headers)
            res = conn.getresponse()
            data = res.read()
            if res.status != 200 or not data:
                raise RuntimeError(f"Failed desktop check for {route} (HTTP {res.status})")
            return data
        finally:
            conn.close()

    page = fetch("/")
    if b"data-local-kfn" not in page or b"studio-editor.js" not in page:
        raise RuntimeError("Missing editor or KFN export")
    for route in ASSETS:
        fetch(route)
    with io.BytesIO() as stream:
        with wave.open(stream, "wb") as wav:
            wav.setparams((1, 2, 8000, 0, "NONE", ""))
            wav.writeframes(bytes(16000))
        sound = stream.getvalue()
    output = fetch("/api/studio/kfn?name=check.wav", sound)
    if not output.startswith(b"KFNB") or not output.endswith(sound):
        raise RuntimeError("PCM export failed")


def launch(origin):
    import tkinter as tk
    from tkinter import ttk

    root = tk.Tk()
    root.title(f"NUBO Studio {VERSION}")
    root.resizable(False, False)
    ru = (locale.getlocale()[0] or "").lower().startswith("ru")

    def tr(en, russian):
        return russian if ru else en

    frame = ttk.Frame(root, padding=22)
    frame.pack(fill="both", expand=True)
    ttk.Label(frame, text="NUBO Studio", font=("Helvetica", 19, "bold")).pack(anchor="w")
    ttk.Label(frame, text=tr("Running locally in your browser", "Студия работает в браузере на этом компьютере")).pack(
        anchor="w", pady=(4, 10))
    url = tk.StringVar(value=origin + "/")
    address = ttk.Entry(frame, textvariable=url, state="readonly", width=38)
    address.pack(fill="x")
    address.bind("<Button-1>", lambda event: root.after_idle(address.select_range, 0, "end"))
    hint = tk.StringVar(value=tr("Save your project before quitting Studio.", "Сохраните проект перед выходом из Студии."))
    ttk.Label(frame, textvariable=hint, wraplength=365).pack(anchor="w", pady=(12, 16))

    def open_editor():
        try:
            if webbrowser.open(url.get(), new=2):
                return
        except (OSError, webbrowser.Error):
            pass
        hint.set(tr("Copy the address above into a browser.", "Скопируйте адрес выше и откройте его в браузере."))

    ttk.Button(frame, text=tr("Open Studio", "Открыть Студию"), command=open_editor).pack(side="left")
    ttk.Button(frame, text=tr("Quit", "Выйти"), command=root.destroy).pack(side="right")
    root.protocol("WM_DELETE_WINDOW", root.destroy)
    if sys.platform == "darwin":
        root.createcommand("tk::mac::Quit", root.destroy)
    root.after(150, open_editor)
    root.mainloop()


def main():
    # The basic desktop edition has no model runtime. Ignore any optional model
    # configuration inherited from a development environment.
    for variable in ("NUBO_LOCAL_INSTRUMENTAL", "NUBO_STUDIO_WHISPER", "NUBO_STUDIO_WHISPER_CPU"):
        os.environ.pop(variable, None)
    with ThreadingHTTPServer((HOST, 0), Studio) as httpd:
        origin = f"http://{HOST}:{httpd.server_port}"
        thread = threading.Thread(target=httpd.serve_forever, kwargs={"poll_interval": .15}, daemon=True)
        thread.start()
        try:
            if "--smoke-test" in sys.argv:
                smoke_test(httpd, origin)
            else:
                launch(origin)
        finally:
            httpd.shutdown()
            thread.join()


if __name__ == "__main__":
    try:
        main()
    except Exception:
        if "--smoke-test" in sys.argv and sys.stderr is None:
            sys.exit(1)
        raise

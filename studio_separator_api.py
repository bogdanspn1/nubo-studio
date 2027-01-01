"""Optional local-only HTTP adapter. Mount explicitly after loopback and origin checks."""
from __future__ import annotations

import hashlib
from importlib.util import find_spec
import os
from pathlib import Path
import re
import threading
import time

import studio_separator as engine
import studio_recognition as recognizer

BASE = "/api/studio/instrumental"
LYRICS = "/api/studio/transcribe"
ROUTES = (BASE, LYRICS)
ACTION = re.compile(r"/([0-9a-f]{32})(/cancel)?")
lock = threading.Lock()
_render = threading.Lock()
_asr = threading.Lock()
_running = {}
_recent = None


class _Task:
    progress = 0
    def __init__(self, route):
        self.route = route
        self.stage = "Подготавливаю запись"
        self.stop = threading.Event()
        self.touched = time.monotonic()

    def update(self, value, stage=None):
        if stage:
            self.stage = stage
        self.progress = value

    def cancelled(self):
        # Bound abandoned work after a tab closes even when its cancellation never arrives.
        return self.stop.is_set() or time.monotonic() - self.touched > 180


def enabled():
    path = os.environ.get("NUBO_LOCAL_INSTRUMENTAL", "")
    return bool(path and Path(path).is_file() and find_spec("numpy") and find_spec("onnxruntime"))


def _lyrics_ready():
    return recognizer.available() and all(
        find_spec(name) for name in ("av", "ctranslate2", "faster_whisper")
    )


def capabilities():
    if not enabled():
        return ""
    return " data-local-stems" + (" data-local-lyrics" if _lyrics_ready() else "")


def _forget():
    global _recent
    with lock:
        if _recent and _recent[2] is threading.current_thread():
            _recent = None


def _wait(resource, task):
    while not resource.acquire(timeout=.20):
        if task.cancelled():
            raise engine.Stopped()


def _instrumental(wav, task, transcribe):
    # Share one separation when auto-lyrics and the minus button use the same PCM.
    # Only the accompaniment is kept briefly, in process memory and never on disk.
    global _recent
    key = hashlib.sha256(wav).digest()
    task.update(2, "Выделяю голос" if transcribe else "Отделяю вокал")
    _wait(_render, task)
    try:
        if task.cancelled():
            raise engine.Stopped()
        with lock:
            if _recent and _recent[0] == key:
                return _recent[1]
        def report(progress):
            task.update(max(3, int(progress * .43)) if transcribe else progress)
        audio = engine.instrumental(wav, os.environ["NUBO_LOCAL_INSTRUMENTAL"], report, task.cancelled)
        timer = threading.Timer(120, _forget)
        timer.daemon = True
        with lock:
            if _recent:
                _recent[2].cancel()
            _recent = key, audio, timer
        timer.start()
        return audio
    finally:
        _render.release()


def serve(h, path):
    """Answer an instrumental request and return True, or let other routes handle it."""
    if not path.startswith(ROUTES):
        return False
    transcribe = path.startswith(LYRICS)
    route = LYRICS if transcribe else BASE
    h.close_connection = True
    def reply(code, message):
        h._json(code, {"error": message})
        return True
    host = "127.0.0.1:" + str(h.server.server_port)
    post = h.command == "POST"
    if (h.client_address[0] != "127.0.0.1" or h.server.server_address[0] != "127.0.0.1"
            or h.headers.get_all("Host") != [host]
            or (post and (h.headers.get_all("Origin") != ["http://" + host]
                          or h.headers.get_all("X-Nubo-Studio") != ["1"]))
            or h.headers.get("Sec-Fetch-Site", "same-origin") != "same-origin"
            or "Transfer-Encoding" in h.headers or len(h.headers.get_all("Content-Length", [])) > 1):
        return reply(403, "Откройте локальную студию на этом компьютере.")
    if not enabled():
        return reply(503, "Модель разделения недоступна на этом компьютере.")
    if transcribe and not _lyrics_ready():
        return reply(503, "Локальное распознавание пока недоступно. Можно вставить текст вручную.")
    action = ACTION.fullmatch(path[len(route):])
    if action and ((post and action[2]) or (h.command == "GET" and not action[2])):
        with lock:
            item = _running.get(action[1])
        if item is None or item.route != route:
            # A status request can arrive while a large upload is still in transit.
            h._json(200, {"progress": 0})
            return True
        item.touched = time.monotonic()
        if post:
            item.stop.set()
        h._json(200, {"progress": item.progress, "stage": item.stage})
        return True
    if not post or path != route:
        return reply(404, "Запрос недоступен.")
    job = h.headers.get("X-Nubo-Job", "")
    size = h.headers.get("Content-Length", "")
    if (not re.fullmatch("[0-9a-f]{32}", job)
            or h.headers.get_content_type() != "application/octet-stream"):
        return reply(400, "Неверный формат запроса.")
    if not re.fullmatch("[0-9]{2,9}", size) or not 44 < int(size) <= engine.MAX_WAV:
        return reply(413, "Выберите запись до 10 минут.")
    language = h.headers.get("X-Nubo-Language", "auto")
    if transcribe and language not in recognizer.LANGUAGES:
        return reply(400, "Выберите язык в студии.")
    size = int(size)
    with lock:
        busy = job in _running or any(t.route == route and not t.stop.is_set() for t in _running.values())
        task = None if busy or len(_running) > 3 else _Task(route)
        if task:
            _running[job] = task
    if not task:
        return reply(409, "Уже обрабатывается другая запись. Дождитесь завершения.")
    try:
        h.connection.settimeout(45)
        header = h.rfile.read(44)
        engine.frames(header, size)
        wav = bytearray(size)
        wav[:44] = header
        with memoryview(wav) as buf:
            pos = 44
            while pos < size:
                if task.cancelled():
                    raise engine.Stopped()
                n = h.rfile.readinto(buf[pos:pos+262144])
                if not n:
                    return reply(400, "Запись не передана целиком.")
                pos += n
        try:
            output = _instrumental(wav, task, transcribe)
            if transcribe:
                task.update(44, "Готовлю голосовую дорожку")
                voice = recognizer.voice_from_mix(wav, output, task.cancelled)
                del output
        finally:
            del wav
        if transcribe:
            _wait(_asr, task)
            try:
                response = recognizer.recognize(voice, language, task.update, task.cancelled)
            finally:
                _asr.release()
            task.update(100, "Готово")
            h._json(200, response)
            return True
        task.update(100)
        h.send_response(200)
        h.send_header("Content-Type", "audio/wav")
        h.send_header("Content-Length", str(len(output)))
        h.send_header("Cache-Control", "no-store, private")
        h.send_header("Cross-Origin-Resource-Policy", "same-origin")
        h.send_header("X-Content-Type-Options", "nosniff")
        h.end_headers()
        with memoryview(output) as view:
            for start in range(0, len(output), 262144):
                if task.stop.is_set():
                    break
                h.wfile.write(view[start:start+262144])
    except recognizer.EmptyVoice:
        return reply(422, "Не удалось разобрать слова. Выберите запись с вокалом или вставьте текст вручную.")
    except engine.Stopped:
        return reply(409, "Обработка отменена.")
    except (ConnectionError, TimeoutError):
        pass
    except Exception as exc:
        # Never log words or audio submitted by the author.
        if not getattr(h, "_responded", False):
            return reply(422 if isinstance(exc, ValueError) else 503,
                         "Не удалось распознать слова. Попробуйте снова или вставьте текст вручную."
                         if transcribe else "Не удалось отделить вокал. Исходная запись сохранена.")
    finally:
        with lock:
            _running.pop(job, None)
    return True

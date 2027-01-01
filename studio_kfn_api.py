"""Local Studio endpoints for metadata and open KFN export.

MP3 and PCM WAV work with the Python standard library. Mutagen can read
embedded tags, and PyAV with lameenc can transcode other local audio to MP3.
"""

from __future__ import annotations

import io
import json
from pathlib import Path
import re
import struct
import tempfile
import threading
import unicodedata
from urllib.parse import parse_qs
import wave

import kfn_writer
import nbo_reader as nbo


INSPECT = "/api/studio/inspect"
EXPORT = "/api/studio/kfn"
ROUTES = (INSPECT, EXPORT)
HEAD = 2 * 1024**2
_PROJECT = {".nbo", ".nubo"}
_FORMATS = {
    ".mp3": ("audio/mpeg", "mp3"), ".wav": ("audio/wav", "wav"),
    ".flac": ("audio/flac", "flac"), ".ogg": ("audio/ogg", "ogg"),
    ".m4a": ("audio/mp4", "mov"), ".aac": ("audio/aac", "aac"),
    ".opus": ("audio/ogg", "ogg"),
}
_exporting = threading.BoundedSemaphore(1)


class _Invalid(ValueError):
    """Safe message for the author. Never expose decoder exceptions or paths."""


def _query(url):
    try:
        fields = parse_qs(url.partition("?")[2], keep_blank_values=True, max_num_fields=4,
                          strict_parsing=True, errors="strict")
    except ValueError:
        raise _Invalid("Неверные параметры запроса.") from None
    if (set(fields) - {"name", "artist", "title", "release_date"}
            or any(len(v) != 1 for v in fields.values())):
        raise _Invalid("Неверные параметры запроса.")
    params = {k: v[0] for k, v in fields.items()}
    name = params.get("name", "")
    # This string is a display label only. Never use it as a path or URI.
    if not 1 <= len(name) <= 300 or re.search(r"[\\/:\x00-\x1f\x7f]", name):
        raise _Invalid("Укажите имя файла без пути.")
    stem, _, suffix = name.rpartition(".")
    ext = "." + suffix.lower()
    if not stem.strip() or (ext not in _FORMATS and ext not in _PROJECT):
        raise _Invalid("Неподдерживаемый формат файла.")
    return params, stem, ext


def _clean(value):
    if not isinstance(value, str):
        return ""
    text = "".join(c for c in value[:600] if c.isspace() or unicodedata.category(c) not in {"Cc", "Cf", "Cs"})
    return " ".join(unicodedata.normalize("NFC", text).split())[:150].strip()


def _release(value):
    # Keep the available year/month precision. Never infer a date from the file name.
    match = re.match(r"^([12][0-9]{3})(?![0-9])(?:[-./:](0[1-9]|1[0-2]))?", _clean(value))
    return match[1] + ("-" + match[2] if match[2] else "") if match else ""


def _nbo_tags(head):
    if len(head) < 12:
        raise _Invalid("Не хватает заголовка проекта NUBO.")
    magic, version, size = struct.unpack_from("<4sII", head)
    if magic != b"NUBO" or version != 1 or not 1 <= size <= nbo.MAX_JSON or size + 12 > len(head):
        raise _Invalid("Не удалось прочитать заголовок проекта NUBO.")
    try:
        meta = json.loads(head[12:12 + size].decode("utf-8"))
    except (ValueError, RecursionError):
        raise _Invalid("Не удалось прочитать описание проекта NUBO.") from None
    if (not isinstance(meta, dict) or meta.get("format") != "nubo-karaoke"
            or type(meta.get("version")) is not int or meta["version"] != 1):
        raise _Invalid("Неизвестный формат проекта NUBO.")
    complete = meta.get("complete", bool(meta.get("lines"))) is True
    return meta.get("artist"), meta.get("title"), meta.get("release_date"), complete


def _audio_tags(head, ext):
    """Read supported tag families only from this bounded in-memory prefix."""
    file = io.BytesIO(head)
    try:
        if ext in (".mp3", ".aac") or head.startswith(b"ID3"):
            from mutagen.id3 import ID3
            tags = ID3(file, load_v1=False)
        else:
            from mutagen import File
            tags = File(file).tags
        if not tags:
            return "", "", ""

        def first(*names):
            for name in names:
                value = tags.get(name)
                value = getattr(value, "text", value)
                if isinstance(value, (tuple, list)):
                    value = value[0] if value else ""
                if value:
                    return str(value)
            return ""

        return (first("TPE1", "artist", "©ART", "TPE2", "albumartist", "aART"),
                first("TIT2", "title", "©nam"),
                first("TDRC", "TDOR", "TYER", "date", "year", "originaldate", "©day"))
    except Exception:
        # Missing optional dependency, truncated cover art or tags at the end
        # of a file must not prevent a user from entering metadata manually.
        return "", "", ""


def _inspect(head, stem, ext):
    if ext in _PROJECT:
        artist, title, date, complete = _nbo_tags(head)
    else:
        artist, title, date = _audio_tags(head, ext)
        complete = False
    fields = re.split(r"\s+[-–—]\s+", stem, maxsplit=1)
    return {"artist": _clean(artist) or (_clean(fields[0]) if len(fields) == 2 else ""),
            "title": _clean(title) or _clean(fields[-1]), "release_date": _release(date),
            "complete": complete}


def _deny_open(*args):
    raise PermissionError("Secondary media inputs are disabled")


def _gapless(raw, target, samples):
    """Have the MP3 muxer write delay and tail padding into the Xing/Info tag."""
    import av

    # A MPEG-1 Layer III packet holds 1152 samples. LAME introduces 576
    # samples of encoder delay and the synthesis filter contributes 529.
    delay = 576 + 529
    raw.seek(0)
    with av.open(raw, mode="r", format="mp3", options={"protocol_whitelist": "none"},
                 io_open=_deny_open) as inp, target.open("w+b") as dst, \
            av.open(dst, mode="w", format="mp3", io_open=_deny_open) as out:
        audio = inp.streams.audio[0]
        stream = out.add_stream_from_template(audio)

        def mux(packet, left=0, right=0):
            if left or right:
                kind = av.packet.packet_sidedata_type_from_literal("skip_samples")
                side = av.packet.PacketSideData(kind, 10)
                side.update(struct.pack("<IIBB", left, right, 0, 0))
                packet.set_sidedata(side)
            packet.stream = stream
            out.mux(packet)

        # One-packet lookahead keeps memory use independent of the song length.
        previous, count = None, 0
        for packet in inp.demux(audio):
            if not packet.size:
                continue
            if previous is not None:
                mux(previous, delay if count == 1 else 0)
            previous = packet
            count += 1
        padding = 1152 * count - samples - delay
        if previous is None or not 0 <= padding < 4096 - 529:
            raise _Invalid("Не удалось сохранить длительность записи в MP3.")
        mux(previous, delay if count == 1 else 0, padding)


def _transcode(source, ext, target):
    """Decode a fixed, local file object only. No format probing, URLs or subprocesses."""
    import av
    import lameenc

    options = {"protocol_whitelist": "none"}
    if ext == ".m4a":
        options.update(enable_drefs="0", use_absolute_path="0")
    with source.open("rb") as src, tempfile.TemporaryFile(dir=target.parent) as raw, \
            av.open(src, mode="r", format=_FORMATS[ext][1], options=options, io_open=_deny_open) as inp:
        if not inp.streams.audio:
            raise _Invalid("В файле нет звуковой дорожки.")
        audio = inp.streams.audio[0]
        rate = audio.codec_context.rate
        rate = rate if rate in (32000, 44100, 48000) else 44100
        resample = av.AudioResampler(format="s16", layout="stereo", rate=rate)
        # Use streaming LAME encoding with PyAV decoding and gapless muxing.
        encoder = lameenc.Encoder()
        encoder.set_channels(2)
        encoder.set_in_sample_rate(rate)
        encoder.set_out_sample_rate(rate)
        encoder.set_bit_rate(320)
        encoder.set_quality(2)
        total = 0

        def encode(frame):
            nonlocal total
            total += frame.samples
            if total > rate * 7200:
                raise _Invalid("Запись длиннее двух часов.")
            pcm = memoryview(frame.planes[0])[:4 * frame.samples]
            raw.write(encoder.encode(pcm.tobytes()))
            if raw.tell() > nbo.MAX_AUDIO:
                raise _Invalid("Получившийся MP3 превышает лимит 120 МБ.")

        for frame in inp.decode(audio):
            frame.pts = None
            for converted in resample.resample(frame):
                encode(converted)
        for converted in resample.resample(None):
            encode(converted)
        if not total:
            raise _Invalid("Звуковая дорожка пуста.")
        raw.write(encoder.flush())
        # M4A edit lists may exclude padding in the last decoded AAC frame.
        if ext == ".m4a" and audio.duration and audio.time_base:
            declared = round(audio.duration * audio.time_base * rate)
            if 0 < declared < total and total - declared < 2048:
                total = declared
        _gapless(raw, target, total)


def _pcm_wave(path):
    try:
        with wave.open(str(path), "rb") as pcm:
            if not pcm.getnframes() or pcm.getcomptype() != "NONE":
                return False
            pcm.setpos(pcm.getnframes() - 1)
            return len(pcm.readframes(1)) == pcm.getnchannels() * pcm.getsampwidth()
    except (wave.Error, EOFError, OSError, ValueError, struct.error):
        return False


def _convert(source, ext, target):
    # Installing optional codecs must not turn a supported lossless input
    # into a lossy export or change the timing of the embedded track.
    if ext == ".mp3" or (ext == ".wav" and _pcm_wave(source)):
        return source
    try:
        _transcode(source, ext, target)
    except _Invalid:
        raise
    except Exception:
        raise _Invalid("Не удалось преобразовать звук в MP3. Выберите MP3 или WAV с PCM.") from None
    return target


def _export(folder, params, stem, ext, source):
    target = folder / "track.kfn"
    if ext in _PROJECT:
        project = nbo.read(source, require_complete=True)
        ext = project.audio.ext
        if ext == ".mp3":
            return kfn_writer.export_nbo(source, target)
        source = nbo.extract(source, project.audio, folder / ("audio" + ext))
        meta = dict(artist=project.artist, title=project.title, release_date=project.release_date,
                    lines=project.lines, syllables=project.syllables, duration_ms=project.duration_ms)
    else:
        with source.open("rb") as file:
            head = file.read(HEAD)
        if not nbo._valid_media(head, _FORMATS[ext][0]):
            raise _Invalid("Данные аудио не совпадают с форматом файла.")
        labels = _inspect(head, stem, ext)
        meta = {key: params.get(key, labels[key]) for key in ("artist", "title", "release_date")}
    audio = _convert(source, ext, folder / "converted.mp3")
    return kfn_writer.export_audio(audio, target, **meta)


def _send_prefix(h, file):
    """Hold back the final block until cleanup, before a batch posts the next file."""
    with file.open("rb") as data:
        h.send_response(200)
        h.send_header("Content-Type", "application/octet-stream")
        h.send_header("Content-Disposition", 'attachment; filename="track.kfn"')
        h.send_header("Content-Length", str(file.stat().st_size))
        h.send_header("Cache-Control", "no-store, private")
        h.send_header("Cross-Origin-Resource-Policy", "same-origin")
        h.send_header("X-Content-Type-Options", "nosniff")
        h.end_headers()
        block = data.read(256 * 1024)
        while following := data.read(256 * 1024):
            h.wfile.write(block)
            block = following
        return block


def serve(h, path) -> bool:
    """Answer a loopback Studio POST, or leave unrelated routes to the caller."""
    route = path.partition("?")[0]
    if route not in ROUTES:
        return False
    h.close_connection = True

    def error(code, message):
        h._json(code, {"error": message})
        return True

    host = "127.0.0.1:" + str(h.server.server_port)
    fields = h.headers
    if (h.client_address[0] != "127.0.0.1" or h.server.server_address[0] != "127.0.0.1"
            or fields.get_all("Host") != [host] or fields.get_all("Origin") != ["http://" + host]
            or fields.get_all("X-Nubo-Studio") != ["1"]
            or fields.get_all("Sec-Fetch-Site", ["same-origin"]) != ["same-origin"]
            or "Transfer-Encoding" in fields or "Content-Encoding" in fields
            or len(fields.get_all("Content-Length", [])) > 1):
        return error(403, "Откройте локальную студию на этом компьютере.")
    if h.command != "POST":
        return error(405, "Для этого запроса нужен POST.")
    if len(fields.get_all("Content-Type", [])) != 1 or fields.get_content_type() != "application/octet-stream":
        return error(400, "Неверный формат запроса.")
    try:
        params, stem, ext = _query(h.path)
    except _Invalid as exc:
        return error(400, str(exc))
    if route == INSPECT:
        limit = nbo.MAX_JSON + 12 if ext in _PROJECT else HEAD
    else:
        limit = nbo.MAX_FILE if ext in _PROJECT else nbo.MAX_AUDIO
    length = fields.get("Content-Length", "")
    if not re.fullmatch("[0-9]{1,9}", length) or not 0 < int(length) <= limit:
        return error(413, "Размер заголовка или файла выходит за допустимые пределы.")
    size = int(length)
    if route == EXPORT and not _exporting.acquire(timeout=.25):
        return error(409, "Дождитесь завершения текущего экспорта KFN.")
    final = None
    try:
        h.connection.settimeout(45)
        if route == INSPECT:
            head = h.rfile.read(size)
            if len(head) != size:
                return error(400, "Заголовок не передан целиком.")
            h._json(200, _inspect(head, stem, ext))
        else:
            # All temporary file names below are fixed strings
            # or extensions from a closed set, including extracted NBO assets.
            with tempfile.TemporaryDirectory(prefix=".studio-kfn-") as directory:
                folder = Path(directory)
                source = folder / ("upload" + ext)
                with source.open("xb") as out:
                    while size:
                        block = h.rfile.read(min(size, 256 * 1024))
                        if not block:
                            return error(400, "Файл не передан целиком.")
                        out.write(block)
                        size -= len(block)
                final = _send_prefix(h, _export(folder, params, stem, ext, source))
    except (ConnectionError, TimeoutError):
        pass
    except (nbo.NBOError, _Invalid) as exc:
        return error(422, str(exc))
    except ValueError:
        return error(422, "Проверьте метки времени, дату выпуска и формат аудио.")
    except OSError:
        if not getattr(h, "_responded", False):
            return error(503, "Не удалось сохранить KFN. Проверьте свободное место на диске.")
    finally:
        if route == EXPORT:
            _exporting.release()
    if final:
        try:
            h.wfile.write(final)
        except (ConnectionError, TimeoutError):
            pass
    return True

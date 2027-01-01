"""Write open KFNB files from NUBO Studio projects or local MP3/WAV audio.

The original audio is copied verbatim. This is a container export, not an
audio renderer: Studio playback effects, editor data, covers and clips are
not included. Timings in Song.ini have a resolution of one centisecond.
"""

from __future__ import annotations

import os
from pathlib import Path
import re
import struct
import tempfile

import nbo_reader as nbo


_MIMES = {".mp3": "audio/mpeg", ".wav": "audio/wav"}
_AUDIO = {**_MIMES, ".ogg": "audio/ogg", ".m4a": "audio/mp4"}
_LITERAL = str.maketrans({"/": "∕", "_": "＿"})


def _date(value: str | None) -> str:
    if value is None or value == "":
        return ""
    if not isinstance(value, str) or not re.fullmatch(r"[12][0-9]{3}(?:-(?:0[1-9]|1[0-2]))?", value):
        raise ValueError("Для даты выпуска укажите год или год и месяц в формате ГГГГ-ММ.")
    return value


def _cs(ms: int) -> int:
    return (ms + 5) // 10


def _fit_ticks(ticks: list[int], duration_ms: int) -> list[int]:
    """Separate coincident ticks locally, refusing an unrepresentable timeline."""
    fitted = ticks.copy()
    for i in range(1, len(fitted)):
        fitted[i] = max(fitted[i], fitted[i - 1] + 1)
    fitted[-1] = min(fitted[-1], (duration_ms + 9) // 10)
    for i in range(len(fitted) - 2, -1, -1):
        fitted[i] = min(fitted[i], fitted[i + 1] - 1)
    if fitted[0] < 0 or any(abs(a - b) > 1 for a, b in zip(ticks, fitted)):
        raise ValueError("Метки слишком близко друг к другу. Шаг времени в KFN составляет 10 мс.")
    return fitted


def _lyrics(lines: list[dict], syllables: list[dict], duration_ms: int) -> tuple[list[str], list[int]]:
    """Translate Studio's explicit starts/ends to KFN's sequence of starts.

    Every gap needs a timed empty syllable, including at a line boundary.
    A final extra Sync tick gives the last visible syllable its exact end.
    """
    rows, ticks = [], []
    for line in lines:
        parts = []
        for i in range(line["from"], line["to"]):
            part = syllables[i]
            ticks.append(_cs(part["start_ms"]))
            # KFN has no escape for literal '/' and '_'. Use visible Unicode
            # equivalents. Interior spaces in a single timed part become '_'.
            value = re.sub(r"\s", " ", part["text"].translate(_LITERAL))
            separator = " " if value.endswith(" ") else "/"
            parts.append(value.removesuffix(" ").replace(" ", "_") or "_")
            more = i + 1 < line["to"]
            end = _cs(part["end_ms"])
            if i + 1 < len(syllables) and end < _cs(syllables[i + 1]["start_ms"]):
                ticks.append(end)
                parts.extend([separator if more else "/", "_"])
                separator = "/"
            if more:
                parts.append(separator)
        text = "".join(parts)
        if text == "~":
            text = "∼"
        if "voice" in line:
            text = f'{line["voice"]}|{text}'
        else:
            # A singer prefix would be misinterpreted as a duet marker.
            text = re.sub(r"^(\d+)\|", r"\1｜", text)
        rows.append(text)
    ticks.append(_cs(syllables[-1]["end_ms"]))
    return rows, _fit_ticks(ticks, duration_ms)


def _song(source, artist, title, date, lines, syllables, duration_ms) -> bytes:
    if not lines:
        # Audio-only files use the same metadata headers without a Song.ini entry.
        return b""
    rows, ticks = _lyrics(lines, syllables, duration_ms)
    ini = ["[General]", f"Source={source}", f"Artist={artist}", f"Title={title}", "GlobalShift=0"]
    if date:
        ini.extend([f"ReleaseDate={date}", f"Year={date[:4]}"])
    ini.extend(["EffCount=1", "", "[Eff1]", "ID=2", f"TextCount={len(rows)}"])
    ini.extend(f"Text{i}={row}" for i, row in enumerate(rows))
    # Keep Sync lines short for readers with a bounded INI line buffer.
    for i in range(0, len(ticks), 64):
        ini.append(f"Sync{i // 64}=" + ",".join(map(str, ticks[i:i + 64])))
    return ("\r\n".join(ini) + "\r\n").encode("utf-8")


def _entry(name: str, kind: int, size: int, offset: int) -> bytes:
    encoded = name.encode("ascii")
    return struct.pack("<I", len(encoded)) + encoded + struct.pack("<5I", kind, size, offset, size, 0)


def _prefix(asset, artist, title, date, lines, syllables, duration_ms) -> bytes:
    # Never expose a source filename or a path from user-supplied metadata.
    name = "audio" + asset.ext
    source = "1,0," + name
    song = _song(source, artist, title, date, lines, syllables, duration_ms)
    data = bytearray(b"KFNB")
    for tag, value in ((b"TITL", title), (b"ARTS", artist), (b"DATE", date), (b"SORC", source)):
        if value:
            raw = value.encode("utf-8")
            data.extend(struct.pack("<4sBI", tag, 2, len(raw)))
            data.extend(raw)
    data.extend(struct.pack("<4sBII", b"ENDH", 1, 0, 2 if song else 1))
    if song:
        data.extend(_entry("Song.ini", 1, len(song), 0))
    data.extend(_entry(name, 2, asset.size, len(song)))
    data.extend(song)
    return bytes(data)


def _write(source: Path, target: Path, asset: nbo.Asset, prefix: bytes) -> Path:
    if asset.ext not in _AUDIO or asset.mime != _AUDIO[asset.ext]:
        raise ValueError("Для экспорта в KFN сначала сохраните звук как MP3 или WAV.")
    if not 0 < asset.size <= nbo.MAX_AUDIO:
        raise ValueError("Аудио должно быть непустым и занимать не более 120 МБ.")
    if target.resolve() == source.resolve() or (target.exists() and target.samefile(source)):
        raise ValueError("Сохраните KFN отдельно от исходного файла.")
    temporary = None
    try:
        with source.open("rb") as stream:
            if asset.offset == 0 and os.fstat(stream.fileno()).st_size != asset.size:
                raise ValueError("Размер исходного аудио изменился.")
            stream.seek(asset.offset)
            if not nbo._valid_media(stream.read(min(asset.size, 32)), asset.mime):
                raise ValueError("Данные аудио не совпадают с заявленным форматом.")
            stream.seek(asset.offset)
            target.parent.mkdir(parents=True, exist_ok=True)
            with tempfile.NamedTemporaryFile(dir=target.parent, prefix=".kfn-", delete=False) as out:
                temporary = Path(out.name)
                out.write(prefix)
                left = asset.size
                while left:
                    block = stream.read(min(left, 256 * 1024))
                    if not block:
                        raise ValueError("Исходное аудио прочитано не полностью.")
                    out.write(block)
                    left -= len(block)
        temporary.replace(target)
        return target
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def export_nbo(source: Path, target: Path) -> Path:
    """Export the saved, timed parts of a .nbo or .nubo project to target."""
    source = Path(source)
    project = nbo.read(source, require_complete=True)
    prefix = _prefix(project.audio, project.artist, project.title, _date(project.release_date),
                     project.lines, project.syllables, project.duration_ms)
    return _write(source, Path(target), project.audio, prefix)


def export_audio(source: Path, target: Path, *, artist: str = "", title: str = "",
                 release_date: str | None = None, duration_ms: int | None = None,
                 lines: list[dict] | None = None, syllables: list[dict] | None = None) -> Path:
    """Export local MP3/WAV. Timed lyrics use nbo_reader.Project's two lists.

    Omit both lists for an audio-only container. With lyrics, supply the
    duration in milliseconds. Optional release_date uses YYYY or YYYY-MM.
    """
    source = Path(source)
    ext = source.suffix.lower()
    if ext not in _MIMES:
        raise ValueError("Для экспорта выберите локальный файл MP3 или WAV.")
    if duration_ms is not None:
        nbo._integer(duration_ms, 1, 7_200_000)
    if lines is None and syllables is None:
        lines, syllables = [], []
    elif duration_ms is None and (lines or syllables):
        raise ValueError("Для экспорта разметки укажите длительность аудио.")
    lines, syllables = nbo._timings({"lines": lines, "syllables": syllables}, duration_ms or 0)
    asset = nbo.Asset(0, source.stat().st_size, _MIMES[ext], ext)
    prefix = _prefix(asset, nbo._label(artist), nbo._label(title) or "Без названия",
                     _date(release_date), lines, syllables, duration_ms)
    return _write(source, Path(target), asset, prefix)

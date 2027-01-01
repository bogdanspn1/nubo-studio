"""Read NUBO Studio v1 projects without loading embedded media into memory.

Both .nbo and the prototype's .nubo use a 12-byte little-endian header followed
by UTF-8 JSON, audio, optional cover, then optional video. All offsets derive
from validated sizes. No project-supplied string is used as a filesystem path.
"""

from __future__ import annotations

import json
import os
import re
import struct
import tempfile
import unicodedata
from dataclasses import dataclass
from pathlib import Path
from typing import BinaryIO


_HEADER = struct.Struct("<4sII")
MAX_JSON = 4 * 1024**2
MAX_AUDIO = 120 * 1024**2
MAX_COVER = 8 * 1024**2
MAX_CLIP = 180 * 1024**2
MAX_FILE = _HEADER.size + MAX_JSON + MAX_AUDIO + MAX_COVER + MAX_CLIP
MAX_TEXT = 30_000

_AUDIO = {"audio/mpeg": ".mp3", "audio/wav": ".wav", "audio/ogg": ".ogg",
          "audio/mp4": ".m4a", "audio/flac": ".flac", "audio/aac": ".aac"}
_COVER = {"image/jpeg": ".jpg", "image/png": ".png", "image/webp": ".webp"}
_CLIP = {"video/mp4": ".mp4", "video/webm": ".webm"}
_UNSAFE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f\ud800-\udfff]")


class NBOError(ValueError):
    """An invalid or unsupported Studio project. Errors never include raw input."""


@dataclass(frozen=True)
class Asset:
    offset: int
    size: int
    mime: str
    ext: str


@dataclass(frozen=True)
class Project:
    artist: str
    title: str
    duration_ms: int
    complete: bool
    vocal_reduce: float
    lines: list[dict]
    syllables: list[dict]
    audio: Asset
    cover: Asset | None
    clip: Asset | None
    stem_mix: bool = False
    release_date: str = ""

    def meta(self) -> dict:
        """Project summary without filenames or editor data."""
        return {
            "artist": self.artist, "title": self.title, "format": "nbo",
            "duration_ms": self.duration_ms, "complete": self.complete,
            "vocal_reduce": self.vocal_reduce, "has_lyrics": bool(self.lines),
            **({"release_date": self.release_date} if self.release_date else {}),
            **({"stem_mix": True} if self.stem_mix else {}),
            "has_video": bool(self.clip), "has_cover": bool(self.cover),
            "audio_mb": round(self.audio.size / 1e6, 2),
        }


def _integer(value, low: int, high: int) -> int:
    if type(value) is not int or not low <= value <= high:
        raise NBOError("Неверное число в проекте NUBO.")
    return value


def _text(value, limit: int) -> str:
    if not isinstance(value, str) or len(value) > limit or _UNSAFE.search(value):
        raise NBOError("Неверная строка в проекте NUBO.")
    return value


def _label(value) -> str:
    raw = unicodedata.normalize("NFC", _text(value, 150))
    clean = "".join(c for c in raw if unicodedata.category(c) != "Cf")
    return " ".join(clean.split())


def _valid_media(head: bytes, mime: str) -> bool:
    """Check container signatures, not the user-provided name or extension."""
    if len(head) < 12:
        return False
    if mime == "audio/wav":
        return head[:4] in (b"RIFF", b"RF64") and head[8:12] == b"WAVE"
    if mime in ("audio/mpeg", "audio/aac"):
        if head.startswith(b"ID3"):
            return head[3] in (2, 3, 4) and max(head[6:10]) < 128
        return head[0] == 0xFF and head[1] & 0xE0 == 0xE0
    if mime in ("audio/mp4", "video/mp4"):
        return head[4:8] == b"ftyp"
    if mime == "image/webp":
        return head[:4] == b"RIFF" and head[8:12] == b"WEBP"
    return head.startswith({
        "image/jpeg": b"\xff\xd8\xff", "image/png": b"\x89PNG\r\n\x1a\n",
        "video/webm": b"\x1aE\xdf\xa3", "audio/ogg": b"OggS", "audio/flac": b"fLaC",
    }[mime])


def _asset(stream: BinaryIO, obj, start: int, total: int, types: dict, limit: int) -> Asset:
    if not isinstance(obj, dict):
        raise NBOError("Не хватает описания медиафайла NUBO.")
    mime = _text(obj.get("type"), 32)
    size = _integer(obj.get("bytes"), 1, limit)
    if "name" in obj:
        _text(obj["name"], 300)
    if mime not in types or start + size > total:
        raise NBOError("Неверный формат или размер вложенного файла NUBO.")
    stream.seek(start)
    if not _valid_media(stream.read(min(size, 32)), mime):
        raise NBOError("Данные вложения NUBO не совпадают с заявленным форматом.")
    return Asset(start, size, mime, types[mime])


def _timings(raw: dict, duration: int) -> tuple[list[dict], list[dict]]:
    line_rows, syllable_rows = raw.get("lines"), raw.get("syllables")
    if not (isinstance(line_rows, list) and isinstance(syllable_rows, list)
            and len(line_rows) <= len(syllable_rows) <= MAX_TEXT):
        raise NBOError("Неверная структура текста NUBO.")
    lines, syllables = [], []
    end, remaining = 0, MAX_TEXT
    for row in line_rows:
        if not isinstance(row, dict):
            raise NBOError("Неверные данные строки NUBO.")
        first = len(syllables)
        _integer(row.get("from"), first, first)
        stop = _integer(row.get("to"), first + 1, len(syllable_rows))
        start = _integer(row.get("start_ms"), end, duration - 1)
        end = _integer(row.get("end_ms"), start + 1, duration)
        line = {"from": first, "to": stop, "start_ms": start, "end_ms": end}
        if "voice" in row:
            line["voice"] = _integer(row["voice"], 1, 2)
        last = start
        for i in range(first, stop):
            part = syllable_rows[i]
            if not isinstance(part, dict):
                raise NBOError("Неверные данные слога NUBO.")
            begin = _integer(part.get("start_ms"), last, start if i == first else end - 1)
            last = _integer(part.get("end_ms"), begin + 1, end)
            word = _text(part.get("text"), remaining)
            if not word:
                raise NBOError("Пустой слог в разметке NUBO.")
            remaining -= len(word)
            syllables.append({"text": word, "start_ms": begin, "end_ms": last, "newline": i == first})
        label = "".join(s["text"] for s in syllables[first:])
        if last != end or not label.strip() or row.get("text", label) != label:
            raise NBOError("Строка и слоги в NUBO не совпадают.")
        line["text"] = label
        lines.append(line)
    if len(syllables) != len(syllable_rows):
        raise NBOError("В разметке NUBO есть слоги без строки.")
    return lines, syllables


def _validate_editor(editor, duration: int, complete: bool) -> None:
    if not isinstance(editor, dict) or editor.get("mode") not in ("part", "line"):
        raise NBOError("Неверные настройки редактора NUBO.")
    raw = _text(editor.get("text"), MAX_TEXT)
    count = 0
    for line in raw.split("\n"):
        parts = len(re.findall(r"[^\s|]+", line))
        count += parts if editor["mode"] == "part" else int(parts > 0)
    marks = editor.get("marks")
    if not isinstance(marks, list) or len(marks) > count or (complete and len(marks) != count):
        raise NBOError("Количество меток в проекте NUBO неверно.")
    last = -1
    for mark in marks:
        last = _integer(mark, last + 1, duration - 1)
    if "ends" in editor:
        ends = editor["ends"]
        if editor["mode"] != "part" or not isinstance(ends, list) or len(ends) != len(marks):
            raise NBOError("Неверное количество окончаний слогов.")
        for i, end in enumerate(ends):
            _integer(end, marks[i] + 1, marks[i + 1] if i + 1 < len(marks) else duration)
    if "uncertain" in editor:
        indices = editor["uncertain"]
        if not isinstance(indices, list) or len(indices) > len(marks):
            raise NBOError("Неверные индексы для проверки.")
        for index in indices:
            _integer(index, 0, len(marks) - 1)


def read(path: Path, *, require_complete: bool = False) -> Project:
    """Validate a local file or staged upload. Only metadata and signatures are read."""
    with Path(path).open("rb") as stream:
        total = os.fstat(stream.fileno()).st_size
        if total <= _HEADER.size or total > MAX_FILE:
            raise NBOError("Неверный размер проекта NUBO.")
        signature, version, size = _HEADER.unpack(stream.read(_HEADER.size))
        if signature != b"NUBO" or version != 1:
            raise NBOError("Поддерживаются только проекты NUBO версии 1.")
        if not 0 < size <= MAX_JSON or size + _HEADER.size >= total:
            raise NBOError("Повреждён заголовок NUBO.")
        try:
            raw = json.loads(stream.read(size).decode("utf-8"))
        except (ValueError, RecursionError) as exc:
            raise NBOError("Невозможно прочитать описание проекта NUBO.") from exc
        if not isinstance(raw, dict) or raw.get("format") != "nubo-karaoke":
            raise NBOError("Неизвестный формат проекта.")
        _integer(raw.get("version"), 1, 1)
        duration = _integer(raw.get("duration_ms"), 1, 7_200_000)
        released = raw.get("release_date", "")
        if not isinstance(released, str) or (released and not re.fullmatch(
                r"[12][0-9]{3}(?:-(?:0[1-9]|1[0-2]))?", released)):
            raise NBOError("Укажите год выхода или год и месяц в формате ГГГГ-ММ.")
        reduce = raw.get("vocal_reduce", 0)
        if type(reduce) not in (float, int) or not 0 <= reduce <= 1:
            raise NBOError("Некорректная настройка приглушения вокала.")
        lines, syllables = _timings(raw, duration)
        complete = raw.get("complete", bool(lines))
        if type(complete) is not bool or (complete and not lines) or (require_complete and not complete):
            raise NBOError("Перед экспортом завершите разметку текста в NUBO Studio.")
        if "editor" in raw:
            _validate_editor(raw["editor"], duration, complete)
        offset = _HEADER.size + size
        audio = _asset(stream, raw.get("audio"), offset, total, _AUDIO, MAX_AUDIO)
        offset += audio.size
        cover = clip = None
        if raw.get("cover") is not None:
            cover = _asset(stream, raw["cover"], offset, total, _COVER, MAX_COVER)
            offset += cover.size
        if raw.get("clip") is not None:
            clip = _asset(stream, raw["clip"], offset, total, _CLIP, MAX_CLIP)
            offset += clip.size
        if offset != total:
            raise NBOError("Лишние данные в конце файла NUBO.")
        return Project(_label(raw.get("artist", "")), _label(raw.get("title", "")) or "Без названия",
                       duration, complete, float(reduce), lines, syllables, audio, cover, clip,
                       raw.get('editor', {}).get('stem_mix') is True and reduce == 0, released)


def extract(path: Path, asset: Asset, target: Path) -> Path:
    """Copy a validated media range to a caller-selected cache path, atomically."""
    target = Path(target)
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = None
    try:
        with Path(path).open("rb") as source, tempfile.NamedTemporaryFile(
            dir=target.parent, prefix=".nbo-", delete=False
        ) as out:
            tmp = Path(out.name)
            source.seek(asset.offset)
            left = asset.size
            while left:
                block = source.read(min(left, 256 * 1024))
                if not block:
                    raise NBOError("Неполное вложение в файле NUBO.")
                out.write(block)
                left -= len(block)
        tmp.replace(target)
        return target
    finally:
        if tmp is not None:
            tmp.unlink(missing_ok=True)

"""Read, play and write local NBO v1 projects."""

from __future__ import annotations

from bisect import bisect_right
from collections.abc import Iterator
from dataclasses import dataclass
import json
import os
from pathlib import Path
import re
import stat
import tempfile

if __package__ == "sdk.python.nubo_studio":
    import nbo_reader as _reader  # In-tree tests use the editor's canonical implementation.
else:
    from . import _reader  # Bundled with both distributions by build_sdk.py.

__version__ = "1.0.0"
__all__ = [
    "Asset", "Cue", "NBOError", "Position", "Project", "at", "extract",
    "iter_cues", "iter_media", "read", "write",
]
Asset = _reader.Asset
Project = _reader.Project
NBOError = _reader.NBOError
read = _reader.read
_CHUNK = 256 * 1024


@dataclass(frozen=True)
class Cue:
    line_index: int
    syllable_index: int
    text: str
    start_ms: int
    end_ms: int
    voice: int | None


@dataclass(frozen=True)
class Position:
    line_index: int | None
    syllable_index: int | None
    line: dict | None
    syllable: dict | None
    progress: float | None


def iter_cues(project: Project) -> Iterator[Cue]:
    """Yield all timed syllables in order with their line and singer."""
    for i, line in enumerate(project.lines):
        for j in range(line["from"], line["to"]):
            part = project.syllables[j]
            yield Cue(i, j, part["text"], part["start_ms"], part["end_ms"], line.get("voice"))


def _active(rows, ms):
    index = bisect_right(rows, ms, key=lambda row: row["start_ms"]) - 1
    if index < 0 or ms >= rows[index]["end_ms"]:
        return None, None
    return index, rows[index]


def at(project: Project, ms: int) -> Position:
    """Look up the active line and syllable at an integer playback time in O(log n)."""
    if type(ms) is not int:
        raise TypeError("Playback time must be an integer number of milliseconds")
    i, line = _active(project.lines, ms)
    j, part = _active(project.syllables, ms)
    progress = None
    if part is not None:
        progress = (ms - part["start_ms"]) / (part["end_ms"] - part["start_ms"])
    return Position(i, j, line, part, progress)


def _blocks(stream, size):
    while size:
        block = stream.read(min(_CHUNK, size))
        if not block:
            raise NBOError("Media ended early")
        size -= len(block)
        yield block


def iter_media(path: str | Path, asset: Asset) -> Iterator[bytes]:
    """Stream one declared media range in chunks of at most 256 KiB."""
    project = read(path)
    if type(asset) is not Asset or asset not in (project.audio, project.cover, project.clip):
        raise NBOError("The project does not contain this asset")
    with Path(path).open("rb") as stream:
        stream.seek(asset.offset)
        yield from _blocks(stream, asset.size)


def _check_target(target, sources, overwrite):
    if target.exists():
        if any(target.samefile(source) for source in sources):
            raise ValueError("The destination would replace an input")
        if not overwrite:
            raise FileExistsError(target)


def _publish(tmp, target, overwrite):
    if overwrite:
        tmp.replace(target)
    elif os.name == "nt":
        # Windows rename already fails when the destination exists.
        tmp.rename(target)
    else:
        # Atomically fail if another process has created the destination.
        os.link(tmp, target)
    return target


def extract(path: str | Path, asset: Asset, target: str | Path, *, overwrite: bool = False) -> Path:
    """Export one validated asset to a caller-selected destination."""
    target = Path(target)
    _check_target(target, [path], overwrite)
    with tempfile.TemporaryDirectory(dir=target.parent) as work:
        tmp = Path(work) / "media"
        with tmp.open("xb") as out:
            for block in iter_media(path, asset):
                out.write(block)
        return _publish(tmp, target, overwrite)


def _editor(lines, parts):
    rows = []
    for line in lines:
        labels = [part["text"] for part in parts[line["from"]:line["to"]]]
        if any(not re.fullmatch(r"[^\s|]+ ?", value) for value in labels) or labels[-1].endswith(" "):
            raise NBOError("Use one token per syllable or provide an explicit editor object")
        rows.append("".join(value if value.endswith(" ") else value + "|"
                            for value in labels[:-1]) + labels[-1])
    voices = [line.get("voice", 0) for line in lines]
    return {"mode": "part", "text": "\n".join(rows), "voices": voices, "duet": any(voices),
            "marks": [part["start_ms"] for part in parts], "ends": [part["end_ms"] for part in parts]}


def write(target: str | Path, *, audio: str | Path, duration_ms: int,
          lines: list[dict] | None = None, syllables: list[dict] | None = None,
          artist: str = "", title: str = "", release_date: str = "",
          vocal_reduce: float = 0, editor: dict | None = None, complete: bool | None = None,
          cover: str | Path | None = None, clip: str | Path | None = None,
          overwrite: bool = False) -> Path:
    """Create an editable project from local assets and timed text, then validate it."""
    target = Path(target)
    _reader._integer(duration_ms, 1, 7_200_000)
    lines, parts = _reader._timings({"lines": [] if lines is None else lines,
                                     "syllables": [] if syllables is None else syllables}, duration_ms)
    manifest = {
        "format": "nubo-karaoke", "version": 1, "artist": artist, "title": title,
        "duration_ms": duration_ms, "release_date": release_date, "vocal_reduce": vocal_reduce,
        "complete": bool(lines) if complete is None else complete, "lines": lines, "syllables": parts,
        "editor": _editor(lines, parts) if editor is None else editor,
    }
    sources = {}
    if audio is None:
        raise NBOError("An audio file is required")
    for kind, source, types, limit in (
        ("audio", audio, _reader._AUDIO, _reader.MAX_AUDIO),
        ("cover", cover, _reader._COVER, _reader.MAX_COVER),
        ("clip", clip, _reader._CLIP, _reader.MAX_CLIP),
    ):
        if source is None:
            continue
        path = Path(source)
        ext = path.suffix.lower()
        ext = {".jpeg": ".jpg", ".opus": ".ogg"}.get(ext, ext)
        mime = next((key for key, suffix in types.items() if suffix == ext), None)
        info = path.stat()
        if not mime or not stat.S_ISREG(info.st_mode) or not 0 < info.st_size <= limit:
            raise NBOError(f"Unsupported {kind} file or size")
        manifest[kind] = {"name": kind + ext, "type": mime, "bytes": info.st_size}
        sources[kind] = path
    _check_target(target, sources.values(), overwrite)
    raw = json.dumps(manifest, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode()
    if len(raw) > _reader.MAX_JSON:
        raise NBOError("Manifest exceeds 4 MiB")
    with tempfile.TemporaryDirectory(dir=target.parent) as work:
        tmp = Path(work) / "project.nbo"
        with tmp.open("xb") as out:
            out.write(_reader._HEADER.pack(b"NUBO", 1, len(raw)))
            out.write(raw)
            for kind, path in sources.items():
                with path.open("rb") as stream:
                    for block in _blocks(stream, manifest[kind]["bytes"]):
                        out.write(block)
                    if stream.read(1):
                        raise NBOError("Input size changed while writing")
        read(tmp)
        return _publish(tmp, target, overwrite)

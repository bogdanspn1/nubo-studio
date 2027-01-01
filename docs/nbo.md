# NBO project format · version 1

An NBO file is a byte sequence. The older extension `.nubo` uses the same layout. All integers in the binary header are unsigned and little-endian.

| Offset | Length | Contents |
| --- | --- | --- |
| 0 | 4 | ASCII `NUBO` |
| 4 | 4 | Version number, currently 1 |
| 8 | 4 | Manifest length N in bytes, up to 4 MiB |
| 12 | N | UTF-8 JSON manifest |
| 12 + N | Variable | Audio, optional cover, optional clip, in that order |

Each media descriptor has a display `name`, MIME `type` and positive integer `bytes`. Do not interpret names as paths. Compute offsets from the lengths and reject trailing bytes. Studio accepts up to 120 MiB of audio, 8 MiB of cover art and 180 MiB of video.

## Example manifest

This example describes one second of mono 16-bit 44.1 kHz PCM in a WAV file with a 44-byte header. To produce a playable project, append the actual matching WAV bytes. The example contains two cues with a short gap.

```json
{
  "format": "nubo-karaoke",
  "version": 1,
  "artist": "Test",
  "title": "Two cues",
  "duration_ms": 1000,
  "complete": true,
  "vocal_reduce": 0,
  "audio": {"name": "sample.wav", "type": "audio/wav", "bytes": 88244},
  "editor": {
    "mode": "part",
    "text": "One two",
    "marks": [100, 550],
    "ends": [450, 900],
    "duet": false,
    "voices": [1]
  },
  "lines": [
    {"from": 0, "to": 2, "start_ms": 100, "end_ms": 900, "text": "One two"}
  ],
  "syllables": [
    {"text": "One ", "start_ms": 100, "end_ms": 450, "newline": true},
    {"text": "two", "start_ms": 550, "end_ms": 900, "newline": false}
  ]
}
```

## Timing and editing

- Times are integer milliseconds from the beginning of the recording. Duration is at most two hours.
- A line covers the half-open range `[from, to)` in the syllable array. The first start and last end must match the line. Concatenated cue text reproduces the line, including spaces. The optional `voice` field is 1 or 2.
- The editor uses `line` for one cue per nonempty line or `part` for words split on whitespace and `|`. Marks increase strictly. Optional `ends` in part mode preserve pauses. Optional `uncertain` holds zero-based indexes to review.
- A draft can have fewer marks than units. Export requires a complete project with timed text. Provide the `editor` object to reopen a project in the browser.
- Optional `release_date` stores a year or a year and month as `YYYY` or `YYYY-MM`. The vocal reduction setting is a number between 0 and 1. A rendered mix has `editor.stem_mix` set and a zero reduction setting.

See [the reader](../nbo_reader.py) for validation and [the editor](../player/studio-editor.js) for the writer. To inspect an existing file without extracting its media, run

```sh
python -c "from pathlib import Path; import nbo_reader; print(nbo_reader.read(Path('project.nbo')).meta())"
```

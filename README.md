# NUBO Studio

[![Offline tests](https://github.com/bogdanspn1/nubo-studio/actions/workflows/tests.yml/badge.svg)](https://github.com/bogdanspn1/nubo-studio/actions/workflows/tests.yml)
[![License MIT](https://img.shields.io/badge/license-MIT-efad56)](LICENSE)

**[Инструкция на русском](README.ru.md)** · [NBO file format](docs/nbo.md) · [Contributing](CONTRIBUTING.md)

Turn your own audio and text into a karaoke project. Tap the timing of each line, word or syllable, then sing along in full screen. The editor runs in a browser on your computer. Its interface is in Russian.

## Try it in under a minute

You need Python 3.10 or newer and a modern desktop browser. The core editor uses only the Python standard library and browser APIs.

```sh
git clone https://github.com/bogdanspn1/nubo-studio.git
cd nubo-studio
python server.py
```

Open [127.0.0.1:8765](http://127.0.0.1:8765/) in Chrome or Edge. If your system uses `python3` or `py`, use that command instead of `python`. If the port is busy, use `python server.py --port 0` and open the address printed in the terminal. Press Ctrl+C in the terminal to stop Studio.

**No audio at first?** The built-in 14-second example is deliberately silent. Press ▶ to watch its four cues, or select **Добавить MP3** to use a recording.

## Make a track

1. Open your audio and paste text into **Текст песни**. Use one line per phrase. In word and syllable mode, mark divisions with `|`, as in `му|зы|ка`.
2. Start playback. Press **Space** at each cue with focus outside the text box. Adjust any timestamp in seconds. **Авторазметка** estimates a starting grid from the audio, so check it by ear.
3. Assign the two voices in **Дуэт**, add a cover or looping video, and use the expand button on the preview. In full screen, **Space** controls playback and **Esc** returns to editing.
4. **Скачать .nbo** saves an editable project, including unfinished work. **Открыть** reopens it. Once all cues are set, **Скачать .kfn** exports a separate unencrypted karaoke file.

| Output | What it keeps |
| --- | --- |
| NBO | Embedded audio, editable timing, optional cover and video, and Studio settings |
| KFN | Audio and timed text. The Studio editor state, cover and video stay in NBO |

The basic vocal slider reduces centered stereo content during playback and can also affect instruments. The slider is saved as a setting in NBO. KFN uses the actual embedded audio, so basic slider changes are not baked into KFN. With optional source separation, the selected mix becomes the embedded recording. Keep a separate copy of your original.

## Optional audio tools

MP3 and supported PCM WAV files can be exported without additional packages. Decoding for preview depends on your browser. For other formats, metadata and optional local inference, see [Audio setup](docs/audio.md). Model weights are not included or downloaded by Studio. Recognition is an estimate, especially for overlapping voices.

## Local data

The server listens on `127.0.0.1` only. The editor sends audio headers, exports and optional audio jobs to that local process. KFN export uses a temporary directory. Studio does not require an account or send recordings to a remote service. Save your project before closing the page. A saved project contains the media and may contain its original filenames.

Use material you have permission to edit and share. This repository contains the standalone editor, local player, format tools and tests. It includes no song library, account service or hosted backend.

## Development

```sh
python -m unittest discover -s tests -v
```

The suite uses generated test data. Install NumPy for extra signal and alignment tests. The [contribution guide](CONTRIBUTING.md) includes a browser checklist.

Released under the [MIT License](LICENSE). Optional dependencies, models and media have their own terms.

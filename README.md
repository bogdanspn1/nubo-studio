# NUBO Studio

[![Offline tests](https://github.com/bogdanspn1/nubo-studio/actions/workflows/tests.yml/badge.svg)](https://github.com/bogdanspn1/nubo-studio/actions/workflows/tests.yml)
[![License MIT](https://img.shields.io/badge/license-MIT-efad56)](LICENSE)

**[Try the editor](https://bogdanspn1.github.io/nubo-studio/?lang=en)** · [Install 1.0.0](https://github.com/bogdanspn1/nubo-studio/releases/tag/v1.0.0) · [Python SDK on PyPI](https://pypi.org/project/nubo-studio/) · [Watch the demo](https://bogdanspn1.github.io/nubo-studio/watch/) · [На русском](README.ru.md)

Turn your own audio and text into a karaoke project. Tap the timing of each line, word or syllable, then sing along in full screen. Switch between English and Russian without losing your work.

[![NUBO Studio editor with preview, waveform and four editable cues](docs/media/editor-en.png)](https://bogdanspn1.github.io/nubo-studio/?lang=en)

## Choose a version

| Version | What you can do |
| --- | --- |
| [Browser demo](https://bogdanspn1.github.io/nubo-studio/?lang=en) | Try the silent example, edit your files, sing in full screen and save an NBO. The browser keeps your media on the device. |
| [Windows and macOS](docs/desktop.md) | Use the editor offline and export KFN without installing Python. The installers are unsigned and the Mac application is not notarized. |
| [Python server](#run-from-source) | Get the local editor and configure optional [instrumental separation and transcription](docs/audio.md). |

## Run from source

You need Python 3.10 or newer and a modern desktop browser. The core editor uses only the Python standard library and browser APIs.

```sh
git clone https://github.com/bogdanspn1/nubo-studio.git
cd nubo-studio
python server.py
```

Open [127.0.0.1:8765](http://127.0.0.1:8765/) in Chrome or Edge. If your system uses `python3` or `py`, use that command instead of `python`. If the port is busy, use `python server.py --port 0` and open the address printed in the terminal. Press Ctrl+C in the terminal to stop Studio.

**No audio at first?** The built-in 14-second example is deliberately silent. Press ▶ to watch its four cues, or select **Add MP3** to use a recording.

## Make a track

1. Choose your audio and paste text into the lyrics box. Use one line per phrase. In word and syllable mode, mark divisions with `|`, as in `mu|sic`.
2. Start playback. Press **Space** at each cue with focus outside the text box. Adjust any timestamp in seconds. Automatic timing estimates a starting grid from the audio, so check it by ear.
3. Assign duet parts, add a cover or looping video, and use the expand button on the preview. In full screen, **Space** controls playback and **Esc** returns to editing.
4. Save an editable **.nbo** at any time. Open it again to continue editing. Once all cues are set, the local version can export a separate unencrypted **.kfn**.

[![Full-screen highlighting and next line](docs/media/stage-en.png)](https://bogdanspn1.github.io/nubo-studio/watch/)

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

## Build a player

Try the [standalone player](https://bogdanspn1.github.io/nubo-studio/sdk/demo.html) with a finished NBO. The [JavaScript module](docs/js-sdk.md) exposes local media blobs and timestamp lookup. The [Python package](docs/python-sdk.md) also writes projects. Both follow the [NBO v1 specification](docs/nbo.md).

Install the Python SDK from [PyPI](https://pypi.org/project/nubo-studio/) with Python 3.10 or later.

```sh
python -m pip install nubo-studio
```

## Development

[Roadmap](ROADMAP.md) · [Report a bug](https://github.com/bogdanspn1/nubo-studio/issues/new?template=bug_report.yml) · [Suggest a feature](https://github.com/bogdanspn1/nubo-studio/issues/new?template=feature_request.yml)

```sh
python -m unittest discover -s tests -v
```

The suite uses generated test data. Install NumPy for extra signal and alignment tests. The [contribution guide](CONTRIBUTING.md) includes a browser checklist.

Released under the [MIT License](LICENSE). Optional dependencies, models and media have their own terms.

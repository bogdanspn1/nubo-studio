# NUBO Studio for Python

Use NBO v1 projects in a player or create an editable project from local media. The SDK runs on Python 3.10 or later and uses only the standard library.

## Install the SDK

Install the package from [PyPI](https://pypi.org/project/nubo-studio/).

    python -m pip install nubo-studio

Alternatively, install the version 1.0.0 wheel directly from the GitHub release.

    python -m pip install https://github.com/bogdanspn1/nubo-studio/releases/download/v1.0.0/nubo_studio-1.0.0-py3-none-any.whl

After either installation, check the version. Use an underscore when importing `nubo_studio` in Python.

    python -c "import nubo_studio; print(nubo_studio.__version__)"

## Follow playback

Read the project once. Call `at` whenever the player clock changes, including after a seek.

    from nubo_studio import read, at, iter_cues, iter_media, extract

    path = "project.nbo"
    project = read(path, require_complete=True)
    print(project.artist, project.title, project.duration_ms)
    for cue in iter_cues(project):
        print(cue.start_ms, cue.end_ms, cue.voice, cue.text)

    def on_position(milliseconds):
        pos = at(project, milliseconds)
        if pos.line is not None:
            print(pos.line["text"])
        if pos.syllable is not None:
            print(pos.syllable["text"], pos.progress)

    on_position(500)

Timestamps are integer milliseconds. Intervals include their start and exclude their end. The lookup uses binary search. During a pause inside a line, the line stays active while the syllable and its progress are `None`. During a gap between lines both are absent. Progress is the fraction of the current syllable elapsed, from zero up to but excluding one. Both indexes (`line_index` and `syllable_index`) are zero-based and refer to the full project.

`read` accepts `.nbo` and legacy `.nubo` files. It validates the manifest, timing, media lengths and signatures without decoding the audio. Drafts are accepted by default. Catch `NBOError` for malformed projects and `OSError` for filesystem failures.

## Use embedded media

`project.audio` is required. `project.cover` and `project.clip` may be absent. Each asset has `mime`, `ext`, `offset` and `size` fields. To stream to your decoder, iterate over `iter_media(path, project.audio)`. Each block contains at most 256 KiB. Keep the source unchanged during playback. Alternatively, extract a file into an existing directory and pass its path to your player.

    audio_path = extract(path, project.audio, "playback" + project.audio.ext)

## Write a project

This example assumes you have a one-second WAV file. The writer embeds the original bytes. Supply the actual duration of your recording.

    from nubo_studio import write

    write("example.nbo", audio="sample.wav", duration_ms=1000, title="Two cues",
          lines=[{"from": 0, "to": 2, "start_ms": 100, "end_ms": 900, "voice": 1}],
          syllables=[{"text": "One ", "start_ms": 100, "end_ms": 450},
                     {"text": "two", "start_ms": 550, "end_ms": 900}])

Each line spans syllable indexes from `from` inclusive to `to` exclusive. Give each syllable a single token with an optional trailing space at a word boundary. The writer generates editable text with syllable separators, start times and end times. You can supply a matching `editor` dictionary for custom editor state. Omit both timing arrays for an audio-only draft.

Optional keyword arguments include `artist`, `release_date`, `vocal_reduce`, `complete`, `cover` and `clip`. The writer takes local paths for media and stores neutral names. It validates the temporary project before publishing it. Both writing and extraction require an existing destination directory and refuse to overwrite files by default. The default uses rename on Windows and hard links on POSIX. Set `overwrite=True` to replace a destination atomically.

See the [NBO v1 specification](https://github.com/bogdanspn1/nubo-studio/blob/main/docs/nbo.md) for format limits and examples.

## Build from the repository

With setuptools 77 or later installed, run `python sdk/python/build_sdk.py` from the repository root. The build includes the same reader used by Studio. Both distributions in `sdk/python/dist/` are self-contained. Run the source tests with `python -m unittest tests.test_python_sdk`. To install each distribution into a temporary directory and test it offline, run `python sdk/python/check_sdk.py` with pip installed.

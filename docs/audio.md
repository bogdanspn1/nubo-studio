# Optional audio processing

For the silent example, manual timing, the basic vocal slider and MP3 or supported PCM WAV export, start `python server.py` directly. Optional packages are installed separately.

## Select the features you need

| Feature | Python packages | Local files |
| --- | --- | --- |
| Read embedded tags | mutagen | None |
| Convert additional audio formats for export | av, lameenc | None |
| Separate the instrumental | numpy, onnxruntime | UVR-MDX-NET-Inst_HQ_3.onnx |
| Transcribe and align syllables | All separation requirements plus av, ctranslate2, faster-whisper | A local compatible Whisper directory |

To install all optional packages in a virtual environment, run `python -m venv .venv`. Use the environment's Python for both installation and startup.

### Windows PowerShell

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-optional.txt
$env:NUBO_LOCAL_INSTRUMENTAL = "C:\Models\UVR-MDX-NET-Inst_HQ_3.onnx"
$env:NUBO_STUDIO_WHISPER = "C:\Models\whisper-ct2"
.\.venv\Scripts\python.exe server.py
```

### macOS and Linux

```sh
.venv/bin/python -m pip install -r requirements-optional.txt
export NUBO_LOCAL_INSTRUMENTAL="$HOME/models/UVR-MDX-NET-Inst_HQ_3.onnx"
export NUBO_STUDIO_WHISPER="$HOME/models/whisper-ct2"
.venv/bin/python server.py
```

Replace the example paths with absolute paths to your installed models. Omit variables for features you do not want. Only load trusted models that you have permission to use. Studio does not include weights or fetch missing files.

## How the controls appear

1. The separator needs the specific [UVR Inst HQ 3 file](https://github.com/TRvlvr/model_repo/releases/tag/all_public_uvr_models). The loader checks its SHA-256 against `DIGEST` in `studio_separator.py`. An unrelated ONNX file will not work.
2. Transcription uses the separated voice. Point `NUBO_STUDIO_WHISPER` to a local [faster-whisper](https://github.com/SYSTRAN/faster-whisper) CTranslate2 directory with at least `config.json`, `model.bin` and `tokenizer.json`. Use a multilingual model for Russian. Optionally set `NUBO_STUDIO_WHISPER_CPU` to a smaller local CPU model.
3. Restart Studio and reload the tab. If the controls are missing, check the active Python environment and file paths. A button can appear before a model is first loaded. Incompatible weights or runtimes can still prevent inference.

Jobs accept up to ten minutes of stereo audio. The server briefly holds the latest accompaniment in memory to share work between separation and transcription. Recognition can miss words, repeat syllables or misplace endings. Check the preview before exporting.

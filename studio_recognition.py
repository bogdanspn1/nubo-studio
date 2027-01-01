"""Local lyric transcription. Only accepts in-memory audio supplied by Studio.

Environment variables provide paths to installed CTranslate2 models. Never pass
a remote identifier, prompt material, or a filename supplied by the browser.
"""
from __future__ import annotations

import math
import os
from pathlib import Path
import re
import threading

import studio_separator as engine

RATE = 16000
LANGUAGES = {"auto", "ru", "en"}
_model = None
_guard = threading.Lock()
_timer = None


class EmptyVoice(ValueError):
    """The supplied recording did not yield reliable words."""


def _folder(key):
    raw = os.getenv(key)
    if raw and Path(raw).is_absolute():
        path = Path(raw)
        if all((path / file).is_file() for file in ("config.json", "model.bin", "tokenizer.json")):
            return path
    return None


def available():
    return bool(_folder("NUBO_STUDIO_WHISPER"))


def _load():
    import ctranslate2
    from faster_whisper import WhisperModel
    main = _folder("NUBO_STUDIO_WHISPER")
    fallback = _folder("NUBO_STUDIO_WHISPER_CPU")
    if not main:
        raise RuntimeError("No local recognizer")
    opts = dict(local_files_only=True, cpu_threads=3, num_workers=1)
    try:
        if ctranslate2.get_cuda_device_count():
            return WhisperModel(str(main), device="cuda", compute_type="float16", **opts)
    except (RuntimeError, OSError):
        if not fallback:
            raise
    return WhisperModel(str(fallback or main), device="cpu", compute_type="int8", **opts)


def _release():
    global _model, _timer
    with _guard:
        if _timer is threading.current_thread():
            _model = _timer = None


def _acquire():
    global _timer, _model
    with _guard:
        if _timer:
            _timer.cancel()
            _timer = None
        if _model is None:
            _model = _load()
        return _model


def _idle():
    global _timer
    with _guard:
        _timer = threading.Timer(120, _release)
        _timer.daemon = True
        _timer.start()


def _check(cancelled):
    if cancelled():
        raise engine.Stopped()


def voice_from_mix(wav, backing, cancelled):
    """Subtract the sample-aligned instrumental and low-pass before downsampling."""
    import numpy as np
    import av
    count = engine.frames(wav[:44], len(wav))
    if len(wav) != len(backing) or wav[:44] != backing[:44]:
        raise ValueError("Unaligned audio")
    source = np.frombuffer(wav, dtype="<i2", offset=44).reshape(-1, 2)
    music = np.frombuffer(backing, dtype="<i2", offset=44).reshape(-1, 2)
    rate = av.AudioResampler(format="fltp", layout="mono", rate=RATE)
    voice = np.zeros(round(count * RATE / engine.RATE), dtype=np.float32)
    offset = 0
    def append(frames):
        nonlocal offset
        for frame in frames:
            block = frame.to_ndarray().ravel()[:len(voice)-offset]
            voice[offset:offset + len(block)] = block
            offset += len(block)
    step = engine.RATE * 5
    for i in range(0, count, step):
        _check(cancelled)
        part = source[i:i+step].astype(np.float32)
        part -= music[i:i+step]
        mono = (part[:, 0] + part[:, 1]) * (1 / 65536.)
        frame = av.AudioFrame.from_ndarray(mono.reshape(1, -1), format="fltp", layout="mono")
        frame.sample_rate = engine.RATE
        append(rate.resample(frame))
    append(rate.resample(None))
    if not len(voice) or offset < len(voice) - 2:
        raise EmptyVoice()
    return voice


def _windows(voice):
    """Prefer quiet breaks instead of cutting through a sung word. Keep absolute offsets."""
    import numpy as np
    tick = RATE // 50
    n = len(voice) // tick
    if n < 12:
        raise EmptyVoice()
    power = np.mean(np.square(voice[:n*tick].reshape(n, tick)), axis=1)
    reference = float(np.percentile(power, 98))
    if reference < 2e-7:
        reference = float(np.max(power))
    audible = np.flatnonzero(power > max(2e-7, reference * .002))
    if len(audible) < 8:
        raise EmptyVoice()
    # For long instrumental passages do not ask the decoder to invent words.
    gaps = np.flatnonzero(np.diff(audible) >= 105) + 1
    pieces = np.split(audible, gaps)
    runs = []
    for indices in pieces:
        if len(indices) < 6:
            continue
        first = max(0, int(indices[0]) - 18)
        last = min(n, int(indices[-1]) + 20)
        if runs and last - runs[-1][0] <= 1430 and first - runs[-1][1] < 190:
            first = runs.pop()[0]
        runs.append((first, last))
    quiet = np.convolve(power, np.ones(9) / 9, mode="same")
    spans = []
    for a, b in runs:
        while b - a > 1460:
            left = a + 880
            right = min(a + 1400, b - 100)
            cut = left + int(np.argmin(quiet[left:right]))
            spans.append((a*tick, cut*tick))
            a = cut
        if b-a > 7:
            spans.append((a*tick, b*tick))
    if not spans:
        raise EmptyVoice()
    return spans


def _words(segments, offset, duration, cancelled):
    """Exclude silence captions and reject unreliable decoder loops, never fill gaps."""
    result = []
    for segment in segments:
        _check(cancelled)
        if (segment.avg_logprob < -1.15 or segment.no_speech_prob > .90
                or (segment.no_speech_prob > .52 and segment.avg_logprob < -.62)
                or segment.compression_ratio > 3.3):
            continue
        if re.search(r"субтитр(?:ы|ов)|редактор субтитров|продолжение следует|"
                     r"спасибо за просмотр|thanks for watching|subtitles? by|amara\.org",
                     segment.text, re.I):
            continue
        candidates = []
        for w in segment.words or ():
            label = w.word.replace("|", "").strip()
            if not label or not any(c.isalnum() for c in label):
                continue
            if not all(math.isfinite(x) for x in (w.start, w.end, w.probability)):
                continue
            a, b = max(0., float(w.start)), min(float(w.end), duration)
            # A very short preposition can land exactly on its neighbour.
            # Let the aligner share that interval rather than dropping the word.
            if a >= duration or b < a or w.probability < .025:
                continue
            candidates.append(dict(word=label, start=offset+a, end=offset+b,
                                   probability=float(w.probability)))
        if candidates and sum(w["probability"] for w in candidates) / len(candidates) >= .28:
            result.extend(candidates)
    return result


def recognize(voice, language, update, cancelled):
    if language not in LANGUAGES:
        raise ValueError("Unsupported language")
    import numpy as np
    from studio_syllables import align
    _check(cancelled)
    windows = _windows(voice)
    total = sum(end-start for start, end in windows)
    selected = None if language == "auto" else language
    words, processed = [], 0
    update(46, "Загружаю распознавание речи")
    model = _acquire()
    try:
        for start, end in windows:
            _check(cancelled)
            update(50 + int(44 * processed / total), "Распознаю слова")
            chunk = voice[start:end]
            chunk = chunk * min(8., .90 / max(float(np.max(np.abs(chunk))), .001))
            segments, info = model.transcribe(
                chunk, task="transcribe", language=selected, word_timestamps=True,
                beam_size=5, condition_on_previous_text=False, temperature=0.0,
                vad_filter=False, max_initial_timestamp=2., without_timestamps=False,
            )
            decoded = _words(segments, start/RATE, (end-start)/RATE, cancelled)
            if decoded:
                words.extend(decoded)
                if not selected and info.language_probability >= .60:
                    selected = info.language
            processed += end-start
    finally:
        _idle()
    _check(cancelled)
    if not words:
        raise EmptyVoice()
    update(96, "Расставляю слоги")
    lang = selected or info.language
    result = align(words, voice, round(len(voice)*1000/RATE), language=lang)
    if not result["marks"] or not result["text"].strip():
        raise EmptyVoice()
    if len(result["text"]) > 30000:
        raise ValueError("Text is too long")
    result.update(language=lang, word_count=len(result["text"].split()))
    _check(cancelled)
    return result

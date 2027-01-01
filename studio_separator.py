"""Offline, opt-in Studio instrumental rendering. No downloads or audio files.

UVR MDX Inst HQ 3. Parameters for UVR key 55657dd70583b0fedfba5f67df11d711
https://raw.githubusercontent.com/TRvlvr/application_data/main/mdx_model_data/model_data.json
https://github.com/TRvlvr/model_repo/releases/download/all_public_uvr_models/UVR-MDX-NET-Inst_HQ_3.onnx
"""
from __future__ import annotations

import hashlib
from pathlib import Path
import struct
from threading import Lock

RATE = 44100
MAX_WAV = 44 + 4 * RATE * 600
WEIGHTS = "UVR-MDX-NET-Inst_HQ_3.onnx"
DIGEST = "317554b07fe1ea5279a77f2b1520a41ea4b93432560c4ffd08792c30fddf9adc"
HOP, FFT, STEPS = 1024, 6144, 256
BLOCK = HOP * (STEPS - 1)
PAD = 16 * HOP
WIDTH = BLOCK - 2 * PAD
OVERLAP = 32 * HOP
STRIDE = WIDTH - OVERLAP
HEADER = struct.Struct("<4sI4s4sIHHIIHH4sI")
_session = None
_init_lock = Lock()


class Stopped(Exception):
    pass


def frames(header, size):
    if not 44 < size <= MAX_WAV or size % 4 or len(header) != 44 or HEADER.unpack(header) != (
        b"RIFF", size - 8, b"WAVE", b"fmt ", 16, 1, 2, RATE, RATE * 4, 4, 16, b"data", size - 44
    ):
        raise ValueError("Нужна декодированная стереозапись до 10 минут.")
    return (size - 44) // 4


def get_model(path):
    global _session
    with _init_lock:
        if _session is None:
            raw = Path(path).read_bytes()
            if hashlib.sha256(raw).hexdigest() != DIGEST:
                raise RuntimeError("Unexpected local separator model")
            import onnxruntime as ort
            options = ort.SessionOptions()
            options.intra_op_num_threads = 4
            options.inter_op_num_threads = 1
            options.add_session_config_entry("session.intra_op.allow_spinning", "0")
            options.enable_mem_pattern = True
            devices = []
            if "DmlExecutionProvider" in ort.get_available_providers():
                try:
                    devices = [ep.device.metadata for ep in ort.get_ep_devices()
                               if ep.ep_name == "DmlExecutionProvider" and ep.device.metadata.get("Discrete") == "1"]
                except (AttributeError, RuntimeError):
                    pass
            if devices:
                options.enable_mem_pattern = False
                options.execution_mode = ort.ExecutionMode.ORT_SEQUENTIAL
                provider = ("DmlExecutionProvider", {"device_id": devices[0]["DxgiAdapterNumber"]})
                try:
                    _session = ort.InferenceSession(raw, sess_options=options, providers=[provider, "CPUExecutionProvider"])
                except (RuntimeError, ValueError, OSError):
                    pass
            if _session is None:
                _session = ort.InferenceSession(raw, sess_options=options, providers=["CPUExecutionProvider"])
        return _session


def _estimate(x, predict, window, scale, twice, check):
    import numpy as np
    windows = np.lib.stride_tricks.sliding_window_view(x, FFT, axis=1)[:, ::HOP]
    spec = np.fft.rfft(windows * window, axis=-1).astype(np.complex64, copy=False)
    # MDX expects real and imaginary planes interleaved by channel.
    packed = np.stack([spec.real, spec.imag], axis=1).reshape(4, STEPS, -1)
    packed = np.ascontiguousarray(packed[None, :, :, :-1].swapaxes(-2, -1))
    packed[:, :, :3, :] = 0
    y = predict(packed)
    check()
    if twice:
        y -= predict(-packed)
        y *= .5
        check()
    spec[:, :, :-1] = (y[0, 0::2] + 1j*y[0, 1::2]).swapaxes(-2, -1)
    spec[:, :, -1] = 0
    decoded = np.fft.irfft(spec, n=FFT, axis=-1).astype(np.float32, copy=False)
    decoded *= window
    # Each group of FFT/HOP frames is disjoint within one hop.
    out = np.zeros_like(x)
    for step in range(FFT // HOP):
        out[:, step*HOP:(step+STEPS)*HOP] += decoded[:, :, step*HOP:(step+1)*HOP].reshape(2, -1)
    start = PAD + FFT // 2
    return out[:, start:start+WIDTH] * scale


def instrumental(wav, model_path, progress, cancelled, *, twice=False):
    """Return WAV with the exact input sample count. Bound working memory per window."""
    count = frames(wav[:44], len(wav))

    def check():
        if cancelled():
            raise Stopped()

    check()
    progress(3)
    import numpy as np
    model = get_model(model_path)
    check()
    progress(6)
    source = np.frombuffer(wav, dtype="<i2", offset=44).reshape((-1, 2))
    result = bytearray(len(wav))
    result[:44] = wav[:44]
    output = np.frombuffer(result, dtype="<i2", offset=44).reshape((-1, 2))
    window = np.hanning(FFT + 1)[:-1].astype(np.float32)
    scale = np.float32(1.022 / ((window * window).sum() / HOP))
    fade = (.5 - .5*np.cos(np.linspace(0, np.pi, OVERLAP))).astype(np.float32)
    tail = None
    def predict(data):
        return model.run(["output"], {"input": data})[0]

    for start in range(0, count, STRIDE):
        check()
        left = start - PAD - FFT // 2
        right = left + BLOCK + FFT
        lo, hi = max(0, left), min(count, right)
        x = np.zeros((2, BLOCK + FFT), dtype=np.float32)
        x[:, lo-left:hi-left] = source[lo:hi].T
        x *= 1/32768
        if x.any():
            chunk = _estimate(x, predict, window, scale, twice, check)
        else:
            chunk = np.zeros((2, WIDTH), dtype=np.float32)
        if not np.isfinite(chunk).all():
            raise ValueError("Не удалось обработать звук.")
        if tail is not None:
            chunk[:, :OVERLAP] *= fade
            chunk[:, :OVERLAP] += tail
        end = min(count, start + WIDTH)
        if end < count:
            tail = chunk[:, STRIDE:] * (1 - fade)
            end = start + STRIDE
        pcm = chunk[:, :end-start].T * 32768
        output[start:end] = np.rint(np.clip(pcm, -32768, 32767))
        progress(6 + 93 * end // count)
        if end == count:
            break
    check()
    return result

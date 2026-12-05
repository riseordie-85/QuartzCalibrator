"""The speech model: fetched on first use, once, and kept beside Calibrator."""

from __future__ import annotations

import os
import urllib.request
from typing import Callable

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MODEL_DIR = os.path.join(HERE, "models", "wav2vec2-base-960h")
# facebook/wav2vec2-base-960h (Apache 2.0), as converted to ONNX for Transformers.js.
_SOURCE = "https://huggingface.co/Xenova/wav2vec2-base-960h/resolve/main/onnx/"
FILES = {"model_quantized.onnx": 95_286_046, "model.onnx": 377_887_594}


def needed(gpu: bool) -> str:
    """The processor gets the small, quick model; a graphics card the full one."""
    return "model.onnx" if gpu else "model_quantized.onnx"


def have(name: str) -> bool:
    path = os.path.join(MODEL_DIR, name)
    return os.path.exists(path) and os.path.getsize(path) == FILES[name]


def fetch(name: str, progress: Callable[[float], None] | None = None) -> None:
    """Downloads one model file, reporting how far along it is (0 to 1)."""
    if have(name):
        return
    os.makedirs(MODEL_DIR, exist_ok=True)
    target = os.path.join(MODEL_DIR, name)
    partial = target + ".part"
    request = urllib.request.Request(_SOURCE + name, headers={"User-Agent": "QuartzCalibrator"})
    with urllib.request.urlopen(request, timeout=60) as response, open(partial, "wb") as out:
        total = int(response.headers.get("Content-Length") or FILES[name])
        got = 0
        while True:
            block = response.read(1 << 20)
            if not block:
                break
            out.write(block)
            got += len(block)
            if progress:
                progress(min(got / total, 1.0))
    os.replace(partial, target)

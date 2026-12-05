"""Hears the words in the audio, with when each one is said.

Uses wav2vec2 (facebook/wav2vec2-base-960h, Apache 2.0), a speech model trained on LibriSpeech,
which is itself made from audiobooks. It runs through ONNX Runtime: on an NVIDIA card or any
graphics card on Windows when there is one, on Apple's chips on a Mac, and on the processor
anywhere else. It spells out letters rather than looking words up, so made-up names still come
through close enough to match.
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from typing import Callable, Iterable, Iterator

import numpy as np

from .audio import RATE

FRAME_MS = 20  # One model step is 320 samples at 16 kHz.
_CONTEXT = RATE  # A second of sound either side of each piece, so words at the edges come out whole.


@dataclass
class Heard:
    """A word as heard: its spelling, and when it starts and ends in its file."""

    text: str
    start_ms: int
    end_ms: int


def _providers(prefer_gpu: bool) -> list[str]:
    import onnxruntime as ort

    available = ort.get_available_providers()
    wanted = ["CUDAExecutionProvider", "DmlExecutionProvider", "CoreMLExecutionProvider"] if prefer_gpu else []
    return [p for p in wanted if p in available] + ["CPUExecutionProvider"]


class Ears:
    """The speech model, loaded once for the whole book."""

    def __init__(self, model_dir: str, prefer_gpu: bool = True, threads: int | None = None) -> None:
        self.model_dir = model_dir
        self.threads = threads
        self._load(prefer_gpu)
        vocab = json.load(open(os.path.join(model_dir, "vocab.json"), encoding="utf-8"))
        self.vocab = vocab
        self.labels = {i: t for t, i in vocab.items()}
        self.blank = vocab.get("<pad>", 0)
        self.space = vocab.get("|", 4)

    def _load(self, prefer_gpu: bool) -> None:
        import onnxruntime as ort

        model_dir, threads = self.model_dir, self.threads
        providers = _providers(prefer_gpu)
        self.on_gpu = providers[0] != "CPUExecutionProvider"
        # The smaller, faster quantized model suits processors; graphics cards want the full one.
        name = "model.onnx" if self.on_gpu else "model_quantized.onnx"
        path = os.path.join(model_dir, name)
        if not os.path.exists(path):
            path = os.path.join(model_dir, "model_quantized.onnx" if self.on_gpu else "model.onnx")
        options = ort.SessionOptions()
        if threads:
            options.intra_op_num_threads = threads
        try:
            self.session = ort.InferenceSession(path, options, providers=providers)
        except Exception:
            if not self.on_gpu:
                raise
            return self._load(prefer_gpu=False)
        self.input = self.session.get_inputs()[0].name
        self.device = {"CUDA": "NVIDIA graphics card", "Dml": "graphics card", "CoreML": "Apple chip", "CPU": "processor"}.get(
            providers[0].replace("ExecutionProvider", ""), providers[0])

    def _run(self, window: np.ndarray) -> np.ndarray:
        x = (window - window.mean()) / np.sqrt(window.var() + 1e-7)
        feed = {self.input: x.astype(np.float32)[None, :]}
        try:
            return self.session.run(None, feed)[0][0]
        except Exception:
            if not self.on_gpu:
                raise
            # Some graphics cards can't run every part of the model: the processor always can.
            self._load(prefer_gpu=False)
            return self.session.run(None, feed)[0][0]

    def _frames(self, window: np.ndarray) -> np.ndarray:
        """The model's best letter for every 20 ms of [window]."""
        return self._run(window).argmax(axis=-1)

    def log_probs(self, window: np.ndarray) -> np.ndarray:
        """How likely each letter is, for every 20 ms of [window], as log probabilities."""
        logits = self._run(window).astype(np.float64)
        top = logits.max(axis=-1, keepdims=True)
        return logits - top - np.log(np.exp(logits - top).sum(axis=-1, keepdims=True))

    def letters(self, pieces: Iterable[np.ndarray]) -> Iterator[int]:
        """The best letter for every 20 ms of a whole file, given in pieces."""
        previous = np.zeros(0, dtype=np.float32)
        iterator = iter(pieces)
        current = next(iterator, None)
        while current is not None:
            following = next(iterator, None)
            left = previous[-_CONTEXT:]
            right = following[:_CONTEXT] if following is not None else np.zeros(0, dtype=np.float32)
            window = np.concatenate([left, current, right])
            frames = self._frames(window)
            skip = len(left) // 320
            keep = int(round(len(current) / 320))
            yield from frames[skip:skip + keep].tolist()
            previous, current = current, following

    def hear(self, pieces: Iterable[np.ndarray], progress: Callable[[int], None] | None = None) -> list[Heard]:
        """The words in a file, with when each is said."""
        words: list[Heard] = []
        spelling: list[str] = []
        start = end = 0
        last = self.blank
        for frame, label in enumerate(self.letters(pieces)):
            if progress and frame % 1500 == 0:
                progress(frame * FRAME_MS)
            if label == last:
                if label not in (self.blank, self.space) and spelling:
                    end = frame
                continue
            last = label
            if label == self.blank:
                continue
            if label == self.space:
                if spelling:
                    words.append(Heard("".join(spelling).lower(), start * FRAME_MS, (end + 1) * FRAME_MS))
                    spelling = []
                continue
            if not spelling:
                start = frame
            spelling.append(self.labels.get(label, ""))
            end = frame
        if spelling:
            words.append(Heard("".join(spelling).lower(), start * FRAME_MS, (end + 1) * FRAME_MS))
        return words

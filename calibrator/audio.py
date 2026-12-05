"""Finds an audiobook's files in the order Quartz Lore plays them, and reads them as plain sound."""

from __future__ import annotations

import os
import re
from dataclasses import dataclass
from typing import Iterator

import numpy as np

AUDIO = {"m4b", "m4a", "mp3", "aac", "ogg", "oga", "opus", "flac", "wav", "wma", "mka"}
_DISC = re.compile(r"^(cd|disc|disk|part)\s*\d+.*$", re.IGNORECASE)
RATE = 16_000


def _natural_cmp(a: str, b: str) -> int:
    """Exactly Lore's naturalCompare: part by part, then the shorter name first."""
    ra = re.findall(r"\d+|\D+", a.lower())
    rb = re.findall(r"\d+|\D+", b.lower())
    for x, y in zip(ra, rb):
        if x[0].isdigit() and y[0].isdigit():
            xs, ys = x.lstrip("0"), y.lstrip("0")
            c = (len(xs) > len(ys)) - (len(xs) < len(ys)) or (xs > ys) - (xs < ys)
        else:
            c = (x > y) - (x < y)
        if c:
            return c
    return (len(ra) > len(rb)) - (len(ra) < len(rb))


def _sorted(names: list[str]) -> list[str]:
    from functools import cmp_to_key

    return sorted(names, key=cmp_to_key(_natural_cmp))


def _is_audio(name: str) -> bool:
    return not name.startswith(".") and name.rsplit(".", 1)[-1].lower() in AUDIO


def audio_files(path: str) -> list[str]:
    """The book's files, as Lore lists them: a single file, or a folder's files then its disc folders'."""
    if os.path.isfile(path):
        return [path]
    names = _sorted([n for n in os.listdir(path) if not n.startswith(".")])
    files = [os.path.join(path, n) for n in names if _is_audio(n) and os.path.isfile(os.path.join(path, n))]
    for n in names:
        sub = os.path.join(path, n)
        if os.path.isdir(sub) and _DISC.match(n):
            inner = _sorted(os.listdir(sub))
            files += [os.path.join(sub, m) for m in inner if _is_audio(m) and os.path.isfile(os.path.join(sub, m))]
    return files


@dataclass
class Track:
    path: str
    name: str
    duration_ms: int


def read_track(path: str, chunk_seconds: float = 30.0) -> Iterator[np.ndarray]:
    """The file's sound at 16 kHz, one channel, a piece at a time, so a long book never sits in memory."""
    import av

    want = int(chunk_seconds * RATE)
    with av.open(path) as container:
        stream = container.streams.audio[0]
        resampler = av.AudioResampler(format="flt", layout="mono", rate=RATE)
        pending: list[np.ndarray] = []
        have = 0
        for packet in container.demux(stream):
            for frame in packet.decode():
                for out in resampler.resample(frame):
                    samples = out.to_ndarray().reshape(-1)
                    pending.append(samples)
                    have += samples.size
                    if have >= want:
                        joined = np.concatenate(pending)
                        yield joined[:want]
                        rest = joined[want:]
                        pending, have = ([rest] if rest.size else []), rest.size
        for out in resampler.resample(None):
            samples = out.to_ndarray().reshape(-1)
            pending.append(samples)
        if pending:
            joined = np.concatenate(pending)
            if joined.size:
                yield joined


def read_slices(path: str, ranges: list[tuple[int, int]]) -> list[np.ndarray]:
    """Pieces of a file's sound, by sample ranges (sorted), reading the file once from the start."""
    out: list[list[np.ndarray]] = [[] for _ in ranges]
    at = 0
    last = max((b for _, b in ranges), default=0)
    for chunk in read_track(path):
        end = at + chunk.size
        for k, (a, b) in enumerate(ranges):
            if a < end and b > at:
                out[k].append(chunk[max(a - at, 0):min(b - at, chunk.size)])
        at = end
        if at >= last:
            break
    return [np.concatenate(p) if p else np.zeros(0, dtype=np.float32) for p in out]


def quick_duration_ms(path: str) -> int:
    """How long a file plays, from its header, without decoding it."""
    import av

    try:
        with av.open(path) as container:
            if container.duration:
                return int(container.duration / 1000)
            stream = container.streams.audio[0]
            if stream.duration and stream.time_base:
                return int(stream.duration * stream.time_base * 1000)
    except Exception:
        pass
    return 0

"""Puts it all together: the book's words, the audiobook's words, and the map between them."""

from __future__ import annotations

import json
import os
import time
from dataclasses import dataclass
from typing import Callable

from .audio import Track, audio_files, read_slices, read_track
from .force import align, spell
from .epub import Book, read_book, sentences_of, words_of
from .match import match
from .speech import FRAME_MS, Ears, Heard

FORMAT = "quartz-readalong"
VERSION = 1

# What was heard in each audio file is kept on this computer, so running a book again (say,
# with a corrected EPUB) skips the listening. Keyed by the file's path, size and date.
_CACHE = os.path.join(os.path.expanduser("~"), ".cache", "calibrator")


def _cache_file(path: str) -> str:
    import hashlib

    st = os.stat(path)
    key = f"{os.path.abspath(path)}|{st.st_size}|{int(st.st_mtime)}|v1"
    return os.path.join(_CACHE, hashlib.sha1(key.encode()).hexdigest() + ".json")


def _remembered(path: str):
    try:
        data = json.load(open(_cache_file(path), encoding="utf-8"))
        return [Heard(t, a, b) for t, a, b in data["words"]], data["duration_ms"]
    except (OSError, ValueError, KeyError):
        return None


def _remember(path: str, words, duration_ms: int) -> None:
    try:
        os.makedirs(_CACHE, exist_ok=True)
        with open(_cache_file(path), "w", encoding="utf-8") as f:
            json.dump({"duration_ms": duration_ms, "words": [[w.text, w.start_ms, w.end_ms] for w in words]}, f)
    except OSError:
        pass


@dataclass
class Result:
    path: str
    sentences: int
    timed: int
    matched_share: float
    seconds: float
    audio_seconds: float
    device: str


def calibrate(
    epub_path: str,
    audio_path: str,
    model_dir: str,
    out_path: str | None = None,
    prefer_gpu: bool = True,
    say: Callable[[str], None] = print,
) -> Result:
    began = time.time()
    book: Book = read_book(epub_path)
    say(f"Book: {book.title or os.path.basename(epub_path)}, {len(book.chapters)} chapter files")
    files = audio_files(audio_path)
    if not files:
        raise SystemExit("No audio files found there.")
    say(f"Audiobook: {len(files)} file{'s' if len(files) != 1 else ''}")

    ears = Ears(model_dir, prefer_gpu=prefer_gpu)
    say(f"Listening on: {ears.device}")

    # Every heard word, with which file it's in and when.
    heard_text: list[str] = []
    heard_where: list[tuple[int, int, int]] = []  # file, start ms, end ms
    tracks: list[Track] = []
    for fi, path in enumerate(files):
        name = os.path.basename(path)
        samples = 0

        def counted(pieces):
            nonlocal samples
            for p in pieces:
                samples += p.size
                yield p

        def progress(ms, fi=fi, name=name):
            say(f"  {name}: {ms // 60000}:{ms // 1000 % 60:02d}")

        cached = _remembered(path)
        if cached:
            words, duration_ms = cached
            say(f"  {name}: already listened to")
        else:
            words = ears.hear(counted(read_track(path)), progress)
            duration_ms = int(samples * 1000 / 16000)
            _remember(path, words, duration_ms)
        tracks.append(Track(path, name, duration_ms))
        for w in words:
            heard_text.append(w.text)
            heard_where.append((fi, w.start_ms, w.end_ms))
        say(f"  {name}: {len(words)} words heard")

    book_words = words_of(book)
    lined_up = match([w.norm for w in book_words], heard_text)
    matched = sum(1 for m in lined_up if m is not None)
    say(f"Matched {matched} of {len(book_words)} book words")

    # Only chapter files that were really narrated get times: a good share of their words heard.
    # That leaves out what an audiobook skips, like a contents page, a copyright page or a
    # publisher's header, however many of their words also turn up somewhere in the narration.
    by_chapter: dict[int, list[int]] = {}
    for i, w in enumerate(book_words):
        by_chapter.setdefault(w.chapter, []).append(i)
    narrated = {
        ci for ci, idx in by_chapter.items()
        if sum(1 for i in idx if lined_up[i] is not None) >= max(3, 0.3 * len(idx))
    }

    def whole_ms(fi: int, ms: int) -> int:
        return sum(t.duration_ms for t in tracks[:fi]) + ms

    # Forced alignment: each misheard stretch between two matched words is heard again, told
    # the book's words for it, and only asked when each starts.
    jobs: dict[int, list[tuple[int, int, list[int]]]] = {}
    for ci in narrated:
        known = [i for i in by_chapter[ci] if lined_up[i] is not None]
        for i0, i1 in zip(known, known[1:]):
            if i1 - i0 < 2:
                continue
            f0, _, after = heard_where[lined_up[i0]]
            f1, before, _ = heard_where[lined_up[i1]]
            if f0 == f1 and 0 < before - after <= 30_000:
                jobs.setdefault(f0, []).append((after, before, list(range(i0 + 1, i1))))
    forced: dict[int, tuple[int, int]] = {}
    if jobs:
        say(f"Aligning {sum(len(j) for j in jobs.values())} misheard stretches")
    margin = 1000
    for fi, file_jobs in jobs.items():
        file_jobs.sort()
        ranges = [(max(0, a - margin) * 16, (b + margin) * 16) for a, b, _ in file_jobs]
        for (a, b, idx), window, (w0, _) in zip(file_jobs, read_slices(files[fi], ranges), ranges):
            if window.size < 16_000:
                continue
            probs = ears.log_probs(window)
            lead = (a * 16 - w0) // 320
            probs = probs[lead:lead + (b - a) // FRAME_MS]
            tokens, firsts = spell([book_words[i].norm for i in idx], ears.vocab)
            path = align(probs, tokens, ears.blank)
            if path is None:
                continue
            for i, f in zip(idx, firsts):
                if f >= 0:
                    forced[i] = (fi, a + path[f] * FRAME_MS)
    if forced:
        say(f"Placed {len(forced)} more words by forced alignment")

    # A time for each book word in a narrated file: its own when matched, or in proportion
    # between the matched words either side of it in the same file.
    times: list[tuple[int, int] | None] = [None] * len(book_words)  # audio file, ms
    for ci in narrated:
        known = [
            (i, heard_where[lined_up[i]] if lined_up[i] is not None else (*forced[i], forced[i][1]))
            for i in by_chapter[ci] if lined_up[i] is not None or i in forced
        ]
        for i, (fi, ms, _) in known:
            times[i] = (fi, ms)
        for (i0, (f0, s0, _)), (i1, (f1, s1, _)) in zip(known, known[1:]):
            a, b = whole_ms(f0, s0), whole_ms(f1, s1)
            if b < a:
                continue
            for k in range(i0 + 1, i1):
                at = a + (b - a) * (k - i0) / (i1 - i0)
                fi = f0
                while fi + 1 < len(tracks) and at >= whole_ms(fi + 1, 0):
                    fi += 1
                times[k] = (fi, int(at - whole_ms(fi, 0)))
    matched_flags = [m is not None or i in forced for i, m in enumerate(lined_up)]

    # Sentences, each timed by its first word; kept when enough of its words were really heard.
    word_starts = {}
    for i, w in enumerate(book_words):
        word_starts.setdefault(w.chapter, []).append((w.start, i))
    rows = []
    sentences = sentences_of(book)
    for s in sentences:
        inside = [i for start, i in word_starts.get(s.chapter, []) if s.start <= start < s.end]
        timed = [i for i in inside if times[i] is not None]
        if not timed:
            continue
        sure = sum(1 for i in inside if matched_flags[i]) / len(inside)
        fi, ms = times[timed[0]]
        chapter = book.chapters[s.chapter]
        rows.append([
            s.chapter,
            chapter.utf16[s.start],
            chapter.utf16[s.end - 1] + 1,
            fi,
            ms,
            round(sure, 2),
        ])

    out = {
        "format": FORMAT,
        "version": VERSION,
        "made_by": "Calibrator",
        "book": {"title": book.title, "author": book.author, "sha256": book.sha256, "file": os.path.basename(epub_path)},
        "chapters": [c.href for c in book.chapters],
        "audio": [{"name": t.name, "duration_ms": t.duration_ms} for t in tracks],
        "sentence_fields": ["chapter", "start", "end", "file", "ms", "sure"],
        "sentences": rows,
    }
    out_path = out_path or os.path.splitext(epub_path)[0] + ".readalong.json"
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, separators=(",", ":"))
    seconds = time.time() - began
    audio_seconds = sum(t.duration_ms for t in tracks) / 1000
    say(f"Wrote {out_path}: {len(rows)} sentences timed, in {seconds:.0f} s for {audio_seconds / 60:.0f} min of audio")
    return Result(out_path, len(sentences), len(rows), matched / max(len(book_words), 1), seconds, audio_seconds, ears.device)

# Quartz Calibrator

Lines up an ebook with its audiobook, sentence by sentence, for Quartz Reader's Read-Along.

Point it at an EPUB and the matching audiobook (one file or its folder). It listens to the
audiobook once on your own computer, works out when every sentence is said, and writes a small
`.readalong.json` next to the EPUB. Put that file beside the EPUB in Quartz Reader's library
folder, and while Quartz Lore plays the audiobook, Reader highlights each sentence as it's read
and turns pages right on time.

Nothing is uploaded anywhere: the audio, the book and the map all stay on your computer and
your phone.

## How it works

1. **Reads the book** the way Quartz Reader shows it, counting each chapter's text exactly as the
   reader does on the phone, so a place worked out here lands on the same letter there.
2. **Listens** with a speech model (wav2vec2, trained on audiobooks) through ONNX Runtime: on a
   graphics card when there is one, on the processor anywhere else. Long books are read a
   piece at a time, so it fits in a few GB of memory.
3. **Matches** what it heard to the book, starting from runs of words that only appear once in
   each, then word by word between them. Credits, "Chapter one" and pages the narrator skips
   are left out.
4. **Forced alignment** for the stretches the model misheard: it listens to just that stretch
   again, is told the book's words for it, and works out when each one starts.
5. **Remembers** what it heard in each audio file, so running a book again (say, with a
   corrected EPUB) takes seconds.

## Running it

```
python -m calibrator BOOK.epub AUDIOBOOK [--out FILE] [--cpu]
```

The audio files are taken in the same order Quartz Lore plays them.

## The map

```json
{
  "format": "quartz-readalong", "version": 1,
  "book": {"title": "...", "author": "...", "sha256": "...", "file": "BOOK.epub"},
  "chapters": ["OEBPS/chapter-1.xhtml", "..."],
  "audio": [{"name": "01.mp3", "duration_ms": 640000}],
  "sentence_fields": ["chapter", "start", "end", "file", "ms", "sure"],
  "sentences": [[0, 120, 245, 0, 108000, 1.0]]
}
```

Each sentence is its chapter file (index into `chapters`), where it starts and ends in that
file's text (counted in UTF-16 units over the body's text nodes, leaving out scripts, styles
and whitespace-only nodes), the audio file it starts in (index into `audio`), when it starts
there in milliseconds, and how much of it was really heard rather than placed between its
neighbors (0 to 1).

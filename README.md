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

## Getting started

Download this folder (the green **Code** button, then **Download ZIP**) and unzip it anywhere.

- **Windows:** double-click **Quartz Calibrator.bat**. If Windows says it protected your PC,
  choose **More info**, then **Run anyway**.
- **Mac:** double-click **Quartz Calibrator.command**. The first time, macOS may say it's from an
  unknown developer: right-click it, choose **Open**, then **Open** again.
- **Linux and Steam Deck** (Desktop Mode): run **quartz-calibrator.sh**. On the Deck, right-click
  it and choose **Run in Konsole**. Where there's no app window support it opens in the browser.

The first start sets everything up inside the folder (Python and Calibrator's parts, about
300 MB), and the first calibration fetches the speech model (95 MB, or 378 MB to use a graphics
card). Nothing is installed anywhere else, and deleting the folder removes all of it.

### What it runs on

- **Windows:** any graphics card through DirectML, or the processor.
- **Mac:** Apple Silicon on macOS 14 or newer, and Intel Macs back to macOS 11.
- **Linux and Steam Deck:** the processor.

A graphics card takes minutes for a whole book; a processor longer, depending on the machine.
Either way it's once per book, and what it heard is kept, so running a book again takes seconds.

### From the command line

```
python -m calibrator BOOK.epub AUDIOBOOK [--out FILE] [--cpu]
```

The audio files are taken in the same order Quartz Lore plays them.

## Making a Read-Along map

1. **Start with a matching pair:** the EPUB you read in Quartz Reader and the audiobook you play
   in Quartz Lore, of the same book and edition. An abridged audiobook, or a different edition of
   the ebook, won't line up.
2. **Choose the ebook.** Drop the EPUB on the **Ebook** box, or click **Choose EPUB**.
3. **Choose the audiobook.** Drop its folder, or its one file, on the **Audiobook** box. Use the
   same files Quartz Lore plays: M4B, M4A, MP3, AAC, OGG, Opus, FLAC, WAV, WMA or MKA.
4. **Click Calibrate.** An 11-hour book takes about 10 minutes on a graphics card, and longer on
   the processor. You can cancel at any time.
5. **Check the result.** It shows how many sentences it timed and how much of the narration
   matched the book. A low match usually means the two are different editions.
6. **Put the map beside the book.** It's saved next to the EPUB as a `.readalong.json` named after
   it. Copy it to your phone, into the same folder as the EPUB in Quartz Reader's library folder.
7. **Read along.** Open the book in Quartz Reader and tap **Read-Along** beside the timeline.
   Quartz Lore starts playing, Reader says it's following sentence by sentence, and each
   sentence lights up as it's read.

Read-Along needs Quartz Reader and Quartz Lore both installed from
[the Quartz site](https://quartz.timcordova.com), and the audiobook in Lore's library. To jump the
audiobook somewhere else, select a sentence while reading along and choose **Listen from here**.
Copy-protected audiobooks, like Audible's AAX files, can't be read.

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

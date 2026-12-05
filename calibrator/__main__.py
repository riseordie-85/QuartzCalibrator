"""Calibrator: makes the Read-Along map for an ebook and its audiobook.

    python -m calibrator BOOK.epub AUDIOBOOK [--out FILE] [--cpu]

AUDIOBOOK is the audiobook's file, or its folder. The map is written next to the EPUB as
BOOK.readalong.json; put it beside the EPUB in Quartz Reader's library folder.
"""

from __future__ import annotations

import argparse
import os
import sys

from .calibrate import calibrate

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="calibrator", description="Make the Read-Along map for an ebook and its audiobook.")
    parser.add_argument("epub", help="the ebook (.epub)")
    parser.add_argument("audio", help="the audiobook: one file, or its folder")
    parser.add_argument("--out", help="where to write the map (default: next to the EPUB)")
    parser.add_argument("--cpu", action="store_true", help="use the processor even when there's a graphics card")
    parser.add_argument("--model", default=os.path.join(HERE, "models", "wav2vec2-base-960h"), help="the speech model's folder")
    args = parser.parse_args(argv)
    calibrate(args.epub, args.audio, args.model, args.out, prefer_gpu=not args.cpu)
    return 0


if __name__ == "__main__":
    sys.exit(main())

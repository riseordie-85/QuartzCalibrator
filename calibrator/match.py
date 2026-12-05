"""Lines up the words heard in the audio with the words of the book.

The speech model gets most words right and some wrong, the audiobook says things the ebook
doesn't (credits, "Chapter one", a disclaimer) and the ebook has things the audiobook skips
(contents, copyright pages). So this works from the surest matches outwards:

1. Runs of four words that appear exactly once in the book and once in what was heard are
   almost certainly the same place. These are the anchors.
2. Only anchors that keep moving forward in both are kept (the longest such chain).
3. Between two anchors, the words are matched one by one where they agree.
4. Book words left between matched ones get a time in proportion to where they sit.
"""

from __future__ import annotations

import bisect
from collections import Counter
from difflib import SequenceMatcher

N = 4


def _grams(words: list[str]) -> dict[tuple[str, ...], int]:
    counts = Counter(tuple(words[i:i + N]) for i in range(len(words) - N + 1))
    return {tuple(words[i:i + N]): i for i in range(len(words) - N + 1) if counts[tuple(words[i:i + N])] == 1}


def _longest_chain(pairs: list[tuple[int, int]]) -> list[tuple[int, int]]:
    """The longest run of pairs that go forward in both lists (pairs sorted by the first)."""
    tails: list[int] = []
    tail_at: list[int] = []
    previous = [-1] * len(pairs)
    for k, (_, b) in enumerate(pairs):
        i = bisect.bisect_left(tails, b)
        if i == len(tails):
            tails.append(b)
            tail_at.append(k)
        else:
            tails[i] = b
            tail_at[i] = k
        previous[k] = tail_at[i - 1] if i > 0 else -1
    chain = []
    k = tail_at[-1] if tail_at else -1
    while k >= 0:
        chain.append(pairs[k])
        k = previous[k]
    return chain[::-1]


def match(book: list[str], heard: list[str]) -> list[int | None]:
    """For each book word, the heard word it lines up with, or None."""
    book_grams = _grams(book)
    heard_grams = _grams(heard)
    pairs = sorted((h, book_grams[g]) for g, h in heard_grams.items() if g in book_grams)
    anchors = _longest_chain(pairs)

    result: list[int | None] = [None] * len(book)
    # Each anchor covers its four words; between anchors, match word by word.
    edges = [(-N, -N)] + anchors + [(len(heard), len(book))]
    for (h0, b0), (h1, b1) in zip(edges, edges[1:]):
        for k in range(N):
            if h0 >= 0 and b0 + k < len(book) and h0 + k < len(heard):
                result[b0 + k] = h0 + k
        hs, bs = h0 + N, b0 + N
        if hs >= h1 or bs >= b1:
            continue
        # Before the first anchor and after the last, only look a little way out: that's where
        # credits and front matter are, and a long reach would match stray words.
        if h0 < 0:
            hs, bs = max(hs, h1 - 400), max(bs, b1 - 400)
        if h1 >= len(heard):
            h1, b1 = min(h1, hs + 400), min(b1, bs + 400)
        matcher = SequenceMatcher(None, book[bs:b1], heard[hs:h1], autojunk=False)
        for block in matcher.get_matching_blocks():
            for k in range(block.size):
                result[bs + block.a + k] = hs + block.b + k
    return result

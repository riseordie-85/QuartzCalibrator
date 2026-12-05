"""Forced alignment: given the words, finds when each one is said.

Where the speech model misheard a stretch ("Dinah" as "dynam"), the matched words either side
still pin down where the stretch is. Here the model listens to just that stretch again and is
told what's said in it, from the book, and only works out when each of those words starts.
This is the standard CTC forced alignment (a Viterbi path through the model's letter
probabilities), written here in a few lines of NumPy.
"""

from __future__ import annotations

import numpy as np


def spell(words: list[str], vocab: dict[str, int]) -> tuple[list[int], list[int]]:
    """The letters to find, with "|" between words, and where each word's first letter is."""
    tokens: list[int] = []
    firsts: list[int] = []
    space = vocab.get("|")
    for n, word in enumerate(words):
        letters = [vocab[c] for c in word.upper() if c in vocab]
        if not letters:
            firsts.append(-1)
            continue
        if tokens and space is not None:
            tokens.append(space)
        firsts.append(len(tokens))
        tokens.extend(letters)
    return tokens, firsts


def align(log_probs: np.ndarray, tokens: list[int], blank: int) -> list[int] | None:
    """For each token, the first frame it's heard in, along the likeliest path; None if it can't fit."""
    frames, _ = log_probs.shape
    states = 2 * len(tokens) + 1
    if not tokens or frames < len(tokens):
        return None
    labels = np.full(states, blank, dtype=np.int64)
    labels[1::2] = tokens
    # A letter may be skipped to from two back when it's a different letter (no blank needed).
    can_skip = np.zeros(states, dtype=bool)
    can_skip[3::2] = labels[3::2] != labels[1:-2:2]

    neg = -1e30
    score = np.full(states, neg)
    score[0] = log_probs[0, blank]
    score[1] = log_probs[0, labels[1]]
    back = np.zeros((frames, states), dtype=np.int8)  # 0 stay, 1 from previous, 2 from two back
    for t in range(1, frames):
        stay = score
        step = np.concatenate([[neg], score[:-1]])
        skip = np.where(can_skip, np.concatenate([[neg, neg], score[:-2]]), neg)
        best = np.maximum(stay, np.maximum(step, skip))
        back[t] = np.where(best == stay, 0, np.where(best == step, 1, 2))
        score = best + log_probs[t, labels]
    end = states - 1 if score[states - 1] >= score[states - 2] else states - 2
    if score[end] <= neg / 2:
        return None
    # Walk back, noting the first frame of each letter.
    first = [0] * len(tokens)
    s = end
    for t in range(frames - 1, -1, -1):
        if s % 2 == 1:
            first[s // 2] = t
        move = back[t, s]
        s -= int(move)
    return first

"""Reads an EPUB's text the way Quartz Reader sees it on the page.

Reader finds a place in a chapter file by counting the characters of its text, one text node
after another inside <body>, leaving out scripts, styles and nodes that are only whitespace,
and counting the way JavaScript does (UTF-16 code units). Everything here counts the same way,
so a place worked out on the computer lands on the same letter on the phone.
"""

from __future__ import annotations

import hashlib
import posixpath
import re
import zipfile
from dataclasses import dataclass, field
from html.parser import HTMLParser
from urllib.parse import unquote
from xml.etree import ElementTree

# What JavaScript's String.trim() takes off, so "only whitespace" means the same thing.
_JS_SPACE = " \t\n\r\x0b\x0c             " \
    "    　﻿"

# Elements that end a line of text: a sentence never runs across one.
_BLOCKS = {
    "p", "div", "h1", "h2", "h3", "h4", "h5", "h6", "li", "ul", "ol", "blockquote", "br", "hr",
    "tr", "td", "th", "table", "section", "article", "header", "footer", "aside", "figure",
    "figcaption", "pre", "dd", "dt", "dl", "nav", "body",
}
_SKIP = {"script", "style"}


def js_length(text: str) -> int:
    """Length as JavaScript counts it: characters outside the basic plane count twice."""
    return len(text) + sum(1 for c in text if ord(c) > 0xFFFF)


@dataclass
class Chapter:
    """One chapter file of the book, in reading order."""

    href: str
    """Its path in the EPUB, as Readium names it (relative to the EPUB's root)."""
    text: str = ""
    """All its counted text nodes, one after another."""
    utf16: list[int] = field(default_factory=list)
    """For each character of [text], where it starts as JavaScript counts."""
    breaks: set[int] = field(default_factory=set)
    """Character positions in [text] where a block ends, so sentences stop there."""


class _TextNodes(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.in_body = False
        self.skipping = 0
        self.parts: list[str] = []
        self.length = 0
        self.breaks: set[int] = set()

    def handle_starttag(self, tag, attrs):
        tag = tag.lower().split(":")[-1]
        if tag == "body":
            self.in_body = True
        if tag in _SKIP:
            self.skipping += 1
        if tag in _BLOCKS:
            self.breaks.add(self.length)

    def handle_startendtag(self, tag, attrs):
        tag = tag.lower().split(":")[-1]
        if tag in _BLOCKS:
            self.breaks.add(self.length)

    def handle_endtag(self, tag):
        tag = tag.lower().split(":")[-1]
        if tag in _SKIP and self.skipping:
            self.skipping -= 1
        if tag in _BLOCKS:
            self.breaks.add(self.length)
        if tag == "body":
            self.in_body = False

    def handle_data(self, data):
        if not self.in_body or self.skipping or not data.strip(_JS_SPACE):
            return
        self.parts.append(data)
        self.length += len(data)


@dataclass
class Book:
    title: str
    author: str
    sha256: str
    chapters: list[Chapter]


def _opf_path(z: zipfile.ZipFile) -> str:
    root = ElementTree.fromstring(z.read("META-INF/container.xml"))
    for el in root.iter():
        if el.tag.endswith("rootfile") and el.get("full-path"):
            return el.get("full-path")
    raise ValueError("This EPUB has no package file.")


def read_book(path: str) -> Book:
    data = open(path, "rb").read()
    with zipfile.ZipFile(path) as z:
        opf_path = _opf_path(z)
        opf = ElementTree.fromstring(z.read(opf_path))
        base = posixpath.dirname(opf_path)

        def find_all(name):
            return [el for el in opf.iter() if el.tag.split("}")[-1] == name]

        title = next((el.text for el in find_all("title") if el.text), "") or ""
        author = next((el.text for el in find_all("creator") if el.text), "") or ""
        manifest = {el.get("id"): el for el in find_all("item")}
        chapters: list[Chapter] = []
        for ref in find_all("itemref"):
            item = manifest.get(ref.get("idref"))
            if item is None or "html" not in (item.get("media-type") or ""):
                continue
            href = posixpath.normpath(posixpath.join(base, unquote(item.get("href", ""))))
            try:
                raw = z.read(href).decode("utf-8", errors="replace")
            except KeyError:
                continue
            parser = _TextNodes()
            parser.feed(raw)
            parser.close()
            text = "".join(parser.parts)
            utf16: list[int] = []
            at = 0
            for c in text:
                utf16.append(at)
                at += 2 if ord(c) > 0xFFFF else 1
            chapters.append(Chapter(href, text, utf16, parser.breaks))
    return Book(title.strip(), author.strip(), hashlib.sha256(data).hexdigest(), chapters)


# ---- Words and sentences ------------------------------------------------------------------------

_APOSTROPHES = str.maketrans({"’": "'", "‘": "'", "ʼ": "'", "`": "'"})
_WORD = re.compile(r"[A-Za-zÀ-ɏ]+(?:'[A-Za-z]+)*")


def normalize(word: str) -> str:
    """A word as the speech model spells it: lower case, plain letters and apostrophes."""
    import unicodedata

    word = unicodedata.normalize("NFKD", word.translate(_APOSTROPHES))
    return "".join(c for c in word.lower() if "a" <= c <= "z" or c == "'").strip("'")


@dataclass
class Word:
    chapter: int
    start: int  # character in the chapter's text
    end: int
    norm: str


def words_of(book: Book) -> list[Word]:
    out: list[Word] = []
    for ci, chapter in enumerate(book.chapters):
        text = chapter.text.translate(_APOSTROPHES)
        # A heading's last word and the next paragraph's first are two words, with nothing between.
        cuts = sorted({0, len(text)} | {b for b in chapter.breaks if 0 < b < len(text)})
        for a, b in zip(cuts, cuts[1:]):
            for m in _WORD.finditer(text, a, b):
                norm = normalize(m.group())
                if norm:
                    out.append(Word(ci, m.start(), m.end(), norm))
    return out


_SENTENCE_END = re.compile(r"""[.!?…]+["'”’)\]]*(?=\s|$)""")
# Short words that end in a full stop without ending the sentence.
_ABBREVIATIONS = {
    "mr", "mrs", "ms", "dr", "st", "jr", "sr", "prof", "rev", "gen", "col", "capt", "lt", "sgt", "mt",
    "vs", "etc", "e.g", "i.e", "no", "vol", "fig", "approx", "inc", "ltd", "co",
}
_CLOSERS = "\"'”’)]"


def _ends_sentence(text: str, end: int) -> bool:
    """Whether the stop just before [end] ends a sentence, rather than an abbreviation like "Mr."."""
    i = end
    while i > 0 and text[i - 1] in _CLOSERS:
        i -= 1
    if i == 0 or text[i - 1] != "." or (i > 1 and text[i - 2] == "."):
        return True
    j = i - 1
    while j > 0 and (text[j - 1].isalpha() or text[j - 1] == "."):
        j -= 1
    word = text[j:i - 1].lower()
    # A single capital, as in "J. R. R. Tolkien", is an initial.
    return word not in _ABBREVIATIONS and not (len(word) == 1 and text[j].isupper())


@dataclass
class Sentence:
    chapter: int
    start: int
    end: int


def sentences_of(book: Book) -> list[Sentence]:
    """Each chapter's text cut into sentences, at sentence ends and wherever a block ends."""
    out: list[Sentence] = []
    for ci, chapter in enumerate(book.chapters):
        text = chapter.text
        cuts = sorted({0, len(text)} | {b for b in chapter.breaks if 0 < b < len(text)}
                      | {m.end() for m in _SENTENCE_END.finditer(text) if _ends_sentence(text, m.end())})
        for a, b in zip(cuts, cuts[1:]):
            # Leave out leading and trailing space, and pieces with no letters at all.
            piece = text[a:b]
            lead = len(piece) - len(piece.lstrip(_JS_SPACE))
            trail = len(piece) - len(piece.rstrip(_JS_SPACE))
            s, e = a + lead, b - trail
            if e > s and _WORD.search(text, s, e):
                out.append(Sentence(ci, s, e))
    return out

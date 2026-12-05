"""What the window shows about the chosen ebook and audiobook."""

from __future__ import annotations

import base64
import os
import posixpath
import zipfile
from urllib.parse import unquote
from xml.etree import ElementTree

from .audio import audio_files, quick_duration_ms
from .epub import _opf_path


def _tag(el) -> str:
    return el.tag.split("}")[-1]


def ebook(path: str) -> dict:
    """Title, author and cover (as a data URL) of an EPUB."""
    title, author, cover = os.path.splitext(os.path.basename(path))[0], "", None
    try:
        with zipfile.ZipFile(path) as z:
            opf_path = _opf_path(z)
            opf = ElementTree.fromstring(z.read(opf_path))
            base = posixpath.dirname(opf_path)
            els = list(opf.iter())
            title = next((e.text.strip() for e in els if _tag(e) == "title" and e.text), title)
            author = next((e.text.strip() for e in els if _tag(e) == "creator" and e.text), "")
            items = [e for e in els if _tag(e) == "item"]
            cover_id = next((e.get("content") for e in els if _tag(e) == "meta" and e.get("name") == "cover"), None)
            # Elements with no children count as false, so each try is checked against None.
            tries = (
                lambda e: "cover-image" in (e.get("properties") or ""),
                lambda e: e.get("id") == cover_id,
                lambda e: "cover" in (e.get("id") or "").lower() and (e.get("media-type") or "").startswith("image/"),
            )
            item = None
            for test in tries:
                item = next((e for e in items if test(e)), None)
                if item is not None:
                    break
            if item is not None:
                href = posixpath.normpath(posixpath.join(base, unquote(item.get("href", ""))))
                data = z.read(href)
                cover = f"data:{item.get('media-type') or 'image/jpeg'};base64," + base64.b64encode(data).decode()
    except Exception:
        pass
    return {"path": path, "title": title, "author": author, "cover": cover}


def audiobook(path: str) -> dict:
    """How many files the audiobook has, and how long it runs."""
    files = audio_files(path)
    total = sum(quick_duration_ms(f) for f in files)
    name = os.path.basename(path.rstrip("/\\"))
    if os.path.isfile(path):
        name = os.path.splitext(name)[0]
    return {"path": path, "name": name, "files": len(files), "duration_ms": total,
            "first": os.path.basename(files[0]) if files else None}

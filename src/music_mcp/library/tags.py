"""Reads the raw details stored inside one audio file. The only code that uses mutagen."""

from __future__ import annotations

from pathlib import Path

import mutagen

# The same detail has a different tag name in each file format:
# common name, WAV (raw ID3), WMA.
_TAG_KEYS = {
    "title": ("title", "TIT2", "Title"),
    "artist": ("artist", "TPE1", "Author"),
    "album": ("album", "TALB", "WM/AlbumTitle"),
    "genre": ("genre", "TCON", "WM/Genre"),
    "year": ("date", "TDRC", "WM/Year"),
}


def _tag(tags, keys: tuple[str, ...]) -> str:
    for key in keys:
        try:
            value = tags[key]
        except (KeyError, ValueError):
            continue
        value = getattr(value, "text", value)
        if isinstance(value, (list, tuple)):
            value = "/".join(str(item) for item in value)
        text = " ".join(str(value).replace("\x00", " ").split())
        if text:
            return text
    return ""


def read_tags(path: Path) -> tuple[dict[str, str], float]:
    """Return the tag texts (title, artist, album, genre, year) and the length in seconds.

    The texts are as stored in the file: nothing is repaired or cleaned here.
    """
    audio = mutagen.File(path, easy=True)
    if audio is None:
        raise ValueError("not a recognized audio file")
    tags = audio.tags if audio.tags is not None else {}
    texts = {name: _tag(tags, keys) for name, keys in _TAG_KEYS.items()}
    return texts, float(getattr(audio.info, "length", 0) or 0)

"""Cleaning and guessing song details. Works on text only and never opens a file."""

from __future__ import annotations

import re
from collections.abc import Mapping
from pathlib import PurePosixPath

from .models import SongInfo

_DASH = re.compile(r"\s+[-–—]\s+")
# A link, e-mail address or @name, with the punctuation before it.
_LINK = re.compile(r"[\s~|:–—-]*(?:https?://\S+|www\.\S+|[\w.+-]*@[\w.-]+)")


def repair_hebrew(text: str) -> str:
    """Fix Hebrew saved as Windows-1255 but read as Latin-1: 'ùìåí' -> 'שלום'."""
    words = re.findall(r"[A-Za-zÀ-ÿ]+", text)
    suspicious = [w for w in words if re.search(r"[À-ÿ]", w)]
    # In broken Hebrew, words consist only of the codes of Hebrew letters.
    # In real French or Spanish, accented letters are mixed with plain ones.
    if not any(len(w) > 1 for w in suspicious):
        return text
    if not all(re.fullmatch(r"[à-ú]+", w) for w in suspicious):
        return text
    for encoding in ("latin-1", "cp1252"):
        try:
            return text.encode(encoding).decode("cp1255")
        except UnicodeError:
            continue
    return text


def clean_name(text: str, ignored: frozenset[str]) -> str:
    """Remove links and ignored names from 'Artist/Download site'."""
    parts = [part.strip() for part in _LINK.sub("", text).split("/")]
    return "/".join(p for p in parts if p and p.casefold() not in ignored)


def split_artists(artist: str) -> set[str]:
    """The separate names in 'A & B', 'A, B' or 'A/B'."""
    return {name.strip().casefold() for name in re.split(r"[/,&]", artist)} - {""}


def guess_from_path(rel_path: str) -> SongInfo:
    """Guess details from 'Artist - Title.mp3' and from the folder names."""
    path = PurePosixPath(rel_path)
    name = path.stem
    if " " not in name:
        name = re.sub(r"_{2,}", " - ", name).replace("_", " ")
    name = re.sub(r"^\d{1,3}\s*[-.)]\s+", "", name)  # track number
    name = re.sub(r"\s+mp3$", "", name, flags=re.IGNORECASE)
    name = " ".join(name.split()) or path.stem

    folders = path.parts[:-1]
    artist = folders[-2] if len(folders) > 1 else folders[0] if folders else ""
    album = folders[-1] if len(folders) > 1 else ""

    parts = _DASH.split(name, maxsplit=1)
    if len(parts) == 2 and all(parts):
        artist, name = parts
    return SongInfo(title=name, artist=artist, album=album)


def song_details(
    tags: Mapping[str, str],
    duration: float,
    rel_path: str,
    ignored: frozenset[str] = frozenset(),
) -> SongInfo:
    """Turn the raw tag texts into clean details, and guess the missing ones.

    tags may hold title, artist, album, genre and year; a missing one counts as empty.
    """
    found = {name: repair_hebrew(tags.get(name, "")) for name in
             ("title", "artist", "album", "genre", "year")}
    guess = guess_from_path(rel_path)
    year = re.search(r"\d{4}", found["year"])

    title = _LINK.sub("", found["title"]).strip() or guess.title
    # Some artist tags hold 'Artist - Title'; keep only the artist.
    artist = _DASH.split(clean_name(found["artist"], ignored))[0] or guess.artist
    # Turn the title 'Artist - Title' into 'Title'.
    parts = _DASH.split(title, maxsplit=1)
    if len(parts) == 2 and all(parts):
        artist = artist or parts[0]
        if split_artists(parts[0]) & (split_artists(artist) | split_artists(guess.artist)):
            title = parts[1]

    return SongInfo(
        title=title,
        artist=artist,
        album=clean_name(found["album"], ignored) or guess.album,
        genre=clean_name(found["genre"], ignored),
        year=int(year.group()) if year else None,
        duration=duration,
    )

"""All SQL for the songs table: searching, reading and saving what a scan found."""

from __future__ import annotations

import re
import sqlite3
from collections.abc import Iterable, Mapping, Sequence

from .db import Database


def normalize(text: str) -> str:
    """Make texts comparable: ignore letter case, quote marks and punctuation."""
    text = re.sub(r"['\"`´׳״‘’“”]", "", text.casefold())
    return " ".join(re.sub(r"[\W_]+", " ", text).split())


def _searchable(row: sqlite3.Row) -> str:
    keys = ("title", "artist", "album", "genre", "rel_path")
    return normalize(" ".join(row[key] for key in keys))


def search(db: Database, text: str, limit: int | None) -> tuple[list[sqlite3.Row], int]:
    """Find songs whose details or file name contain every word of text.

    Returns up to limit songs (None: all of them), and how many were found in total.
    """
    words = normalize(text).split()
    found = [
        row
        for row in db.query("SELECT * FROM songs WHERE missing = 0 ORDER BY artist, title")
        if all(word in _searchable(row) for word in words)
    ]
    return found[:limit], len(found)


def get_songs(db: Database, ids: Iterable[int]) -> dict[int, sqlite3.Row]:
    """Return the existing songs among ids, by id."""
    ids = tuple(ids)
    marks = ", ".join("?" * len(ids))
    rows = db.query(f"SELECT * FROM songs WHERE missing = 0 AND id IN ({marks})", ids)
    return {row["id"]: row for row in rows}


def all_songs(db: Database) -> list[sqlite3.Row]:
    """Every song, also a missing one: its listens still tell about the artist."""
    return db.query("SELECT * FROM songs ORDER BY artist, title")


def known_files(db: Database, library: str) -> dict[str, sqlite3.Row]:
    """The files of one library already in the table, with mtime, size and missing."""
    rows = db.query(
        "SELECT rel_path, mtime, size, missing FROM songs WHERE library = ?", (library,)
    )
    return {row["rel_path"]: row for row in rows}


def save_scan(
    db: Database,
    library: str,
    changed: Sequence[Mapping[str, object]],
    gone: Iterable[str],
) -> None:
    """Save new and changed songs and mark vanished ones as missing, together.

    Each item of changed has the keys rel_path, title, artist, album, genre,
    year, duration, mtime and size. gone holds relative paths.
    """
    with db.transaction() as conn:
        # An update keeps the song's id, and with it the listening history.
        conn.executemany(
            """
            INSERT INTO songs
                (library, rel_path, title, artist, album, genre, year, duration, mtime, size)
            VALUES (:library, :rel_path, :title, :artist, :album, :genre, :year,
                    :duration, :mtime, :size)
            ON CONFLICT (library, rel_path) DO UPDATE SET
                title = excluded.title, artist = excluded.artist, album = excluded.album,
                genre = excluded.genre, year = excluded.year, duration = excluded.duration,
                mtime = excluded.mtime, size = excluded.size, missing = 0
            """,
            [{**song, "library": library} for song in changed],
        )
        conn.executemany(
            "UPDATE songs SET missing = 1 WHERE library = ? AND rel_path = ?",
            [(library, rel_path) for rel_path in gone],
        )

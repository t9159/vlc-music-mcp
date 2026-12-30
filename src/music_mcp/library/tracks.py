"""Turns song ids into tracks that are ready to play."""

from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path

from ..playback.models import Track
from ..storage.db import Database
from ..storage.songs import get_songs


class TrackError(Exception):
    """The songs cannot be played, with a message the model can act on."""


def load_tracks(
    db: Database,
    libraries: Mapping[str, Path],
    song_ids: list[int],
    source: str,
) -> list[Track]:
    """Return the songs in the given order. Songs whose file is missing are left out."""
    rows = get_songs(db, song_ids)
    unknown = [song_id for song_id in song_ids if song_id not in rows]
    if unknown:
        raise TrackError(f"No such songs: {unknown}. Use ids from search_songs.")
    tracks = []
    for song_id in song_ids:
        row = rows[song_id]
        folder = libraries.get(row["library"])
        if folder and (folder / row["rel_path"]).is_file():
            tracks.append(
                Track(
                    song_id=song_id,
                    path=folder / row["rel_path"],
                    title=row["title"],
                    artist=row["artist"],
                    duration=row["duration"],
                    source=source,
                )
            )
    if not tracks:
        raise TrackError(
            "The song files were not found. Check that the music folder is connected, "
            "then call scan_library."
        )
    return tracks

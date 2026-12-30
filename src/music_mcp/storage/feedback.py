"""All SQL for the feedback table: the songs the user said they like or dislike."""

from __future__ import annotations

import time

from .db import Database


def get_ratings(db: Database) -> dict[int, int]:
    """1 (like) or -1 (dislike), by song id."""
    return {row["song_id"]: row["value"] for row in db.query("SELECT * FROM feedback")}


def save_rating(db: Database, song_id: int, value: int) -> None:
    """Save 1 (like) or -1 (dislike), instead of an earlier rating of the song."""
    with db.transaction() as conn:
        conn.execute(
            """
            INSERT INTO feedback (song_id, value, rated_at) VALUES (?, ?, ?)
            ON CONFLICT (song_id) DO UPDATE SET
                value = excluded.value, rated_at = excluded.rated_at
            """,
            (song_id, value, time.time()),
        )


def delete_rating(db: Database, song_id: int) -> None:
    with db.transaction() as conn:
        conn.execute("DELETE FROM feedback WHERE song_id = ?", (song_id,))

"""All SQL for the song_rests table: songs the user is tired of for now."""

from __future__ import annotations

from .db import Database


def get_rests(db: Database) -> dict[int, float]:
    """When the rest of each song ends, by song id. Some may have ended already."""
    return {row["song_id"]: row["until"] for row in db.query("SELECT * FROM song_rests")}


def save_rest(db: Database, song_id: int, until: float) -> None:
    """Let the song rest until this time, instead of an earlier rest of the song."""
    with db.transaction() as conn:
        conn.execute(
            """
            INSERT INTO song_rests (song_id, until) VALUES (?, ?)
            ON CONFLICT (song_id) DO UPDATE SET until = excluded.until
            """,
            (song_id, until),
        )


def delete_rest(db: Database, song_id: int) -> None:
    with db.transaction() as conn:
        conn.execute("DELETE FROM song_rests WHERE song_id = ?", (song_id,))

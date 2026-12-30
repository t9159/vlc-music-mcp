"""All SQL for the play_events table."""

from __future__ import annotations

import sqlite3

from .db import Database


def get_listens(db: Database) -> list[sqlite3.Row]:
    """All the listens, with song_id, started_at and outcome."""
    return db.query("SELECT song_id, started_at, outcome FROM play_events")


def save_listen(
    db: Database,
    song_id: int,
    started_at: float,
    listened: float,
    duration: float,
    outcome: str,
    source: str,
) -> None:
    """Save one listen as a raw fact. Its meaning was decided by the caller."""
    with db.transaction() as conn:
        conn.execute(
            """
            INSERT INTO play_events
                (song_id, started_at, listened, duration, outcome, source)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (song_id, started_at, listened, duration, outcome, source),
        )

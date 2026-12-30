"""Keeps daily copies of the user's database, in case the original is lost."""

from __future__ import annotations

import logging
import os
import sqlite3
from datetime import date
from pathlib import Path

from .db import Database

log = logging.getLogger(__name__)

KEEP = 7


def backup_daily(db: Database, folder: Path) -> None:
    """Copy the database into folder once a day, and keep only the newest copies.

    A failed backup is only logged: it must not stop the music.
    """
    target = folder / f"music-{date.today().isoformat()}.db"
    # The process id keeps two servers that start together from sharing a file.
    unfinished = folder / f"{target.name}.{os.getpid()}.tmp"
    try:
        # A new, empty database must not push out copies of a lost one.
        if target.exists() or not db.query("SELECT 1 FROM play_events LIMIT 1"):
            return
        folder.mkdir(parents=True, exist_ok=True)
        try:
            db.copy_to(unfinished)
            os.replace(unfinished, target)
        finally:
            unfinished.unlink(missing_ok=True)
        copies = sorted(folder.glob("music-????-??-??.db"))
        for old in copies[:-KEEP]:
            old.unlink()
    except (OSError, sqlite3.Error) as exc:
        log.warning("Could not back up the listening history to %s: %s", folder, exc)

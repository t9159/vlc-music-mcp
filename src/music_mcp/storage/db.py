"""SQLite storage for one user: the connection, the tables and transactions."""

from __future__ import annotations

import sqlite3
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

SCHEMA_VERSION = 1

# Songs are identified by library name + relative path (with '/'), never by an
# absolute path, so the history stays valid on another computer.
SCHEMA = """
CREATE TABLE IF NOT EXISTS songs (
    id        INTEGER PRIMARY KEY,
    library   TEXT NOT NULL,
    rel_path  TEXT NOT NULL,
    title     TEXT NOT NULL,
    artist    TEXT NOT NULL DEFAULT '',
    album     TEXT NOT NULL DEFAULT '',
    genre     TEXT NOT NULL DEFAULT '',
    year      INTEGER,
    duration  REAL NOT NULL DEFAULT 0,
    mtime     REAL NOT NULL,
    size      INTEGER NOT NULL,
    missing   INTEGER NOT NULL DEFAULT 0,
    UNIQUE (library, rel_path)
);

-- Raw listening facts. Scores are computed from them and never stored.
CREATE TABLE IF NOT EXISTS play_events (
    id          INTEGER PRIMARY KEY,
    song_id     INTEGER NOT NULL REFERENCES songs(id),
    started_at  REAL NOT NULL,
    listened    REAL NOT NULL,
    duration    REAL NOT NULL,
    outcome     TEXT NOT NULL
                CHECK (outcome IN ('completed', 'partial', 'skipped', 'stopped')),
    source      TEXT NOT NULL CHECK (source IN ('user', 'playlist', 'radio'))
);
CREATE INDEX IF NOT EXISTS play_events_song ON play_events (song_id, started_at);

CREATE TABLE IF NOT EXISTS feedback (
    song_id   INTEGER PRIMARY KEY REFERENCES songs(id),
    value     INTEGER NOT NULL CHECK (value IN (-1, 1)),
    rated_at  REAL NOT NULL
);

-- Songs the user is tired of for now. This is not a dislike.
CREATE TABLE IF NOT EXISTS song_rests (
    song_id  INTEGER PRIMARY KEY REFERENCES songs(id),
    until    REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS playlists (
    id          INTEGER PRIMARY KEY,
    name        TEXT NOT NULL,
    seed        TEXT NOT NULL DEFAULT '',
    created_at  REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS playlist_items (
    playlist_id  INTEGER NOT NULL REFERENCES playlists(id) ON DELETE CASCADE,
    position     INTEGER NOT NULL,
    song_id      INTEGER NOT NULL REFERENCES songs(id),
    PRIMARY KEY (playlist_id, position)
);
"""


class StorageError(Exception):
    """The database cannot be opened, with a message for the user."""


class Database:
    """One connection shared by the server and the player's worker thread."""

    def __init__(self, path: Path) -> None:
        self._lock = threading.RLock()
        try:
            self._conn = sqlite3.connect(path, timeout=10, check_same_thread=False)
        except sqlite3.Error as exc:
            raise StorageError(f"Cannot open the database {path}: {exc}") from exc
        try:
            self._prepare(path)
        except sqlite3.Error as exc:
            self._conn.close()
            raise StorageError(f"Cannot open the database {path}: {exc}") from exc
        except StorageError:
            self._conn.close()
            raise

    def _prepare(self, path: Path) -> None:
        """Check the version and create the tables that do not exist yet."""
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA foreign_keys = ON")
        version = self._conn.execute("PRAGMA user_version").fetchone()[0]
        if version > SCHEMA_VERSION:
            raise StorageError(f"{path} was created by a newer version of music-mcp.")
        self._conn.executescript(SCHEMA)
        self._conn.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
        self._conn.commit()

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    def query(self, sql: str, params: tuple | dict = ()) -> list[sqlite3.Row]:
        with self._lock:
            return self._conn.execute(sql, params).fetchall()

    def copy_to(self, path: Path) -> None:
        """Write a complete copy of the database to path."""
        target = sqlite3.connect(path)
        try:
            with self._lock:
                self._conn.backup(target)
        finally:
            target.close()

    @contextmanager
    def transaction(self) -> Iterator[sqlite3.Connection]:
        """Commit everything in the block together, or nothing if it fails."""
        with self._lock, self._conn:
            yield self._conn

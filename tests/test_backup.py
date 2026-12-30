from datetime import date

import pytest

from music_mcp.storage.backup import KEEP, backup_daily
from music_mcp.storage.db import Database
from music_mcp.storage.listens import save_listen


@pytest.fixture
def db(tmp_path):
    database = Database(tmp_path / "music.db")
    yield database
    database.close()


def add_listen(db):
    with db.transaction() as conn:
        conn.execute(
            "INSERT OR IGNORE INTO songs (id, library, rel_path, title, mtime, size)"
            " VALUES (1, 'main', 'a.mp3', 'שיר', 0, 0)"
        )
    save_listen(db, 1, 0, 10, 100, "stopped", "user")


def names(folder):
    return sorted(path.name for path in folder.iterdir())


def test_one_readable_copy_a_day(db, tmp_path):
    folder = tmp_path / "גיבוי" / "a"
    add_listen(db)
    backup_daily(db, folder)
    add_listen(db)
    backup_daily(db, folder)  # the same day: the first copy stays
    today = f"music-{date.today().isoformat()}.db"
    assert names(folder) == [today]
    copy = Database(folder / today)
    assert len(copy.query("SELECT * FROM play_events")) == 1
    copy.close()


def test_only_the_oldest_copies_are_removed(db, tmp_path):
    folder = tmp_path / "backup"
    folder.mkdir()
    old = [f"music-2020-01-{day:02}.db" for day in range(1, KEEP + 2)]
    for name in [*old, "music-mine.db"]:
        (folder / name).touch()
    backup_daily(db, folder)  # no listens: nothing to save, so nothing is removed
    assert names(folder) == [*old, "music-mine.db"]
    add_listen(db)
    backup_daily(db, folder)
    today = f"music-{date.today().isoformat()}.db"
    assert names(folder) == [*old[2:], today, "music-mine.db"]


def test_failed_backup_is_only_logged(db, tmp_path, caplog):
    (tmp_path / "file").touch()
    add_listen(db)
    backup_daily(db, tmp_path / "file" / "backup")
    assert "Could not back up" in caplog.text

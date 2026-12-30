import sqlite3

import pytest

from music_mcp.config import load_config
from music_mcp.server import main
from music_mcp.storage.db import Database


@pytest.fixture
def config_file(tmp_path):
    path = tmp_path / "config.toml"
    path.write_text("data_dir = 'data'\n[libraries]\nmain = 'שירים'\n", encoding="utf-8")
    return path


def add_song(db, rel_path="a.mp3"):
    with db.transaction() as conn:
        return conn.execute(
            "INSERT INTO songs (library, rel_path, title, mtime, size) VALUES ('main', ?, 'שיר', 0, 0)",
            (rel_path,),
        ).lastrowid


def test_users_are_separate_and_reopening_keeps_data(config_file):
    paths = [load_config(name, config_file).db_path for name in ("a", "b")]
    first, second = Database(paths[0]), Database(paths[1])
    add_song(first)
    assert second.query("SELECT * FROM songs") == []
    first.close()
    second.close()

    reopened = Database(paths[0])
    assert [row["title"] for row in reopened.query("SELECT * FROM songs")] == ["שיר"]
    reopened.close()


@pytest.mark.parametrize(
    ("damaged", "message"), [(True, "Cannot open the database"), (False, "newer version")]
)
def test_unusable_database_gives_a_short_startup_error(
    config_file, monkeypatch, damaged, message
):
    path = load_config("a", config_file).db_path
    if damaged:
        path.write_bytes(b"not a database" * 100)
    else:
        conn = sqlite3.connect(path)
        conn.execute("PRAGMA user_version = 999")
        conn.close()
    monkeypatch.setattr("sys.argv", ["server", "--user", "a", "--config", str(config_file)])
    with pytest.raises(SystemExit, match=f"music-mcp: .*{message}"):
        main()


def test_failed_transaction_changes_nothing(tmp_path):
    db = Database(tmp_path / "music.db")
    add_song(db)
    with pytest.raises(sqlite3.IntegrityError), db.transaction() as conn:
        conn.execute("UPDATE songs SET title = 'changed'")
        conn.execute("INSERT INTO feedback VALUES (999, 1, 0)")
    assert db.query("SELECT title FROM songs")[0]["title"] == "שיר"
    db.close()

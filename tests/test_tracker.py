from pathlib import Path

import pytest
from helpers import FakeBackend

from music_mcp.config import Settings
from music_mcp.learning.tracker import Tracker, classify
from music_mcp.playback.models import Listen, Track
from music_mcp.playback.player import Player
from music_mcp.storage.db import Database


def listen(reason, listened, duration=100.0):
    return Listen(Track(1, Path("a.mp3"), "a", duration=duration), 0.0, listened, reason)


@pytest.mark.parametrize(
    "reason, early, middle, late",
    [
        ("next", "skipped", "partial", "completed"),
        ("replaced", "skipped", "partial", "completed"),
        ("previous", "stopped", "partial", "completed"),
        ("stopped", "stopped", "partial", "completed"),
        ("ended", "stopped", "partial", "completed"),
        ("error", None, None, None),
    ],
)
def test_classify(reason, early, middle, late):
    results = [classify(listen(reason, seconds), Settings()) for seconds in (24.9, 25, 79.9, 80)]
    assert results == [early, middle, middle, late]


def test_classify_uses_the_users_thresholds():
    settings = Settings(skip_below=0.1, complete_above=0.5)
    results = [classify(listen("next", seconds), settings) for seconds in (9, 10, 50)]
    assert results == ["skipped", "partial", "completed"]


def test_unknown_length_is_not_a_skip():
    assert classify(listen("next", 5, duration=0), Settings()) == "stopped"
    assert classify(listen("ended", 5, duration=0), Settings()) == "completed"


def test_player_listens_are_saved(tmp_path):
    db = Database(tmp_path / "music.db")
    tracks = []
    for name, source in (("a", "user"), ("b", "playlist"), ("c", "radio")):
        path = tmp_path / f"{name}.mp3"
        path.touch()
        with db.transaction() as conn:
            song_id = conn.execute(
                "INSERT INTO songs (library, rel_path, title, mtime, size) VALUES ('m', ?, ?, 0, 0)",
                (path.name, name),
            ).lastrowid
        tracks.append(Track(song_id, path, name, duration=100, source=source))

    backends = []

    def make_backend(notify):
        backends.append(FakeBackend(notify))
        return backends[0]

    player = Player(Tracker(db, Settings()).record, backend=make_backend)
    backend = backends[0]
    player.play(tracks)
    backend.seconds = 5
    player.next()
    backend.seconds = 99
    backend.notify("ended", backend.token)  # saved from the player's worker thread
    player._events.join()
    backend.notify("error", backend.token)
    player._events.join()
    player.close()

    rows = db.query("SELECT song_id, listened, duration, outcome, source FROM play_events ORDER BY id")
    assert [tuple(row) for row in rows] == [
        (tracks[0].song_id, 5, 100, "skipped", "user"),
        (tracks[1].song_id, 100, 100, "completed", "playlist"),
    ]
    assert db.query("SELECT min(started_at) AS t FROM play_events")[0]["t"] > 0
    db.close()

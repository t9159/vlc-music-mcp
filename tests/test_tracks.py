from music_mcp.library.tracks import load_tracks
from music_mcp.storage.db import Database


def test_only_songs_whose_file_exists_are_played(tmp_path):
    music = tmp_path / "music"
    music.mkdir()
    (music / "here.mp3").touch()
    db = Database(tmp_path / "music.db")
    with db.transaction() as conn:
        ids = [
            conn.execute(
                "INSERT INTO songs (library, rel_path, title, mtime, size) VALUES (?, ?, ?, 0, 0)",
                (library, rel_path, rel_path),
            ).lastrowid
            for library, rel_path in [
                ("main", "deleted.mp3"),
                ("main", "here.mp3"),
                ("not_in_config", "here.mp3"),  # a music folder of another computer
            ]
        ]
    tracks = load_tracks(db, {"main": music}, ids, "user")
    assert [(t.song_id, t.path) for t in tracks] == [(ids[1], music / "here.mp3")]
    db.close()

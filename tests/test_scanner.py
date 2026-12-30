import os
import wave

import pytest
from helpers import make_mp3
from mutagen.id3 import TALB, TCON, TDRC, TIT2, TPE1
from mutagen.wave import WAVE

from music_mcp.library import scanner
from music_mcp.library.scanner import scan
from music_mcp.storage.db import Database


@pytest.fixture
def db(tmp_path):
    database = Database(tmp_path / "music.db")
    yield database
    database.close()


@pytest.fixture
def music(tmp_path):
    folder = tmp_path / "מוסיקה"
    folder.mkdir()
    return folder


def songs(db):
    return {row["rel_path"]: dict(row) for row in db.query("SELECT * FROM songs")}


def counts(result):
    return (result.added, result.updated, result.unchanged, result.missing)


def test_reads_tags_and_repairs_old_hebrew(db, music):
    make_mp3(
        music / "קובץ.mp3",
        TIT2(encoding=0, text="ùìåí"),
        TPE1(encoding=3, text="אמן"),
        TALB(encoding=3, text="אלבום"),
        TCON(encoding=3, text="Pop"),
        TDRC(encoding=3, text="2020-05-01"),
    )
    assert counts(scan(db, {"main": music})) == (1, 0, 0, 0)
    song = songs(db)["קובץ.mp3"]
    assert (song["title"], song["artist"], song["album"]) == ("שלום", "אמן", "אלבום")
    assert (song["genre"], song["year"]) == ("Pop", 2020)
    assert song["duration"] == pytest.approx(1, abs=0.1)


@pytest.mark.parametrize(
    "file, title_tag, artist_tag, artist, title",
    [
        ("x.mp3", "אמן - שיר", "אמן/אתר הורדות", "אמן", "שיר"),
        ("אמן - שיר.mp3", "אמן - שיר", "אתר הורדות", "אמן", "שיר"),
        ("x.mp3", "אמן - שיר", "אתר הורדות", "אמן", "שיר"),
        ("x.mp3", "אמן & אורח - שיר", "אמן/אורח/אתר הורדות", "אמן/אורח", "שיר"),
        ("x.mp3", "אמן - שיר", "אמן - שיר", "אמן", "שיר"),
        ("אמן - Song.mp3", "אמן - Song", "Artist", "Artist", "Song"),
        ("x.mp3", "שיר", "אמן/להצטרפות: a@b.com", "אמן/להצטרפות", "שיר"),
        ("x.mp3", "שיר - רמיקס", "אמן", "אמן", "שיר - רמיקס"),
        ("x.mp3", "Back in Black", "AC/DC", "AC/DC", "Back in Black"),
    ],
)
def test_cleans_artist_and_title(db, music, file, title_tag, artist_tag, artist, title):
    make_mp3(music / file, TIT2(encoding=3, text=title_tag), TPE1(encoding=3, text=artist_tag))
    scan(db, {"main": music}, ["אתר הורדות"])
    song = songs(db)[file]
    assert (song["artist"], song["title"]) == (artist, title)


def test_full_scan_applies_new_ignore_names(db, music):
    make_mp3(music / "a.mp3", TCON(encoding=3, text="Site.com"))
    scan(db, {"main": music})
    assert counts(scan(db, {"main": music}, ["site.com"])) == (0, 0, 1, 0)
    assert songs(db)["a.mp3"]["genre"] == "Site.com"
    assert counts(scan(db, {"main": music}, ["site.com"], full=True)) == (0, 1, 0, 0)
    assert songs(db)["a.mp3"]["genre"] == ""


def test_reads_wav_tags(db, music):
    path = music / "a.wav"
    with wave.open(str(path), "wb") as file:
        file.setnchannels(1)
        file.setsampwidth(2)
        file.setframerate(8000)
        file.writeframes(bytes(16000))
    audio = WAVE(path)
    audio.add_tags()
    audio.tags.add(TIT2(encoding=3, text="שיר"))
    audio.save()
    scan(db, {"main": music})
    assert songs(db)["a.wav"]["title"] == "שיר"


def test_second_scan_reads_only_changed_files(db, music, monkeypatch):
    make_mp3(music / "a.mp3")
    make_mp3(music / "b.mp3")
    scan(db, {"main": music})
    before = songs(db)["a.mp3"]["id"]

    make_mp3(music / "a.mp3", TIT2(encoding=3, text="חדש"))
    os.utime(music / "a.mp3", (1, 1))
    read = []
    original = scanner.read_song
    monkeypatch.setattr(scanner, "read_song", lambda p, r, i: read.append(r) or original(p, r, i))

    assert counts(scan(db, {"main": music})) == (0, 1, 1, 0)
    assert read == ["a.mp3"]
    assert (songs(db)["a.mp3"]["id"], songs(db)["a.mp3"]["title"]) == (before, "חדש")


def test_deleted_song_is_marked_missing_and_can_return(db, music):
    make_mp3(music / "a.mp3")
    scan(db, {"main": music})
    song_id = songs(db)["a.mp3"]["id"]

    (music / "a.mp3").unlink()
    assert scan(db, {"main": music}).missing == 1
    assert songs(db)["a.mp3"]["missing"] == 1
    assert scan(db, {"main": music}).missing == 0

    make_mp3(music / "a.mp3")
    scan(db, {"main": music})
    assert (songs(db)["a.mp3"]["id"], songs(db)["a.mp3"]["missing"]) == (song_id, 0)


def test_unavailable_folder_does_not_mark_songs_missing(db, music):
    make_mp3(music / "a.mp3")
    scan(db, {"main": music})
    music.rename(music.with_name("moved"))
    assert scan(db, {"main": music}).unavailable == ["main"]
    assert songs(db)["a.mp3"]["missing"] == 0


def test_scan_that_timed_out_continues_next_time(db, music, monkeypatch):
    for name in ("a", "b", "c"):
        make_mp3(music / f"{name}.mp3")
    now = [0]
    original = scanner.read_song

    def slow_read(*args):
        now[0] += 6
        return original(*args)

    monkeypatch.setattr(scanner, "monotonic", lambda: now[0])
    monkeypatch.setattr(scanner, "read_song", slow_read)

    result = scan(db, {"main": music}, timeout=10)
    assert (result.timed_out, counts(result)) == (True, (2, 0, 0, 0))
    assert len(songs(db)) == 2
    result = scan(db, {"main": music}, timeout=10)
    assert (result.timed_out, counts(result)) == (False, (1, 0, 2, 0))


def test_timeout_while_listing_files_does_not_mark_songs_missing(db, music):
    make_mp3(music / "a.mp3")
    scan(db, {"main": music})
    assert scan(db, {"main": music}, timeout=0).timed_out
    assert songs(db)["a.mp3"]["missing"] == 0


def test_moved_library_keeps_the_same_songs(db, music):
    make_mp3(music / "אמן" / "a.mp3")
    scan(db, {"main": music})
    before = songs(db)
    moved = music.with_name("moved")
    music.rename(moved)
    assert counts(scan(db, {"main": moved})) == (0, 0, 1, 0)
    assert songs(db) == before


def test_damaged_and_unrelated_files(db, music):
    make_mp3(music / "good.mp3")
    (music / "bad.mp3").write_bytes(b"not music")
    (music / "cover.jpg").write_bytes(b"image")
    result = scan(db, {"main": music})
    assert (result.added, result.failed) == (1, ["main/bad.mp3"])
    assert list(songs(db)) == ["good.mp3"]
    # The scan only reads: nothing in the folder was changed.
    assert (music / "bad.mp3").read_bytes() == b"not music"

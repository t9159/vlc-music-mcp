import pytest

from music_mcp.library.names import guess_from_path, repair_hebrew, song_details


@pytest.mark.parametrize(
    "text, expected",
    [
        ("ùìåí", "שלום"),
        ("ùìåí - Live 2020", "שלום - Live 2020"),
        ("שלום", "שלום"),
        ("Café del Mar", "Café del Mar"),
        ("Voilà été à Paris", "Voilà été à Paris"),
        ("Hello", "Hello"),
    ],
)
def test_repair_hebrew(text, expected):
    assert repair_hebrew(text) == expected


@pytest.mark.parametrize(
    "path, artist, title, album",
    [
        ("אמן - שיר - רמיקס.mp3", "אמן", "שיר - רמיקס", ""),
        ("איציק_דדיה___יצר_טוב.mp3", "איציק דדיה", "יצר טוב", ""),
        ("03 - אמן - שיר MP3.mp3", "אמן", "שיר", ""),
        ("99 Luftballons.mp3", "", "99 Luftballons", ""),
        ("אמן/שיר.mp3", "אמן", "שיר", ""),
        ("אמן/אלבום/01. שיר.mp3", "אמן", "שיר", "אלבום"),
    ],
)
def test_guess_from_path(path, artist, title, album):
    guess = guess_from_path(path)
    assert (guess.artist, guess.title, guess.album) == (artist, title, album)


def test_song_details_missing_tags():
    song = song_details({"year": "Remastered 2020-05-01"}, 0.0, "אמן/אלבום/01. שיר.mp3")
    assert (song.title, song.artist, song.album, song.genre) == ("שיר", "אמן", "אלבום", "")
    assert song.year == 2020
    assert song_details({"year": "unknown"}, 0.0, "a.mp3").year is None

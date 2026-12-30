import pytest

from music_mcp.learning.taste import compute_taste

NOW = 1_000_000_000.0


def scores(listens=(), ratings=None, artists=("x", "", "")):
    """listens: (song id, outcome, how many times, days ago). Song ids start at 0."""
    songs = [{"id": number, "artist": artist} for number, artist in enumerate(artists)]
    events = [
        {"song_id": song_id, "outcome": outcome, "started_at": NOW - days * 86400}
        for song_id, outcome, times, days in listens
        for _ in range(times)
    ]
    return compute_taste(songs, events, ratings or {}, 30, NOW)


@pytest.mark.parametrize(
    "listens, expected",
    [
        ([], 50),
        ([(0, "stopped", 5, 0)], 50),
        ([(0, "completed", 1, 0)], 67),
        ([(0, "completed", 4, 0)], 83),
        ([(0, "completed", 4, 60)], 67),
        ([(0, "completed", 10, 0)], 92),
        ([(0, "completed", 4, 0), (0, "skipped", 1, 0)], 71),
        ([(0, "partial", 1, 0)], 55),
        ([(0, "skipped", 1, 0)], 33),
        ([(0, "completed", 1, -5)], 67),  # the computer's clock was changed
    ],
)
def test_score_from_the_songs_own_listens(listens, expected):
    assert round(scores(listens).songs[0]) == expected


def test_new_song_is_guessed_from_each_of_its_artists():
    taste = scores(
        [(0, "completed", 6, 0)], artists=("אבי", "אבי", "אבי & דוד", "דוד", "")
    )
    assert [round(taste.songs[i]) for i in range(5)] == [88, 67, 58, 50, 50]
    assert {name: round(score) for name, score in taste.artists.items()} == {"אבי": 83}


def test_rating_wins_over_listens():
    listens = [(0, "skipped", 5, 0), (1, "completed", 5, 0), (2, "completed", 30, 0)]
    taste = scores(listens, {0: 1, 1: -1, 2: 1})
    assert [round(taste.songs[i]) for i in range(3)] == [90, 0, 97]

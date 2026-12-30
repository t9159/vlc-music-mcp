import random
from collections import Counter

import pytest

from music_mcp.learning.generator import Candidate, choose, rest_factor


def song(song_id, artist="", chance=50.0, **details):
    return Candidate(song_id, frozenset([artist] if artist else []), chance, **details)


@pytest.mark.parametrize(
    "days, expected", [(None, 1), (0, 0), (0.9, 0), (4, 0.5), (7, 1), (100, 1), (-3, 0)]
)
def test_rest_after_playing(days, expected):
    assert rest_factor(days) == expected


@pytest.mark.parametrize("plays, full", [(2, 14), (3, 21), (4, 30), (9, 30)])
def test_rest_is_longer_after_more_recent_plays(plays, full):
    assert rest_factor(1, plays) == 0
    assert rest_factor(full - 1, plays) < 1
    assert rest_factor(full, plays) == 1


def test_chance_follows_the_score():
    rng = random.Random(1)
    songs = [song(1, chance=90), song(2, chance=45), song(3, chance=0)]
    first = Counter(choose(songs, 1, 3, 0, rng)[0] for _ in range(6000))
    assert first[1] / first[2] == pytest.approx(2, abs=0.2)
    assert first[3] == 0


def test_share_of_rarely_played_songs():
    rng = random.Random(1)
    songs = [song(i, rare=i >= 95) for i in range(100)]
    rare = sum(choose(songs, 1, 3, 0.15, rng)[0] >= 95 for _ in range(4000))
    assert rare / 4000 == pytest.approx(0.15 + 0.85 * 0.05, abs=0.03)


def test_artists_are_limited_and_apart():
    artist_of = {i: "a" if i < 20 else f"b{i}" for i in range(40)}
    for seed in range(20):
        songs = [song(i, artist) for i, artist in artist_of.items()]
        artists = [artist_of[i] for i in choose(songs, 10, 3, 0.15, random.Random(seed))]
        assert artists.count("a") <= 3
        assert ("a", "a") not in zip(artists, artists[1:])


def test_rules_give_way_when_there_are_not_enough_songs():
    songs = [song(i, "a") for i in range(4)]
    resting = [song(10, chance=0, last_played=200), song(11, chance=0, last_played=100)]
    result = choose(resting + songs, 10, 2, 0.15, random.Random(1))
    assert sorted(result[:4]) == [0, 1, 2, 3]
    assert result[4:] == [11, 10]  # the one that rested longest comes first

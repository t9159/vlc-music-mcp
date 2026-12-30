"""Computes how much the user likes each song and artist, from listens and ratings.

A score is between 0 and 100, and 50 means "not known yet". Scores are computed
when they are needed and never stored.

    s     = (sum of listen values + 2 * guess) / (number of listens + 2)
    score = 50 + 50 * s

Old listens count less, both in the sum and in the number. The guess comes from
the artist's other songs. What the user said about a song wins over all of this.
"""

from __future__ import annotations

import time
from collections import defaultdict
from collections.abc import Iterable, Mapping
from dataclasses import dataclass

from ..library.names import split_artists
from ..storage.db import Database
from ..storage.feedback import get_ratings
from ..storage.listens import get_listens
from ..storage.songs import all_songs

# 'stopped' is not here: it says nothing about the song.
VALUES = {"completed": 1.0, "partial": 0.3, "skipped": -1.0}
SONG_CAUTION = 2  # imaginary listens, so that one real listen does not decide
ARTIST_CAUTION = 3
ARTIST_SHARE = 0.5  # liking an artist is not liking every song
LIKED_AT_LEAST = 90.0
DISLIKED = 0.0


@dataclass
class _Sum:
    value: float = 0.0
    count: float = 0.0

    def add(self, value: float, count: float) -> None:
        self.value += value
        self.count += count


@dataclass(frozen=True)
class Taste:
    songs: dict[int, float]  # the score of every song, by id
    artists: dict[str, float]  # only artists with listens that say something
    ratings: dict[int, int]  # 1 like, -1 dislike
    heard: frozenset[int]  # songs with listens that say something


def _score(s: float) -> float:
    return 50 + 50 * s


def compute_taste(
    songs: Iterable[Mapping],
    listens: Iterable[Mapping],
    ratings: Mapping[int, int],
    half_life_days: float,
    now: float,
) -> Taste:
    """Score all the songs. See the formula at the top of the file.

    songs have id and artist; listens have song_id, started_at and outcome.
    """
    by_song: defaultdict[int, _Sum] = defaultdict(_Sum)
    for listen in listens:
        value = VALUES.get(listen["outcome"])
        if value is not None:
            days = max(now - listen["started_at"], 0) / 86400
            weight = 0.5 ** (days / half_life_days)
            by_song[listen["song_id"]].add(value * weight, weight)

    artists_of = {song["id"]: split_artists(song["artist"]) for song in songs}
    by_artist: defaultdict[str, _Sum] = defaultdict(_Sum)
    for song_id, total in by_song.items():
        for artist in artists_of.get(song_id, ()):
            by_artist[artist].add(total.value, total.count)

    scores = {}
    for song_id, artists in artists_of.items():
        own = by_song.get(song_id, _Sum())
        # Without the song's own listens, which would otherwise count twice.
        guesses = [
            (by_artist[a].value - own.value) / (by_artist[a].count - own.count + ARTIST_CAUTION)
            for a in artists
            if a in by_artist
        ]
        guess = ARTIST_SHARE * sum(guesses) / len(artists) if artists else 0.0
        score = _score((own.value + SONG_CAUTION * guess) / (own.count + SONG_CAUTION))
        rating = ratings.get(song_id)
        if rating is not None:
            score = max(score, LIKED_AT_LEAST) if rating > 0 else DISLIKED
        scores[song_id] = score

    return Taste(
        songs=scores,
        artists={a: _score(t.value / (t.count + ARTIST_CAUTION)) for a, t in by_artist.items()},
        ratings=dict(ratings),
        heard=frozenset(by_song),
    )


def load_taste(db: Database, half_life_days: float) -> Taste:
    """The user's taste right now."""
    return compute_taste(
        all_songs(db), get_listens(db), get_ratings(db), half_life_days, time.time()
    )

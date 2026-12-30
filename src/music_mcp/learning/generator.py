"""Chooses songs for the user by a lottery, so that the same songs do not always play.

A song's chance grows with its taste score, and is multiplied by how long it has
rested since it last played. The more it played lately, the longer it rests.
Disliked songs, and songs the user is tired of for now, are never chosen.
"""

from __future__ import annotations

import random
import time
from collections import Counter
from collections.abc import Collection, Sequence
from dataclasses import dataclass

from ..config import Settings
from ..library.names import split_artists
from ..storage.db import Database
from ..storage.listens import get_listens
from ..storage.rests import get_rests
from ..storage.songs import search
from .taste import load_taste

NO_REPEAT_DAYS = 1  # not chosen again before this
# From here on the chance is full again: after 1, 2, 3, and 4 or more recent plays.
FULL_CHANCE_DAYS = (7, 14, 21, 30)
RECENT_DAYS = 30
# The chance is (score / 50) to this power: a score of 90 gets about 6 times the
# chance of an unknown song (50). With 1 the taste was hardly felt.
TASTE_POWER = 3
RARE_BELOW = 2  # a song with fewer listens counts as rarely played


@dataclass(frozen=True)
class Candidate:
    song_id: int
    artists: frozenset[str]
    chance: float  # 0 while the song rests
    last_played: float | None = None
    rare: bool = False


def rest_factor(days: float | None, recent_plays: int = 1) -> float:
    """0 on the day the song played, then rising evenly to 1 after a week to a month."""
    if days is None:
        return 1.0
    full = FULL_CHANCE_DAYS[min(max(recent_plays, 1), len(FULL_CHANCE_DAYS)) - 1]
    return min(max((days - NO_REPEAT_DAYS) / (full - NO_REPEAT_DAYS), 0.0), 1.0)


def choose(
    candidates: Sequence[Candidate],
    count: int,
    max_per_artist: int,
    discovery_share: float,
    rng: random.Random | None = None,
) -> list[int]:
    """Return up to count different song ids, in playing order.

    When there are not enough songs the rules give way: first artists may come one
    after the other, then more than max_per_artist, and last songs that still rest.
    """
    rng = rng or random.Random()
    left = list(candidates)
    chosen: list[int] = []
    per_artist: Counter[str] = Counter()
    previous: frozenset[str] = frozenset()
    while left and len(chosen) < count:
        rested = [c for c in left if c.chance > 0]
        allowed = [c for c in rested if all(per_artist[a] < max_per_artist for a in c.artists)]
        apart = [c for c in allowed if not c.artists & previous]
        options = apart or allowed or rested
        if options:
            # At least this share is rarely played. The rest is open to every song:
            # keeping it for well-known songs would repeat the few that have rested.
            rare = rng.random() < discovery_share
            pool = [c for c in options if c.rare] if rare else options
            pool = pool or options
            pick = rng.choices(pool, weights=[c.chance for c in pool])[0]
        else:
            pick = min(left, key=lambda c: c.last_played or 0)
        left.remove(pick)
        chosen.append(pick.song_id)
        per_artist.update(pick.artists)
        previous = pick.artists
    return chosen


def choose_songs(
    db: Database,
    settings: Settings,
    count: int,
    query: str = "",
    liked_only: bool = False,
    in_player: Collection[int] = (),
) -> list[int]:
    """Choose songs that fit the user's taste, among those that match query.

    in_player are songs that play now or wait in the queue. They count as just
    played, so they are chosen only when there is nothing else.
    """
    now = time.time()
    taste = load_taste(db, settings.half_life_days)
    last_played: dict[int, float] = {}
    listens: Counter[int] = Counter()
    recent: Counter[int] = Counter()
    for listen in get_listens(db):
        song_id = listen["song_id"]
        listens[song_id] += 1
        recent[song_id] += now - listen["started_at"] < RECENT_DAYS * 86400
        last_played[song_id] = max(last_played.get(song_id, 0), listen["started_at"])

    last_played.update(dict.fromkeys(in_player, now))
    rests = get_rests(db)

    candidates = []
    for song in search(db, query, None)[0]:
        song_id = song["id"]
        rating = taste.ratings.get(song_id, 0)
        if rating < 0 or (liked_only and rating <= 0) or rests.get(song_id, 0) > now:
            continue
        last = last_played.get(song_id)
        days = None if last is None else (now - last) / 86400
        candidates.append(
            Candidate(
                song_id=song_id,
                artists=frozenset(split_artists(song["artist"])),
                chance=(taste.songs[song_id] / 50) ** TASTE_POWER
                * rest_factor(days, recent[song_id]),
                last_played=last,
                rare=listens[song_id] < RARE_BELOW,
            )
        )
    # A request for one artist must not be limited to a few of their songs.
    max_per_artist = count if query else settings.max_per_artist
    return choose(candidates, count, max_per_artist, settings.discovery_share)

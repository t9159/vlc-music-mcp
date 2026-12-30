"""Tools about what the user likes: rate_song, rest_song and get_taste_profile."""

from __future__ import annotations

import time
from sqlite3 import Row
from typing import Annotated, Any, Literal

from mcp.server.fastmcp import FastMCP
from mcp.server.fastmcp.exceptions import ToolError
from mcp.types import ToolAnnotations
from pydantic import Field

from ..config import Config
from ..learning.taste import load_taste
from ..playback.player import Player
from ..storage.db import Database
from ..storage.feedback import delete_rating, save_rating
from ..storage.rests import delete_rest, save_rest
from ..storage.songs import get_songs
from .describe import describe_song

READ_ONLY = ToolAnnotations(readOnlyHint=True)


SongId = Annotated[
    int | None, Field(description="Id from search_songs. Leave out for the current song")
]


def register(mcp: FastMCP, config: Config, db: Database, player: Player) -> None:
    def find_song(song_id: int | None) -> Row:
        if song_id is None:
            track = player.status().track
            if track is None:
                raise ToolError("There is no current song. Find the song with search_songs.")
            song_id = track.song_id
        song = get_songs(db, [song_id]).get(song_id)
        if song is None:
            raise ToolError(f"No such song: {song_id}. Use an id from search_songs.")
        return song

    @mcp.tool()
    def rate_song(
        rating: Literal["like", "dislike", "clear"],
        song_id: SongId = None,
    ) -> dict[str, Any]:
        """Remember that the user likes or dislikes a song, or clear the rating.

        Use only when the user says so about a song, such as "I love this one";
        never guess it from skipping. If they are only tired of the song, use
        rest_song. A new rating replaces the earlier one. The music does not
        change: to also skip the song, use player_control.
        """
        song = find_song(song_id)
        if rating == "clear":
            delete_rating(db, song["id"])
        else:
            save_rating(db, song["id"], 1 if rating == "like" else -1)
        return {"song": describe_song(song), "rating": "none" if rating == "clear" else rating}

    @mcp.tool()
    def rest_song(
        song_id: SongId = None,
        days: Annotated[
            int, Field(ge=0, le=365, description="How long to rest. 0 ends the rest now")
        ] = 30,
    ) -> dict[str, Any]:
        """Stop choosing a song for a while, because the user is tired of it.

        Use when they say so, such as "I'm sick of this song" or "it plays too
        much". It is not a dislike: the score stays, and the song still plays when
        asked for by name. The music does not change: if the song is playing now,
        also move on with player_control.
        """
        song = find_song(song_id)
        if days:
            save_rest(db, song["id"], time.time() + days * 86400)
        else:
            delete_rest(db, song["id"])
        return {"song": describe_song(song), "rests_for_days": days}

    @mcp.tool(annotations=READ_ONLY)
    def get_taste_profile(
        limit: Annotated[int, Field(ge=1, le=50, description="The longest list to return")] = 10,
    ) -> dict[str, Any]:
        """Get the songs and artists the user likes most and least.

        Only for answering questions about their taste. To play songs they like,
        use create_playlist: playing this list would repeat the same songs.

        Based on what the user listened to, skipped and rated. Scores are between
        0 and 100, and 50 means not known yet. Few listens give only a hint, so do
        not present a score as certain.
        """
        taste = load_taste(db, config.settings.half_life_days)
        known = get_songs(db, taste.heard | taste.ratings.keys())
        if not known:
            raise ToolError("Nothing is known yet: no songs were heard or rated.")
        ranked = sorted(known, key=lambda song_id: -taste.songs[song_id])

        def describe(song_id: int) -> dict[str, Any]:
            row = known[song_id]
            # Without the id, so that this list is not simply played.
            song = {"title": row["title"], "artist": row["artist"]}
            song["score"] = round(taste.songs[song_id])
            if song_id in taste.ratings:
                song["rating"] = "like" if taste.ratings[song_id] > 0 else "dislike"
            return song

        artists = sorted(taste.artists.items(), key=lambda item: -item[1])
        return {
            "songs_known": len(known),
            "favorite_songs": [describe(i) for i in ranked if taste.songs[i] > 50][:limit],
            "least_liked_songs": [describe(i) for i in ranked[::-1] if taste.songs[i] < 50][:limit],
            "favorite_artists": [
                {"artist": name, "score": round(score)} for name, score in artists if score > 50
            ][:limit],
        }

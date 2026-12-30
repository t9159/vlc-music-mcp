"""Tools that choose the songs for the user: create_playlist."""

from __future__ import annotations

from typing import Annotated, Any

from mcp.server.fastmcp import FastMCP
from mcp.server.fastmcp.exceptions import ToolError
from pydantic import Field

from ..config import Config
from ..learning.generator import choose_songs
from ..library.tracks import TrackError, load_tracks
from ..playback.player import Player
from ..storage.db import Database
from .describe import describe_player


def register(mcp: FastMCP, config: Config, db: Database, player: Player) -> None:
    @mcp.tool()
    def create_playlist(
        count: Annotated[
            int,
            Field(ge=1, le=100, description='How many songs. Use 1 for "play me a song"'),
        ] = 10,
        query: Annotated[
            str,
            Field(description="Only songs with these words, such as an artist; empty for all"),
        ] = "",
        liked_only: Annotated[
            bool, Field(description="Only songs the user explicitly said they like")
        ] = False,
        add_to_queue: Annotated[
            bool, Field(description="True: after the songs in the queue. False: play now instead")
        ] = False,
    ) -> dict[str, Any]:
        """Choose songs that fit the user's taste, and play them.

        Use whenever the user does not name the songs, such as "play me a song",
        "play something I like" or "10 songs by this artist". The choice is varied
        and avoids songs that played lately, so do not choose songs yourself. For a
        song the user named, use search_songs and play_songs.
        """
        status = player.status()
        in_player = {track.song_id for track in status.upcoming} if add_to_queue else set()
        if status.track:
            in_player.add(status.track.song_id)
        ids = choose_songs(db, config.settings, count, query, liked_only, in_player)
        if not ids:
            raise ToolError(
                "No songs fit this request. The library may be empty (scan_library), no song "
                "may match the words, none was rated with a like, or they rest (rest_song)."
            )
        try:
            tracks = load_tracks(db, config.libraries, ids, "playlist")
        except TrackError as exc:
            raise ToolError(str(exc)) from exc
        if add_to_queue:
            player.add(tracks)
        else:
            player.play(tracks)
        return {"chosen": len(tracks), **describe_player(player)}

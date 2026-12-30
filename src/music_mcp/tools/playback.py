"""Tools about the music that plays: the queue, the controls and what is playing now."""

from __future__ import annotations

from typing import Annotated, Any, Literal

from mcp.server.fastmcp import FastMCP
from mcp.server.fastmcp.exceptions import ToolError
from mcp.types import ToolAnnotations
from pydantic import Field

from ..config import Config
from ..library.tracks import TrackError, load_tracks
from ..playback.models import Track
from ..playback.player import Player
from ..storage.db import Database
from .describe import describe_player

READ_ONLY = ToolAnnotations(readOnlyHint=True)

SongIds = Annotated[
    list[int],
    Field(min_length=1, max_length=200, description="Song ids from search_songs, in playing order"),
]


def register(mcp: FastMCP, config: Config, db: Database, player: Player) -> None:
    def tracks(song_ids: list[int], source: str) -> list[Track]:
        try:
            return load_tracks(db, config.libraries, song_ids, source)
        except TrackError as exc:
            raise ToolError(str(exc)) from exc

    @mcp.tool()
    def play_songs(song_ids: SongIds) -> dict[str, Any]:
        """Play songs the user named, now, instead of whatever is playing.

        Never pick the songs yourself: when the user did not name them, use
        create_playlist, which also avoids songs that played lately.
        To keep the current song, use add_to_queue.
        """
        player.play(tracks(song_ids, "user"))
        return describe_player(player)

    @mcp.tool()
    def add_to_queue(
        song_ids: SongIds,
        play_next: Annotated[
            bool, Field(description="True: right after the current song. False: at the end")
        ] = False,
    ) -> dict[str, Any]:
        """Add songs the user named to the queue, without interrupting the current song.

        When the user did not name them, use create_playlist with add_to_queue.
        """
        player.add(tracks(song_ids, "user"), play_next)
        return describe_player(player)

    @mcp.tool()
    def edit_queue(
        action: Literal["remove", "clear", "shuffle"],
        song_ids: Annotated[
            list[int] | None, Field(max_length=200, description="For remove: the songs to remove")
        ] = None,
    ) -> dict[str, Any]:
        """Remove some or all of the upcoming songs, or shuffle them.

        The current song keeps playing and is not changed.
        """
        if action == "remove":
            if not song_ids:
                raise ToolError("The remove action needs song_ids.")
            player.remove(song_ids)
        elif action == "clear":
            player.clear()
        else:
            player.shuffle()
        return describe_player(player)

    @mcp.tool()
    def player_control(
        action: Literal[
            "pause", "resume", "next", "previous", "stop", "quieter", "louder", "volume",
            "repeat_song", "repeat_queue", "repeat_off",
        ],  # fmt: skip
        amount: Annotated[
            int,
            Field(ge=1, le=100, description="For quieter and louder: how many points to change"),
        ] = 15,
        volume: Annotated[
            int | None, Field(ge=0, le=100, description="For the volume action: the exact volume")
        ] = None,
    ) -> dict[str, Any]:
        """Control the music that is playing.

        To change the volume, use quieter or louder: they start from the real
        current volume, so do not calculate it yourself. Choose the amount by the
        request: about 5 for "a little", 15 when not specified, 30 for "a lot",
        or the number the user gave. Use the volume action only when the user
        asks for an exact volume, such as "set it to 30".

        repeat_song plays the current song again and again, and repeat_queue the
        whole queue, until repeat_off. play_songs also ends a repeat, so to play
        something on repeat call play_songs first.
        """
        if action == "volume":
            if volume is None:
                raise ToolError("The volume action needs a volume between 0 and 100.")
            player.set_volume(volume)
        elif action in ("quieter", "louder"):
            player.change_volume(amount if action == "louder" else -amount)
        elif action.startswith("repeat_"):
            player.set_repeat(action.removeprefix("repeat_"))
        else:
            getattr(player, action)()
        return describe_player(player)

    @mcp.tool()
    def seek(
        action: Literal["forward", "back", "to", "near_end"],
        seconds: Annotated[
            int | None,
            Field(
                ge=0,
                description="forward and back: how far (default 30). to: the position from "
                "the start of the song (required). near_end: how much to leave (default 15)",
            ),
        ] = None,
    ) -> dict[str, Any]:
        """Jump to another place inside the current song.

        Examples: "skip a minute" is forward 60, "go to minute 2" is to 120, and
        "go to the end of the song" is near_end. To move to another song, use
        player_control.
        """
        if action == "to":
            if seconds is None:
                raise ToolError("The to action needs seconds: the position in the song.")
            player.seek(seconds)
        elif action == "near_end":
            player.seek_near_end(15 if seconds is None else seconds)
        else:
            change = 30 if seconds is None else seconds
            player.seek_by(change if action == "forward" else -change)
        return describe_player(player)

    @mcp.tool(annotations=READ_ONLY)
    def now_playing() -> dict[str, Any]:
        """Get the current song, its position, the volume and the next songs."""
        return describe_player(player)

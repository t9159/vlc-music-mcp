"""The MCP server: starts the parts, connects them and closes them. The tools are in tools/.

Never print here: stdout carries the MCP protocol.
"""

from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path
from typing import Any

from mcp.server.fastmcp import FastMCP

from .config import Config, ConfigError, load_config
from .learning.tracker import Tracker
from .playback.models import PlayerError
from .playback.player import Player
from .storage.backup import backup_daily
from .storage.db import Database, StorageError
from .tools import library, playback, playlists, taste

log = logging.getLogger(__name__)

INSTRUCTIONS = """\
Plays songs stored on the user's computer. When the user does not name the songs
("play me a song", "something I like"), use create_playlist, which chooses by
their taste. For a named song, get its id from search_songs and then play it.
If the library is empty, call scan_library first.
Song names are often in Hebrew; if a search finds nothing, try fewer words or
the name in the other language."""


class LoggedMCP(FastMCP):
    """Writes the name of every tool that is used to the log, to see what the model chose."""

    async def call_tool(self, name: str, arguments: dict[str, Any]) -> Any:
        log.info("Tool used: %s", name)
        return await super().call_tool(name, arguments)


def create_server(config: Config, db: Database, player: Player) -> FastMCP:
    """Define the tools for one user."""
    mcp = LoggedMCP("music", instructions=INSTRUCTIONS)
    library.register(mcp, config, db)
    playback.register(mcp, config, db, player)
    playlists.register(mcp, config, db, player)
    taste.register(mcp, config, db, player)
    return mcp


def main() -> None:
    parser = argparse.ArgumentParser(prog="music_mcp.server", description="Local music MCP server")
    parser.add_argument("--user", help="whose data to use (default: the Windows user name)")
    parser.add_argument("--config", type=Path, help="another config.toml")
    args = parser.parse_args()

    try:
        config = load_config(args.user, args.config)
        db = Database(config.db_path)
        player = Player(Tracker(db, config.settings).record)
    except (ConfigError, StorageError, PlayerError) as exc:
        sys.exit(f"music-mcp: {exc}")  # goes to stderr

    try:
        if config.backup_dir:
            backup_daily(db, config.backup_dir)
        create_server(config, db, player).run()
    finally:
        player.close()  # also saves the song that is playing now
        db.close()


if __name__ == "__main__":
    main()

"""Tools about which songs there are: scan_library and search_songs."""

from __future__ import annotations

from typing import Annotated, Any

import anyio
from mcp.server.fastmcp import FastMCP
from mcp.server.fastmcp.exceptions import ToolError
from mcp.types import ToolAnnotations
from pydantic import Field

from ..config import Config
from ..library.scanner import scan
from ..storage import songs
from ..storage.db import Database
from .describe import describe_song

READ_ONLY = ToolAnnotations(readOnlyHint=True)


def register(mcp: FastMCP, config: Config, db: Database) -> None:
    @mcp.tool()
    async def scan_library(
        full: Annotated[
            bool, Field(description="Read every file again, for example after ignore_names changed")
        ] = False,
    ) -> dict[str, Any]:
        """Update the song library from the user's music folders.

        Use when the library is empty, or when the user added, changed or
        removed songs. The song files themselves are never changed.
        """
        # A long scan runs in a thread, so the server keeps answering meanwhile.
        result = await anyio.to_thread.run_sync(
            lambda: scan(
                db, config.libraries, config.ignore_names, full, config.scan_timeout_seconds
            )
        )
        answer = {
            "added": result.added,
            "updated": result.updated,
            "unchanged": result.unchanged,
            "missing": result.missing,
            "failed_total": len(result.failed),
            "failed": result.failed[:10],
            "unavailable_folders": result.unavailable,
            "songs_in_library": songs.search(db, "", 0)[1],
        }
        if result.timed_out:
            answer["timed_out"] = (
                f"The scan stopped after {config.scan_timeout_seconds:g} seconds, and what was "
                "read is saved. "
                # A full scan reads everything again, so repeating it would not get further.
                + (
                    "To finish a full scan, raise scan_timeout_seconds in config.toml and "
                    "restart the server."
                    if full
                    else "Call scan_library again to continue. If nothing more is added, raise "
                    "scan_timeout_seconds in config.toml and restart the server."
                )
            )
        return answer

    @mcp.tool(annotations=READ_ONLY)
    def search_songs(
        query: Annotated[
            str, Field(description="Words from the title, artist, album or genre")
        ] = "",
        limit: Annotated[int, Field(ge=1, le=100)] = 20,
    ) -> dict[str, Any]:
        """Find songs the user named, and get the ids needed to play them.

        Not for choosing songs yourself: for a request without a name, such as
        "play me a song", use create_playlist. Without words, only the number of
        songs in the library is returned.

        A song matches when it contains all the words. Use only the words of the
        name itself, without words like "songs by".
        """
        rows, total = songs.search(db, query, limit)
        if not total and not songs.search(db, "", 0)[1]:
            raise ToolError("The library is empty. Call scan_library first.")
        if not songs.normalize(query):
            # A list of all songs always starts with the same ones, and the model
            # used to pick from it instead of asking for a varied choice.
            return {"total": total, "note": "To play without a song name, use create_playlist."}
        return {"total": total, "songs": [describe_song(row) for row in rows]}

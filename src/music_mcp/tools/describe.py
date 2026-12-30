"""The wording of the tools' answers: short, and only the details the model needs."""

from __future__ import annotations

import sqlite3
from typing import Any

from ..playback.models import Track
from ..playback.player import Player


def clock(seconds: float) -> str:
    return f"{int(seconds) // 60}:{int(seconds) % 60:02}"


def describe_song(row: sqlite3.Row) -> dict[str, Any]:
    song = {key: row[key] for key in ("id", "title", "artist", "album", "genre", "year")}
    song["length"] = clock(row["duration"])
    return {key: value for key, value in song.items() if value not in ("", None)}


def describe_track(track: Track) -> dict[str, Any]:
    return {"id": track.song_id, "title": track.title, "artist": track.artist}


def describe_player(player: Player) -> dict[str, Any]:
    status = player.status()
    result: dict[str, Any] = {"state": status.state}
    if status.volume is not None:
        result["volume"] = status.volume
    if status.repeat != "off":
        result["repeat"] = status.repeat
    if status.track:
        result["song"] = describe_track(status.track)
        result["position"] = f"{clock(status.position)} / {clock(status.track.duration)}"
    result["upcoming"] = [describe_track(track) for track in status.upcoming[:10]]
    result["upcoming_total"] = len(status.upcoming)
    return result

"""What the player works with: tracks, finished listens, its status and its backend."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Literal, Protocol

EndReason = Literal["ended", "next", "previous", "replaced", "stopped", "error"]
Repeat = Literal["off", "song", "queue"]
Notify = Callable[[str, int], None]


class PlayerError(Exception):
    """A request the player cannot carry out, with a message for the user."""


@dataclass(frozen=True)
class Track:
    song_id: int
    path: Path
    title: str
    artist: str = ""
    duration: float = 0.0
    source: str = "user"  # who chose it: user, playlist or radio


@dataclass(frozen=True)
class Listen:
    """One finished listen."""

    track: Track
    started_at: float
    listened: float  # seconds that were really played, without pauses and jumps
    reason: EndReason


@dataclass(frozen=True)
class Status:
    state: Literal["playing", "paused", "stopped"]
    track: Track | None
    position: float
    volume: int | None  # None until a song has played, as it is not known before
    upcoming: tuple[Track, ...]
    repeat: Repeat


class Backend(Protocol):
    """What the player needs from VLC. Tests replace it with a silent fake."""

    def play(self, path: Path, token: int) -> None: ...
    def set_paused(self, paused: bool) -> None: ...
    def stop(self) -> None: ...
    def position(self) -> float: ...
    def seek(self, position: float) -> None: ...
    def volume(self) -> int | None: ...
    def set_volume(self, volume: int) -> None: ...
    def close(self) -> None: ...

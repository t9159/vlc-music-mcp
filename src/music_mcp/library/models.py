"""The details of one song, and the summary of one scan."""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class SongInfo:
    title: str
    artist: str = ""
    album: str = ""
    genre: str = ""
    year: int | None = None
    duration: float = 0.0


@dataclass
class ScanResult:
    added: int = 0
    updated: int = 0
    unchanged: int = 0
    missing: int = 0
    failed: list[str] = field(default_factory=list)
    unavailable: list[str] = field(default_factory=list)
    timed_out: bool = False  # stopped before the end; what was read is saved

"""Finds what is new, changed or missing in the music folders, and saves it."""

from __future__ import annotations

import logging
import math
import os
from collections.abc import Iterable, Mapping
from dataclasses import asdict
from pathlib import Path
from time import monotonic

from ..storage import songs
from ..storage.db import Database
from .models import ScanResult, SongInfo
from .names import song_details
from .tags import read_tags

log = logging.getLogger(__name__)

EXTENSIONS = {".mp3", ".flac", ".m4a", ".ogg", ".wav", ".wma"}


def read_song(path: Path, rel_path: str, ignored: frozenset[str] = frozenset()) -> SongInfo:
    """Read the details from the file, and guess the ones it does not contain."""
    tags, duration = read_tags(path)
    return song_details(tags, duration, rel_path, ignored)


def _find_files(root: Path, deadline: float) -> tuple[dict[str, os.stat_result], list[str]]:
    """Return the music files under root, and the folders that could not be read.

    After the deadline the search stops, so the files are only a part.
    """
    files: dict[str, os.stat_result] = {}
    unreadable: list[str] = []

    def on_error(exc: OSError) -> None:
        log.warning("Cannot read folder: %s", exc)
        unreadable.append(Path(exc.filename).relative_to(root).as_posix())

    for folder, _, names in os.walk(root, onerror=on_error):
        for name in names:
            if monotonic() >= deadline:
                return files, unreadable
            path = Path(folder, name)
            if path.suffix.lower() in EXTENSIONS:
                rel_path = path.relative_to(root).as_posix()
                try:
                    files[rel_path] = path.stat()
                except OSError as exc:
                    log.warning("Cannot read file: %s", exc)
                    unreadable.append(rel_path)
    return files, unreadable


def _is_inside(rel_path: str, folders: list[str]) -> bool:
    return any(f in (".", rel_path) or rel_path.startswith(f + "/") for f in folders)


def scan(
    db: Database,
    libraries: dict[str, Path],
    ignore_names: Iterable[str] = (),
    full: bool = False,
    timeout: float = math.inf,
) -> ScanResult:
    """Bring the songs table up to date with the music folders.

    A full scan also reads files that did not change, for example after
    ignore_names was edited.

    After timeout seconds the scan stops and keeps what it already read, and the
    next scan goes on from there. The time is checked between files, so one read
    that hangs is not interrupted.
    """
    deadline = monotonic() + timeout
    result = ScanResult()
    ignored = frozenset(name.strip().casefold() for name in ignore_names)
    for library, root in libraries.items():
        # A disconnected drive must not turn all of its songs into missing ones.
        if not root.is_dir():
            log.warning("Music folder %s is not available: %s", library, root)
            result.unavailable.append(library)
            continue
        _scan_library(db, library, root, ignored, full, deadline, result)
        if result.timed_out:
            log.warning("The scan stopped after %s seconds", timeout)
            break
    return result


def _scan_library(
    db: Database,
    library: str,
    root: Path,
    ignored: frozenset[str],
    full: bool,
    deadline: float,
    result: ScanResult,
) -> None:
    known = songs.known_files(db, library)
    files, unreadable = _find_files(root, deadline)
    if monotonic() >= deadline:  # a partial list would turn the other songs into missing ones
        result.timed_out = True
        return
    changed = _read_changed(library, root, files, known, ignored, full, deadline, result)
    gone = _find_gone(files, known, unreadable)
    result.missing += len(gone)
    songs.save_scan(db, library, changed, gone)


def _read_changed(
    library: str,
    root: Path,
    files: dict[str, os.stat_result],
    known: Mapping[str, Mapping],
    ignored: frozenset[str],
    full: bool,
    deadline: float,
    result: ScanResult,
) -> list[dict]:
    """Read the files that are new or whose time or size changed, until the deadline."""
    changed = []
    for rel_path, stat in files.items():
        row = known.get(rel_path)
        if (
            not full
            and row is not None
            and not row["missing"]
            and (row["mtime"], row["size"]) == (stat.st_mtime, stat.st_size)
        ):
            result.unchanged += 1
            continue
        if monotonic() >= deadline:
            result.timed_out = True
            break
        try:
            info = read_song(root / rel_path, rel_path, ignored)
        except Exception as exc:  # one damaged file must not stop the scan
            log.warning("Cannot read %s/%s: %s", library, rel_path, exc)
            result.failed.append(f"{library}/{rel_path}")
            continue
        changed.append(
            {**asdict(info), "rel_path": rel_path, "mtime": stat.st_mtime, "size": stat.st_size}
        )
        if row is None:
            result.added += 1
        else:
            result.updated += 1
    return changed


def _find_gone(
    files: dict[str, os.stat_result],
    known: Mapping[str, Mapping],
    unreadable: list[str],
) -> list[str]:
    """Known songs whose file is gone. Songs in folders that could not be read are kept."""
    return [
        rel_path
        for rel_path, row in known.items()
        if rel_path not in files and not row["missing"] and not _is_inside(rel_path, unreadable)
    ]

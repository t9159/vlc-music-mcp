"""Decides what each finished listen means and saves it for learning."""

from __future__ import annotations

from typing import Literal

from ..config import Settings
from ..playback.models import Listen
from ..storage.db import Database
from ..storage.listens import save_listen

Outcome = Literal["completed", "partial", "skipped", "stopped"]


def classify(listen: Listen, settings: Settings) -> Outcome | None:
    """Return the meaning of a listen, or None if it says nothing about taste."""
    if listen.reason == "error":
        return None

    duration = listen.track.duration
    if duration <= 0:  # unknown length, so there is no way to tell how much was heard
        return "completed" if listen.reason == "ended" else "stopped"
    heard = listen.listened / duration
    if heard >= settings.complete_above:
        return "completed"
    if heard >= settings.skip_below:
        return "partial"
    # Only moving on to another song is a dislike. Stopping the music, going back
    # to the previous song or jumping to the end says nothing about this one.
    return "skipped" if listen.reason in ("next", "replaced") else "stopped"


class Tracker:
    """Saves listens in one user's database. Pass record to Player as on_finished."""

    def __init__(self, db: Database, settings: Settings) -> None:
        self._db = db
        self._settings = settings

    def record(self, listen: Listen) -> None:
        outcome = classify(listen, self._settings)
        if outcome is None:
            return
        save_listen(
            self._db,
            song_id=listen.track.song_id,
            started_at=listen.started_at,
            listened=listen.listened,
            duration=listen.track.duration,
            outcome=outcome,
            source=listen.track.source,
        )

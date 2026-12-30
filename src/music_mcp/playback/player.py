"""The queue and the playback commands, and reporting every finished listen."""

from __future__ import annotations

import logging
import queue
import random
import threading
import time
from collections.abc import Callable, Iterable

from .models import Backend, EndReason, Listen, Notify, PlayerError, Repeat, Status, Track
from .vlc_backend import VlcBackend
from .volume import Volume

log = logging.getLogger(__name__)


class Player:
    """The queue and the playback commands. Safe to use from several threads."""

    def __init__(
        self,
        on_finished: Callable[[Listen], None],
        backend: Callable[[Notify], Backend] = VlcBackend,
    ) -> None:
        self._on_finished = on_finished
        self._lock = threading.RLock()
        self._events: queue.Queue[tuple[str, int] | None] = queue.Queue()
        self._backend = backend(lambda kind, token: self._events.put((kind, token)))
        self._volume = Volume(self._backend)

        self._queue: list[Track] = []
        self._index = 0  # the current song; len(queue) once the queue is finished
        self._repeat: Repeat = "off"
        self._failures = 0  # songs in a row that could not be played
        self._active = False  # a song is loaded, playing or paused
        self._paused = False
        self._started_at = 0.0
        # The seconds heard are those before the last jump, plus those since it.
        self._heard_before = 0.0
        self._heard_from = 0.0  # the position the last jump landed on
        # Changes with every song, so a late event of an old song is ignored.
        self._token = 0

        self._worker = threading.Thread(target=self._run, name="player", daemon=True)
        self._worker.start()

    # Commands

    def play(self, tracks: Iterable[Track]) -> None:
        """Replace the queue and start playing. A new queue starts without repeat."""
        tracks = list(tracks)
        if not tracks:
            raise PlayerError("There are no songs to play.")
        with self._lock:
            self._finish("replaced")
            self._queue = tracks
            self._repeat = "off"
            self._failures = 0
            self._start(0)

    def add(self, tracks: Iterable[Track], play_next: bool = False) -> None:
        """Add songs to the end of the queue, or right after the current song."""
        with self._lock:
            queue_finished = self._index >= len(self._queue)
            at = self._index + 1 if play_next and not queue_finished else len(self._queue)
            self._queue[at:at] = tracks
            if queue_finished and self._index < len(self._queue):
                self._start(self._index)

    def remove(self, song_ids: Iterable[int]) -> None:
        """Remove songs that have not played yet. The current song goes on."""
        ids = set(song_ids)
        with self._lock:
            upcoming = self._upcoming()
            unknown = ids - {track.song_id for track in upcoming}
            if unknown:
                raise PlayerError(
                    f"Not among the upcoming songs: {sorted(unknown)}. Nothing was removed. "
                    "To leave the current song, move to the next one."
                )
            self._set_upcoming([track for track in upcoming if track.song_id not in ids])

    def clear(self) -> None:
        """Remove all the upcoming songs. The current song goes on."""
        with self._lock:
            self._set_upcoming([])

    def shuffle(self) -> None:
        """Mix the upcoming songs. The current song goes on."""
        with self._lock:
            upcoming = self._upcoming()
            random.shuffle(upcoming)
            self._set_upcoming(upcoming)

    def set_repeat(self, repeat: Repeat) -> None:
        """Repeat the current song or the whole queue, or stop repeating."""
        with self._lock:
            if repeat == "song" and self._index >= len(self._queue):
                raise PlayerError("There is no current song to repeat.")
            if repeat == "queue" and not self._queue:
                raise PlayerError("The queue is empty.")
            self._repeat = repeat

    def pause(self) -> None:
        with self._lock:
            if not self._active:
                raise PlayerError("Nothing is playing.")
            self._paused = True
            self._backend.set_paused(True)

    def resume(self) -> None:
        """Continue after a pause, or start the current song again after a stop."""
        with self._lock:
            if self._active:
                self._paused = False
                self._backend.set_paused(False)
            elif self._index < len(self._queue) or (self._queue and self._repeat == "queue"):
                self._start(self._index)
            else:
                raise PlayerError("The queue is empty.")

    def next(self) -> None:
        with self._lock:
            if self._index >= len(self._queue):
                raise PlayerError("There is no next song.")
            self._finish("next")
            self._move(self._index + 1)

    def previous(self) -> None:
        """Go back one song. On the first song, start it again, or go to the last in a repeat."""
        with self._lock:
            if not self._queue:
                raise PlayerError("The queue is empty.")
            self._finish("previous")
            index = self._index - 1
            self._move(index % len(self._queue) if self._repeat == "queue" else max(index, 0))

    def stop(self) -> None:
        with self._lock:
            self._finish("stopped")
            self._backend.stop()

    def seek(self, position: float) -> None:
        """Jump to a position in the current song, in seconds from its start."""
        with self._lock:
            self._jump(position)

    def seek_by(self, change: float) -> None:
        """Jump forward, or back when change is negative."""
        with self._lock:
            self._jump(self._backend.position() + change)

    def seek_near_end(self, seconds: float) -> None:
        """Jump to the last seconds of the current song."""
        with self._lock:
            if self._active and not self._queue[self._index].duration:
                raise PlayerError("The length of this song is not known.")
            self._jump(self._queue[self._index].duration - seconds if self._active else 0)

    def set_volume(self, volume: int) -> None:
        with self._lock:
            self._volume.request(volume)

    def change_volume(self, change: int) -> None:
        """Make the music louder or quieter, starting from the real volume."""
        with self._lock:
            self._volume.change(change)

    def status(self) -> Status:
        with self._lock:
            current = self._queue[self._index] if self._index < len(self._queue) else None
            return Status(
                state="stopped" if not self._active else "paused" if self._paused else "playing",
                track=current,
                position=self._backend.position() if self._active else 0.0,
                volume=self._volume.current(),
                upcoming=tuple(self._upcoming()),
                repeat=self._repeat,
            )

    def close(self) -> None:
        """Stop playing and release VLC. The player cannot be used afterwards."""
        self.stop()
        self._events.put(None)
        self._worker.join(timeout=5)
        self._backend.close()

    # Internal. The lock is held in all of these except _run.

    def _upcoming(self) -> list[Track]:
        """The next songs. When the queue repeats, the earlier songs come after them."""
        upcoming = self._queue[self._index + 1 :]
        return upcoming + self._queue[: self._index] if self._repeat == "queue" else upcoming

    def _set_upcoming(self, tracks: list[Track]) -> None:
        if self._repeat == "queue":  # the earlier songs are in tracks too
            current = self._queue[self._index : self._index + 1]
            self._queue = current + tracks
            self._index = 0 if current else len(self._queue)
        else:
            self._queue[self._index + 1 :] = tracks

    def _move(self, index: int) -> None:
        """Go to another song by request, which also ends the repeat of one song."""
        if self._repeat == "song" and index != self._index:
            self._repeat = "off"
        self._start(index)

    def _start(self, index: int) -> None:
        """Play the song at index, or the first one after it whose file exists."""
        order = list(range(index, len(self._queue)))
        if self._repeat == "queue":
            order += range(min(index, len(self._queue)))
        for index in order:
            track = self._queue[index]
            if track.path.is_file():
                self._index = index
                self._token += 1
                self._active = True
                self._paused = False
                self._started_at = time.time()
                self._heard_before = self._heard_from = 0.0
                self._backend.play(track.path, self._token)
                return
            log.warning("Skipping a missing file: %s", track.path)
        self._index = len(self._queue)
        self._backend.stop()

    def _jump(self, position: float) -> None:
        if not self._active:
            raise PlayerError("Nothing is playing.")
        duration = self._queue[self._index].duration
        if duration:  # leave a moment, so the song ends by itself and the next one starts
            position = min(position, duration - 1)
        position = max(position, 0.0)
        self._heard_before = self._heard(self._backend.position())
        self._heard_from = position
        self._backend.seek(position)

    def _heard(self, position: float) -> float:
        """The seconds really played until position, without the parts jumped over."""
        return self._heard_before + max(position - self._heard_from, 0.0)

    def _finish(self, reason: EndReason) -> None:
        """Report the current song, if there is one."""
        if not self._active:
            return
        track = self._queue[self._index]
        if track.duration and reason == "ended":
            listened = self._heard(track.duration)
        else:
            listened = self._heard(self._backend.position())
        if track.duration:  # a part that was heard twice must not count as more than the song
            listened = min(listened, track.duration)
        self._active = False
        self._paused = False
        self._token += 1
        try:
            self._on_finished(Listen(track, self._started_at, listened, reason))
        except Exception:  # a failed report must not stop the music
            log.exception("Could not report a finished song")

    def _run(self) -> None:
        """The worker thread: handles VLC's events outside of VLC's own thread."""
        while True:
            event = self._events.get()
            try:
                if event is None:
                    return
                with self._lock:
                    self._handle(*event)
            except Exception:
                log.exception("Could not handle the player event %s", event)
            finally:
                self._events.task_done()

    def _handle(self, kind: str, token: int) -> None:
        if token != self._token or not self._active:
            return
        if kind == "progress":
            self._volume.confirm()
            if self._heard(self._backend.position()) > 0:
                self._failures = 0
            return
        if kind == "playing":
            # VLC may ignore a pause that was requested before the sound opened.
            if self._paused:
                self._backend.set_paused(True)
            return
        # VLC can report a damaged file as a song that ended before it began.
        played = kind == "ended" and self._heard(self._backend.position()) > 0
        if not played:
            log.warning("Could not play %s", self._queue[self._index].path)
        self._finish("ended" if played else "error")
        if played:
            self._failures = 0
            self._start(self._index if self._repeat == "song" else self._index + 1)
            return
        # Damaged files must not be tried again and again by a repeat.
        self._failures += 1
        if self._failures >= len(self._queue):
            self._repeat = "off"
        self._move(self._index + 1)

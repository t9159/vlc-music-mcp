"""The volume: the requested one, the real one and the last one known.

Windows remembers the volume between runs, so the real one is read from VLC and
never assumed. VLC ignores a volume set before the sound is open, so a request
is repeated until VLC confirms it.
"""

from __future__ import annotations

from .models import Backend, PlayerError


class Volume:
    """Not thread-safe by itself: Player calls it while holding its own lock."""

    def __init__(self, backend: Backend) -> None:
        self._backend = backend
        self._last: int | None = None
        self._wanted: int | None = None  # requested, not yet confirmed by VLC

    def current(self) -> int | None:
        """The requested volume, else the real one, else the last one known."""
        if self._wanted is not None:
            return self._wanted
        real = self._backend.volume()
        if real is not None:
            self._last = real
        return self._last

    def request(self, volume: int) -> None:
        """Ask for an exact volume between 0 and 100."""
        if not 0 <= volume <= 100:
            raise PlayerError("The volume must be between 0 and 100.")
        self._wanted = volume
        self._backend.set_volume(volume)

    def change(self, change: int) -> None:
        """Make the music louder or quieter, starting from the real volume."""
        current = self.current()
        if current is None:
            raise PlayerError("The volume is not known yet. Play a song first.")
        self.request(max(0, min(100, current + change)))

    def confirm(self) -> None:
        """Send the request again until VLC really uses it."""
        if self._wanted is None:
            return
        real = self._backend.volume()
        if real is not None and abs(real - self._wanted) <= 1:  # VLC may round
            self._last = real
            self._wanted = None
        else:
            self._backend.set_volume(self._wanted)

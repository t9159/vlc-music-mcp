"""Plays one file at a time with VLC. The only code that talks to VLC."""

from __future__ import annotations

from pathlib import Path

from .models import Notify, PlayerError


class VlcBackend:
    """Plays one file at a time with VLC.

    VLC calls the event functions from its own thread, where calling VLC again
    can deadlock. They therefore only save a number or call notify.
    """

    def __init__(self, notify: Notify) -> None:
        try:
            import vlc

            self._instance = vlc.Instance("--quiet", "--no-video")
            self._player = self._instance.media_player_new()
        except Exception as exc:
            raise PlayerError(
                "VLC could not be loaded. Install VLC with the same bitness as Python."
            ) from exc
        self._notify = notify
        self._token = 0
        self._position = 0.0

        events = self._player.event_manager()
        for event_type, kind in (
            (vlc.EventType.MediaPlayerPlaying, "playing"),
            (vlc.EventType.MediaPlayerEndReached, "ended"),
            (vlc.EventType.MediaPlayerEncounteredError, "error"),
        ):
            events.event_attach(event_type, lambda _, kind=kind: notify(kind, self._token))
        events.event_attach(vlc.EventType.MediaPlayerTimeChanged, self._on_time)

    def _on_time(self, event) -> None:
        self._position = event.u.new_time / 1000
        self._notify("progress", self._token)

    def play(self, path: Path, token: int) -> None:
        self._player.stop()
        self._token = token
        self._position = 0.0
        media = self._instance.media_new_path(str(path))
        self._player.set_media(media)
        media.release()
        if self._player.play() == -1:
            self._notify("error", token)

    def set_paused(self, paused: bool) -> None:
        self._player.set_pause(int(paused))

    def stop(self) -> None:
        self._player.stop()

    def position(self) -> float:
        return self._position

    def seek(self, position: float) -> None:
        """Jump to a position in seconds. During a pause VLC does not report the change."""
        self._player.set_time(int(position * 1000))
        self._position = position

    def volume(self) -> int | None:
        """The real volume, or None while no sound is open."""
        volume = self._player.audio_get_volume()
        return volume if volume >= 0 else None

    def set_volume(self, volume: int) -> None:
        self._player.audio_set_volume(volume)

    def close(self) -> None:
        self._player.stop()
        self._player.release()
        self._instance.release()

import pytest
from helpers import FakeBackend

from music_mcp.playback.models import PlayerError, Track
from music_mcp.playback.player import Player


class Setup:
    def __init__(self, folder):
        self.folder = folder
        self.listens = []
        self.player = Player(self.listens.append, backend=self._make_backend)

    def _make_backend(self, notify):
        self.backend = FakeBackend(notify)
        return self.backend

    def tracks(self, names, exists=True):
        result = []
        for number, name in enumerate(names):
            path = self.folder / f"{name}.mp3"
            if exists:
                path.touch()
            result.append(Track(number, path, name, duration=100))
        return result

    def event(self, kind, token=None):
        """Send an event the way VLC does, and wait until it was handled."""
        self.backend.notify(kind, self.backend.token if token is None else token)
        self.player._events.join()

    def sound_opens(self):
        self.backend.sound_open = True
        self.event("progress")

    def song_ends(self):
        self.backend.seconds = 99.8
        self.event("ended")

    @property
    def reported(self):
        return [(x.track.title, x.listened, x.reason) for x in self.listens]


@pytest.fixture
def s(tmp_path):
    setup = Setup(tmp_path)
    yield setup
    setup.player.close()


def test_plays_the_whole_queue(s):
    s.player.play(s.tracks("abc"))
    played = []
    for _ in range(3):
        played.append(s.backend.playing)
        s.song_ends()
    assert played == ["a", "b", "c"]
    assert s.reported == [("a", 100, "ended"), ("b", 100, "ended"), ("c", 100, "ended")]
    assert s.player.status().state == "stopped"
    assert s.backend.playing is None


def test_next_and_previous(s):
    s.player.play(s.tracks("ab"))
    s.backend.seconds = 10
    s.player.next()
    assert s.backend.playing == "b"
    s.backend.seconds = 20
    s.player.previous()
    assert s.backend.playing == "a"
    s.player.previous()
    assert s.backend.playing == "a"
    assert s.reported == [("a", 10, "next"), ("b", 20, "previous"), ("a", 0, "previous")]


def test_next_on_the_last_song_stops(s):
    s.player.play(s.tracks("a"))
    s.player.next()
    assert s.player.status().state == "stopped"
    with pytest.raises(PlayerError):
        s.player.next()
    s.player.previous()
    assert s.backend.playing == "a"


def test_pause_and_resume(s):
    s.player.play(s.tracks("a"))
    s.player.pause()
    assert (s.player.status().state, s.backend.paused) == ("paused", True)
    s.player.resume()
    assert (s.player.status().state, s.backend.paused) == ("playing", False)
    assert s.listens == []


def test_pause_before_the_sound_opened_is_kept(s):
    s.player.play(s.tracks("a"))
    s.player.pause()
    s.backend.paused = False  # VLC ignored the request
    s.event("playing")
    assert s.backend.paused


def test_seek_stays_inside_the_song(s):
    s.player.play(s.tracks("a"))
    positions = []
    for command, value in (
        (s.player.seek_by, 30), (s.player.seek_by, -10), (s.player.seek_by, -90),
        (s.player.seek, 70), (s.player.seek_near_end, 15), (s.player.seek_by, 60),
    ):  # fmt: skip
        command(value)
        positions.append(s.player.status().position)
    assert positions == [30, 20, 0, 70, 85, 99]


def test_only_seconds_really_played_are_reported(s):
    s.player.play(s.tracks("abc"))
    s.backend.seconds = 20
    s.player.seek_near_end(15)
    s.song_ends()  # heard 0-20 and 85-100
    s.backend.seconds = 40
    s.player.seek_by(-10)
    s.backend.seconds = 35
    s.player.next()  # heard 0-40 and 30-35; the jump of "a" is forgotten
    s.backend.seconds = 90
    s.player.seek(0)
    s.song_ends()  # heard almost twice
    assert s.reported == [("a", 35, "ended"), ("b", 45, "next"), ("c", 100, "ended")]


def test_seek_during_a_pause_keeps_the_pause(s):
    s.player.play(s.tracks("a"))
    s.player.pause()
    s.player.seek(50)
    assert (s.player.status().state, s.player.status().position) == ("paused", 50)


def test_stop_and_start_again(s):
    s.player.play(s.tracks("ab"))
    s.backend.seconds = 5
    s.player.stop()
    s.player.stop()
    assert s.reported == [("a", 5, "stopped")]
    assert s.backend.playing is None
    s.player.resume()
    assert s.backend.playing == "a"


def test_playing_something_else_replaces_the_queue(s):
    s.player.play(s.tracks("ab"))
    s.backend.seconds = 7
    s.player.play(s.tracks("c"))
    assert s.reported == [("a", 7, "replaced")]
    assert s.backend.playing == "c"
    assert s.player.status().upcoming == ()


def test_add_to_queue(s):
    s.player.play(s.tracks("ab"))
    s.player.add(s.tracks("c"))
    s.player.add(s.tracks("d"), play_next=True)
    assert [t.title for t in s.player.status().upcoming] == ["d", "b", "c"]
    assert s.backend.playing == "a"


def test_add_starts_playing_only_when_the_queue_is_finished(s):
    s.player.add(s.tracks("a"))
    assert s.backend.playing == "a"
    s.player.stop()
    s.player.add(s.tracks("b"))
    assert s.backend.playing is None


def upcoming(s):
    return "".join(track.title for track in s.player.status().upcoming)


def test_edit_the_upcoming_songs(s, monkeypatch):
    monkeypatch.setattr("random.shuffle", lambda items: items.reverse())
    s.player.play(s.tracks("abcde"))
    s.player.next()
    s.player.shuffle()
    assert upcoming(s) == "edc"
    s.player.remove([3])
    assert upcoming(s) == "ec"
    for song_id in (1, 0):  # the current song, and one that already played
        with pytest.raises(PlayerError):
            s.player.remove([2, song_id])
    assert upcoming(s) == "ec"
    s.player.clear()
    assert (upcoming(s), s.backend.playing, len(s.listens)) == ("", "b", 1)
    s.player.previous()
    assert s.backend.playing == "a"


def test_repeat_song_until_moving_on(s):
    s.player.play(s.tracks("ab"))
    s.player.set_repeat("song")
    s.song_ends()
    s.song_ends()
    assert s.backend.playing == "a"
    assert s.reported == [("a", 100, "ended")] * 2
    s.player.next()
    assert (s.backend.playing, s.player.status().repeat) == ("b", "off")


def test_repeat_queue(s):
    s.player.play(s.tracks("abc"))
    s.player.set_repeat("queue")
    s.player.previous()
    assert (s.backend.playing, upcoming(s)) == ("c", "ab")
    s.song_ends()
    s.player.next()
    assert (s.backend.playing, upcoming(s)) == ("b", "ca")
    s.player.remove([0])  # a song that already played would come again
    s.song_ends()
    s.song_ends()
    assert (s.backend.playing, upcoming(s)) == ("b", "c")
    s.player.play(s.tracks("d"))
    assert s.player.status().repeat == "off"


def test_repeat_a_queue_that_already_finished(s):
    s.player.play(s.tracks("ab"))
    s.song_ends()
    s.song_ends()
    s.player.set_repeat("queue")
    s.player.resume()
    assert (s.backend.playing, upcoming(s)) == ("a", "b")


@pytest.mark.parametrize("repeat", ["song", "queue"])
def test_repeat_does_not_try_damaged_files_forever(s, repeat):
    s.player.play(s.tracks("ab"))
    s.player.set_repeat(repeat)
    s.event("error")
    assert s.backend.playing == "b"
    s.event("error")
    assert s.player.status().state == "stopped"


def test_repeat_queue_stops_when_all_files_are_gone(s):
    tracks = s.tracks("ab")
    s.player.play(tracks)
    s.player.set_repeat("queue")
    for track in tracks:
        track.path.unlink()
    s.song_ends()
    assert s.player.status().state == "stopped"


def test_late_event_of_an_old_song_is_ignored(s):
    s.player.play(s.tracks("abc"))
    old_token = s.backend.token
    s.player.next()
    s.backend.seconds = 1
    s.event("ended", old_token)
    assert s.backend.playing == "b"


def test_missing_and_damaged_files_are_skipped(s):
    s.player.play(s.tracks(["gone"], exists=False) + s.tracks(["bad1", "bad2", "good"]))
    assert s.backend.playing == "bad1"
    s.event("error")
    s.event("ended")  # ended without playing anything
    assert s.backend.playing == "good"
    assert s.reported == [("bad1", 0, "error"), ("bad2", 0, "error")]


def test_starts_from_the_real_volume(s):
    assert s.player.status().volume is None
    with pytest.raises(PlayerError):
        s.player.change_volume(-15)
    s.player.play(s.tracks("a"))
    s.sound_opens()
    assert (s.player.status().volume, s.backend.real_volume) == (40, 40)


@pytest.mark.parametrize("change, expected", [(-15, 25), (-3, 37), (30, 70), (-90, 0), (90, 100)])
def test_quieter_and_louder(s, change, expected):
    s.player.play(s.tracks("a"))
    s.sound_opens()
    s.player.change_volume(change)
    assert (s.player.status().volume, s.backend.real_volume) == (expected, expected)


def test_volume_set_before_the_sound_opened_is_applied(s):
    s.player.set_volume(30)
    s.player.play(s.tracks("a"))
    s.event("progress")
    assert (s.player.status().volume, s.backend.real_volume) == (30, 40)
    s.sound_opens()
    assert s.backend.real_volume == 30
    with pytest.raises(PlayerError):
        s.player.set_volume(101)


def test_volume_changed_outside_the_player_is_noticed(s):
    s.player.play(s.tracks("a"))
    s.sound_opens()
    s.player.set_volume(50)
    s.event("progress")
    s.backend.real_volume = 20
    s.event("progress")
    assert s.player.status().volume == 20
    s.player.stop()
    assert s.player.status().volume == 20


def test_requests_without_songs_are_explained(s):
    for command in (s.player.pause, s.player.resume, s.player.next, s.player.previous):
        with pytest.raises(PlayerError):
            command()
    for seek in (s.player.seek, s.player.seek_by, s.player.seek_near_end):
        with pytest.raises(PlayerError):
            seek(10)
    for repeat in ("song", "queue"):
        with pytest.raises(PlayerError):
            s.player.set_repeat(repeat)
    with pytest.raises(PlayerError):
        s.player.play([])
    s.player.stop()
    assert s.player.status().track is None


def test_failed_report_does_not_stop_the_music(s):
    def fail(listen):
        raise RuntimeError

    s.player._on_finished = fail
    s.player.play(s.tracks("ab"))
    s.song_ends()
    assert s.backend.playing == "b"


def test_close_reports_the_current_song(tmp_path):
    s = Setup(tmp_path)
    s.player.play(s.tracks("a"))
    s.backend.seconds = 3
    s.player.close()
    assert s.reported == [("a", 3, "stopped")]
    assert s.backend.closed

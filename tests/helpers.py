"""Shared test helpers: a player backend without sound, and silent MP3 files."""

from mutagen.id3 import ID3


class FakeBackend:
    """Records what it was told to do, without playing sound."""

    def __init__(self, notify):
        self.notify = notify
        self.playing = None
        self.paused = False
        self.seconds = 0.0
        self.token = 0
        self.sound_open = False
        self.real_volume = 40  # what Windows remembered from the previous run
        self.closed = False

    def play(self, path, token):
        self.playing, self.token = path.stem, token
        self.paused, self.seconds = False, 0.0
        self.sound_open = False

    def set_paused(self, paused):
        self.paused = paused

    def stop(self):
        self.playing = None
        self.sound_open = False

    def position(self):
        return self.seconds

    def seek(self, position):
        self.seconds = position

    def volume(self):
        return self.real_volume if self.sound_open else None

    def set_volume(self, volume):
        if self.sound_open:  # like VLC, which ignores it otherwise
            self.real_volume = volume

    def close(self):
        self.closed = True


def make_mp3(path, *frames):
    """Write about one second of silent MP3, with the given tags."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes((b"\xff\xfb\x90\x00" + bytes(413)) * 38)
    if frames:
        tags = ID3()
        for frame in frames:
            tags.add(frame)
        tags.save(path)

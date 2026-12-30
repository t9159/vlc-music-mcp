import pytest
from helpers import make_mp3
from mutagen.id3 import TALB, TCON, TDRC, TIT2, TPE1

from music_mcp.library.tags import read_tags


def test_reads_mp3_tags_as_stored(tmp_path):
    path = tmp_path / "a.mp3"
    make_mp3(
        path,
        TIT2(encoding=0, text="ùìåí"),
        TPE1(encoding=3, text=["אמן", "אורח"]),
        TALB(encoding=3, text="  אלבום   ראשון "),
        TCON(encoding=3, text="Pop"),
        TDRC(encoding=3, text="2020-05-01"),
    )
    tags, duration = read_tags(path)
    # Broken Hebrew is left as it is; names.py repairs it.
    assert tags == {
        "title": "ùìåí",
        "artist": "אמן/אורח",
        "album": "אלבום ראשון",
        "genre": "Pop",
        "year": "2020-05-01",
    }
    assert duration == pytest.approx(1, abs=0.1)

import asyncio
import json
import time

import pytest
from mcp.shared.memory import create_connected_server_and_client_session
from helpers import FakeBackend, make_mp3
from mutagen.id3 import TIT2, TPE1

from music_mcp.config import Config, Settings
from music_mcp.learning import generator
from music_mcp.learning.tracker import Tracker
from music_mcp.playback.player import Player
from music_mcp.server import create_server
from music_mcp.storage.db import Database
from music_mcp.tools import library as library_tools


class Client:
    """Calls the tools through the MCP protocol, as a model does."""

    def __init__(self, folder):
        self.music = folder / "מוסיקה"
        self.music.mkdir()
        self.db = Database(folder / "music.db")
        config = Config("a", folder, {"main": self.music}, Settings())
        self.player = Player(Tracker(self.db, config.settings).record, self._make_backend)
        self.server = create_server(config, self.db, self.player)

    def _make_backend(self, notify):
        self.backend = FakeBackend(notify)
        return self.backend

    def _run(self, request):
        async def connect():
            async with create_connected_server_and_client_session(
                self.server._mcp_server
            ) as session:
                return await request(session)

        return asyncio.run(connect())

    def tools(self):
        return self._run(lambda session: session.list_tools()).tools

    def call(self, name, **arguments):
        result = self._run(lambda session: session.call_tool(name, arguments))
        text = result.content[0].text
        return text if result.isError else json.loads(text)

    def add_song(self, title, artist):
        file_name = title.replace('"', "") + ".mp3"  # Windows does not allow " in file names
        make_mp3(
            self.music / file_name,
            TIT2(encoding=3, text=title),
            TPE1(encoding=3, text=artist),
        )

    def ids(self, title=""):
        rows = self.db.query("SELECT id, title FROM songs ORDER BY artist, title")
        return [row["id"] for row in rows if title in row["title"]]


@pytest.fixture
def client(tmp_path):
    c = Client(tmp_path)
    yield c
    c.player.close()
    c.db.close()


@pytest.fixture
def library(client):
    for title in ("ארץ ישראל", "אשריך", 'הקב"ה איתי'):
        client.add_song(title, "אבי")
    client.add_song("Song", "Artist")
    client.call("scan_library")
    return client


def test_every_tool_is_described(client):
    tools = client.tools()
    assert {tool.name for tool in tools} == {
        "scan_library", "search_songs", "play_songs",
        "add_to_queue", "edit_queue", "player_control", "seek", "now_playing", "rate_song", "get_taste_profile",
        "create_playlist", "rest_song",
    }  # fmt: skip
    assert all(tool.description for tool in tools)


def test_used_tools_are_logged(client, caplog):
    caplog.set_level("INFO")
    client.call("now_playing")
    assert "Tool used: now_playing" in caplog.text


def test_empty_library_asks_for_a_scan(client):
    assert "scan_library" in client.call("search_songs", query="x")


def test_scan(client):
    client.add_song("שיר", "אמן")
    (client.music / "bad.mp3").write_bytes(b"not music")
    result = client.call("scan_library")
    assert (result["added"], result["songs_in_library"]) == (1, 1)
    assert result["failed"] == ["main/bad.mp3"]
    assert "timed_out" not in result


def test_scan_that_timed_out_is_explained(client, monkeypatch):
    real_scan = library_tools.scan
    monkeypatch.setattr(library_tools, "scan", lambda *args: real_scan(*args[:4], timeout=0))
    assert "again" in client.call("scan_library")["timed_out"]
    assert "raise scan_timeout_seconds" in client.call("scan_library", full=True)["timed_out"]


@pytest.mark.parametrize(
    "query, titles",
    [
        ("אבי", ["אשריך", "ארץ ישראל", 'הקב"ה איתי']),
        ("ישראל אבי", ["ארץ ישראל"]),
        ("הקב״ה", ['הקב"ה איתי']),
        ("SONG artist", ["Song"]),
        ("אין כזה", []),
    ],
)
def test_search(library, query, titles):
    result = library.call("search_songs", query=query)
    assert sorted(song["title"] for song in result["songs"]) == sorted(titles)
    assert result["total"] == len(titles)


def test_search_limit_reports_the_total(library):
    result = library.call("search_songs", query="אבי", limit=2)
    assert (len(result["songs"]), result["total"]) == (2, 3)


@pytest.mark.parametrize("query", ["", " - "])
def test_search_without_words_gives_nothing_to_play(library, query):
    result = library.call("search_songs", query=query)
    assert result["total"] == 4
    assert "songs" not in result and "create_playlist" in result["note"]


def test_play_in_the_requested_order(library):
    first, second, *_ = library.ids()
    result = library.call("play_songs", song_ids=[second, first])
    assert result["state"] == "playing"
    assert result["song"]["id"] == second
    assert [song["id"] for song in result["upcoming"]] == [first]


def test_unknown_and_missing_songs_are_explained(library):
    assert "999" in library.call("play_songs", song_ids=[999])
    (song_id,) = library.ids("Song")
    (library.music / "Song.mp3").unlink()
    assert "scan_library" in library.call("play_songs", song_ids=[song_id])
    assert library.call("now_playing")["state"] == "stopped"


def test_queue_and_controls(library):
    a, b, c, d = library.ids()
    library.call("play_songs", song_ids=[a, b])
    library.call("add_to_queue", song_ids=[c])
    result = library.call("add_to_queue", song_ids=[d], play_next=True)
    assert [song["id"] for song in result["upcoming"]] == [d, b, c]

    result = library.call("edit_queue", action="remove", song_ids=[b])
    assert [song["id"] for song in result["upcoming"]] == [d, c]
    assert library.call("edit_queue", action="shuffle")["upcoming_total"] == 2
    library.call("edit_queue", action="clear")
    library.call("add_to_queue", song_ids=[d])
    assert library.call("player_control", action="repeat_queue")["repeat"] == "queue"
    assert "repeat" not in library.call("player_control", action="repeat_off")

    assert library.call("player_control", action="pause")["state"] == "paused"
    assert library.call("player_control", action="resume")["state"] == "playing"
    assert library.call("player_control", action="next")["song"]["id"] == d
    assert library.call("player_control", action="previous")["song"]["id"] == a
    assert library.call("player_control", action="volume", volume=40)["volume"] == 40
    assert library.call("player_control", action="stop")["state"] == "stopped"


@pytest.mark.parametrize(
    "arguments, position",
    [
        ({"action": "forward"}, "1:30"),
        ({"action": "forward", "seconds": 60}, "2:00"),
        ({"action": "back", "seconds": 10}, "0:50"),
        ({"action": "to", "seconds": 120}, "2:00"),
        ({"action": "near_end"}, "3:05"),
    ],
)
def test_seek(library, arguments, position):
    with library.db.transaction() as conn:
        conn.execute("UPDATE songs SET duration = 200")
    library.call("play_songs", song_ids=library.ids()[:1])
    library.backend.seconds = 60
    assert library.call("seek", **arguments)["position"] == f"{position} / 3:20"


def test_quieter_and_louder_use_the_real_volume(library):
    assert "Play a song" in library.call("player_control", action="quieter")
    library.call("play_songs", song_ids=library.ids()[:1])
    library.backend.sound_open = True
    assert library.call("now_playing")["volume"] == 40
    assert library.call("player_control", action="quieter")["volume"] == 25
    assert library.call("player_control", action="louder", amount=5)["volume"] == 30
    assert library.call("player_control", action="quieter", amount=22)["volume"] == 8
    assert library.backend.real_volume == 8


def test_wrong_control_requests_are_explained(library):
    assert "Nothing is playing" in library.call("player_control", action="pause")
    assert "Nothing is playing" in library.call("seek", action="forward")
    assert "seconds" in library.call("seek", action="to")
    assert "song_ids" in library.call("edit_queue", action="remove")
    assert "volume" in library.call("player_control", action="volume")
    assert "100" in library.call("player_control", action="volume", volume=500)


def test_rate_song(library):
    def ratings():
        rows = library.db.query("SELECT song_id, value FROM feedback ORDER BY rowid")
        return dict(tuple(row) for row in rows)

    assert "no current song" in library.call("rate_song", rating="like")
    assert "999" in library.call("rate_song", rating="like", song_id=999)
    a, b, *_ = library.ids()
    library.call("play_songs", song_ids=[a])
    result = library.call("rate_song", rating="like")  # the current song
    assert (result["song"]["id"], result["rating"]) == (a, "like")
    library.call("rate_song", rating="like", song_id=b)
    assert ratings() == {a: 1, b: 1}
    library.call("rate_song", rating="dislike", song_id=b)
    library.call("rate_song", rating="clear", song_id=a)
    assert ratings() == {b: -1}
    assert library.call("now_playing")["state"] == "playing"


def test_taste_profile(library):
    assert "Nothing is known" in library.call("get_taste_profile")
    a, b, c, d = library.ids()  # d is by another artist
    library.call("play_songs", song_ids=[d, a, b])
    library.backend.seconds = 1  # the whole song
    library.call("player_control", action="next")
    library.call("player_control", action="next")
    library.call("rate_song", rating="like", song_id=c)
    result = library.call("get_taste_profile")
    assert result["songs_known"] == 3
    title = {row["id"]: row["title"] for row in library.db.query("SELECT * FROM songs")}
    favorites = [(song["title"], song.get("rating")) for song in result["favorite_songs"]]
    assert favorites == [(title[c], "like"), (title[d], None)]
    assert [song["title"] for song in result["least_liked_songs"]] == [title[a]]
    assert "id" not in result["favorite_songs"][0]  # the list is not for playing
    assert len(result["favorite_artists"]) == 1
    assert len(library.call("get_taste_profile", limit=1)["favorite_songs"]) == 1


def test_create_playlist(library):
    a, b, c, d = library.ids()  # d is by another artist
    assert "No songs fit" in library.call("create_playlist", liked_only=True)
    library.call("rate_song", rating="dislike", song_id=a)
    library.call("rate_song", rating="like", song_id=d)

    def queued(result):
        return [song["id"] for song in [result["song"], *result["upcoming"]]]

    result = library.call("create_playlist", count=4)
    assert (result["chosen"], sorted(queued(result))) == (3, [b, c, d])
    assert queued(library.call("create_playlist", liked_only=True)) == [d]
    result = library.call("create_playlist", count=1, query="אבי", add_to_queue=True)
    first, second = queued(result)
    assert first == d and second in (b, c)
    result = library.call("create_playlist", count=1, query="אבי", add_to_queue=True)
    assert sorted(queued(result)) == [b, c, d]  # not the song that already waits
    assert library.db.query("SELECT DISTINCT source FROM play_events")[0][0] == "playlist"


def test_rested_song_is_not_chosen(library):
    (song_id,) = library.ids("Song")
    library.call("play_songs", song_ids=[song_id])
    result = library.call("rest_song")  # the current song
    assert (result["song"]["id"], result["rests_for_days"]) == (song_id, 30)
    assert "rest_song" in library.call("create_playlist", query="Song")
    assert library.call("play_songs", song_ids=[song_id])["state"] == "playing"

    library.call("rest_song", song_id=song_id, days=0)
    assert library.call("create_playlist", query="Song")["chosen"] == 1
    library.call("rest_song", song_id=song_id, days=5)
    with library.db.transaction() as conn:
        conn.execute("UPDATE song_rests SET until = until - 6 * 86400")
    assert library.call("create_playlist", query="Song")["chosen"] == 1


def test_recent_plays_lengthen_the_rest(library, monkeypatch):
    a, b, *_ = library.ids()
    now = time.time()
    with library.db.transaction() as conn:
        for song_id, days in [(a, 8), (b, 8), (b, 9), (b, 40)]:
            conn.execute(
                "INSERT INTO play_events (song_id, started_at, listened, duration, outcome, source)"
                " VALUES (?, ?, 1, 1, 'stopped', 'user')",
                (song_id, now - days * 86400),
            )
    seen = {}
    monkeypatch.setattr(
        generator, "choose", lambda songs, *_: seen.update({c.song_id: c.chance for c in songs})
    )
    generator.choose_songs(library.db, Settings(), 1)
    assert seen[a] == 1
    assert seen[b] == pytest.approx(7 / 13, abs=0.01)  # two plays: the play 40 days ago is old


def test_listens_are_saved_for_learning(library):
    a, b, *_ = library.ids()
    library.call("play_songs", song_ids=[a, b])
    library.call("player_control", action="next")
    rows = library.db.query("SELECT song_id, outcome, source FROM play_events")
    assert [tuple(row) for row in rows] == [(a, "skipped", "user")]

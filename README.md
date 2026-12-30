# music-mcp

A local [MCP](https://modelcontextprotocol.io) server that lets an AI assistant play the songs on your computer. It plays them through VLC, remembers what you listened to, and uses that to choose songs you are likely to enjoy. Hebrew song names are supported.

## Installation

You need Windows, 64-bit [Python](https://www.python.org/downloads/) 3.11 or newer, 64-bit [VLC](https://www.videolan.org/vlc/), and an MCP client such as Claude Code.

1. In the project folder, run:

   ```powershell
   powershell -ExecutionPolicy Bypass -File .\setup.ps1
   ```

2. Set your music folder in [config.toml](config.toml), inside single quotes:

   ```toml
   [libraries]
   main = '%USERPROFILE%\Music'
   ```

3. Connect your client:
   - **Claude Code:** change the name after `--user` in [.mcp.json](.mcp.json) to your own, then open the project folder and approve the `music` server.
   - **Other clients:** add this to the MCP settings, with the full path to the project:

   ```json
   {
     "mcpServers": {
       "music": {
         "command": "C:\\path\\to\\music-mcp\\.venv\\Scripts\\python.exe",
         "args": ["-m", "music_mcp.server", "--user", "<name>"]
       }
     }
   }
   ```

4. Ask the assistant to "scan my music".

## Usage

Ask in your own words: "Make a playlist of 15 songs I like", "A little quieter", "I'm tired of this song", "תנגן לי שיר".

| Tools | What they do |
| --- | --- |
| `scan_library`, `search_songs` | Update the song library and find songs in it |
| `play_songs`, `add_to_queue`, `edit_queue` | Play songs you named and manage the queue |
| `player_control`, `seek`, `now_playing` | Pause, skip, volume, repeat, jump inside a song, see what is playing |
| `create_playlist` | Choose songs by your taste and play them |
| `rate_song`, `rest_song`, `get_taste_profile` | Like or dislike a song, give it a rest, see your taste |

## How songs are chosen

Every song has a score from 0 to 100, based on what you finished, skipped and rated. Playlists are drawn by a lottery in which higher scores have a better chance, and songs that played lately rest for a while. Songs you disliked are never chosen, but you can still play them by name.

## Settings and data

- `config.toml` holds the settings of this computer, explained inside the file. Restart the server after a change.
- `data/users/<name>/` holds each user's history (`music.db`) and preferences (`settings.toml`). To move to another computer, close the server, copy this folder and keep the same library names.
- If `backup_dir` is set, the history is backed up daily.
- Your song files are never changed.

## How it is built

The server is written in Python with FastMCP, and uses VLC for sound, mutagen for reading song details and SQLite for storage. Each request reaches `server.py` and goes to a thin layer of tools, which pass it to the part that does the work. When a song ends, the player reports it to `learning`, which saves the listen. Scores are computed from these listens each time and never stored.

```text
MCP client -> server.py -> tools/
                             +-- library/    finds songs and reads their details
                             +-- playback/   queue, controls and VLC
                             +-- learning/   taste scores and choosing songs
                             +-- storage/    SQLite database and backups
```

## Development

The code is in [src/music_mcp/](src/music_mcp/). Run the tests, which never play sound, with:

```powershell
.\.venv\Scripts\python.exe -m pytest
```

See [CLAUDE.md](CLAUDE.md) for the rules between the layers.

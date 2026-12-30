# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What this is
`music-mcp`: a local MCP server (Python 3.11+, FastMCP) that plays songs from the user's music folders through VLC, records every listen, and will learn the listener's taste and build playlists. Song names are often Hebrew. Windows only in practice. Not a git repository yet.

## Commands
All commands use the project's own virtual environment.
- Install / reinstall (creates `.venv`, installs `-e .[dev]`, checks VLC loads): `powershell -ExecutionPolicy Bypass -File .\setup.ps1`
- All tests: `.\.venv\Scripts\python.exe -m pytest`
- One file / one test: `.\.venv\Scripts\python.exe -m pytest tests/test_player.py::test_name` (or `-k <words>`)
- Run the server: `.\.venv\Scripts\python.exe -m music_mcp.server --user <name>` (`--config <path>` for another `config.toml`). `.mcp.json` already runs it for user `תמר`.

## Configuration and data
- `config.toml` (per computer): `data_dir`, `backup_dir` (optional; a daily copy of each user's `music.db`, last 7 kept, made at server start), `ignore_names` (download-site names dropped from tags; a full scan is needed after editing), and `[libraries]` name = folder. Library names must stay the same on every computer.
- `data/users/<user>/settings.toml` (per user, created with defaults by `config.py`) and `data/users/<user>/music.db` (SQLite). `data/` holds real listening history: never edit it (denied in `.claude/settings.json`).
- Songs are identified by library name + relative POSIX path, never an absolute path, so history moves between computers. A re-scan keeps a song's id.

## Architecture
`src/music_mcp/`:
- `server.py` – `create_server()` registers the tools and `main()` starts and closes everything. stdout carries the MCP protocol: never print; errors go to stderr or `ToolError`.
- `config.py` – loads and validates `config.toml` and `settings.toml`.
- `tools/` – the MCP tools (`scan_library`, `search_songs` in `library.py`; `play_songs`, `add_to_queue`, `edit_queue`, `player_control`, `seek`, `now_playing` in `playback.py`; `rate_song`, `rest_song`, `get_taste_profile` in `taste.py`; `create_playlist` in `playlists.py`) and the wording of answers (`describe.py`). No logic.
- `library/` – the songs: scanning (`names.py` text only, `tags.py` reads files, `scanner.py`) and `tracks.py` (song ids → playable `Track`s).
- `playback/` – `Player` (queue, commands, thread-safe with an RLock) over a `Backend` protocol; `vlc_backend.py` is the real one; `volume.py` keeps the real volume.
- `learning/` – `tracker.py` classifies a finished `Listen` (completed / partial / skipped / stopped) and saves it; passed to `Player` as `on_finished`. `taste.py` computes the 0-100 score of every song (formula at its top). `generator.py` chooses songs by a lottery (score × rest since last played, longer after more recent plays).
- `storage/` – `db.py` (shared connection, schema, transactions), `songs.py`, `listens.py`, `feedback.py` and `rests.py` (SQL per table), `backup.py` (daily copies).

Layer rules: `server` → `tools` → `library`, `playback`, `learning`, `storage` (search, ratings); `learning` and `library` → `storage`, `playback.models`; `learning` also → `library.names`. `storage` and `playback` use no other layer. SQL only in `storage/`, `vlc` only in `vlc_backend.py`, `mutagen` only in `tags.py`.

Key behaviours that span files:
- VLC calls its event callbacks on its own thread, where calling VLC again can deadlock: callbacks only enqueue `(kind, token)`; a worker thread in `Player` handles them. Each song gets a new token so late events of an old song are ignored.
- The volume is never assumed: it is read from VLC (Windows remembers it between runs), and a requested volume is re-sent until VLC confirms it.
- Only raw listen facts are stored (`play_events`); scores are computed from them and never stored.
- Unnamed requests ("play me a song") must go through `create_playlist`. On purpose, `search_songs` without words and `get_taste_profile` return no song ids, so the model cannot pick songs itself.
- Tests never play sound: `tests/helpers.py` has `FakeBackend` (mimics VLC ignoring volume until sound opens) and `make_mp3` (silent MP3 with ID3 tags).

## Current work
Done: the refactor into topic folders, seeking, daily backups, ratings, queue editing and repeat, taste scoring, choosing songs by taste. Next: saving playlists by name, then radio, then calm/upbeat mood detection, each with the user's approval. A backup of the pre-refactor code is in `..\mcp_backup`.

## Project rules
- `.claude/rules/update-claude-md.md`: update this file only for project-level facts (structure, commands, conventions, tools).
- `.claude/settings.json` denies git write commands and edits to `data/` and `~/Music`; `pip install` and `Remove-Item` ask first.

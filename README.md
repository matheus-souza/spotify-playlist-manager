<div align="center">

# 🎧 Spotify Playlist Manager

**Turn a CSV of songs, albums, and artists into a Spotify playlist, and pick up where you left off.**

[![CI](https://github.com/matheus-souza/spotify-playlist-manager/actions/workflows/ci.yml/badge.svg)](https://github.com/matheus-souza/spotify-playlist-manager/actions/workflows/ci.yml)
[![Python 3.12+](https://img.shields.io/badge/python-3.12%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![Playwright](https://img.shields.io/badge/browser-Playwright-2EAD33)](https://playwright.dev/python/)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)

[Quick start](#-quick-start) ·
[CSV format](#-csv-format) ·
[Configuration](#%EF%B8%8F-configuration) ·
[How it works](#-how-it-works) ·
[Troubleshooting](#-troubleshooting)

</div>

---

## ✨ Features

- 📄 **CSV import**: list tracks, whole albums, or artists.
- 🔎 **Automatic lookup**: finds the Spotify URI when a row does not have one.
- 💿 **Album expansion**: queues every album track in disc and track order.
- ⏯️ **Resumable**: keeps progress in SQLite, separately for each playlist.
- 👯 **Duplicate control**: dismisses Spotify's duplicate prompts, except for songs you listed both individually and through an album.
- 🌎 **English and Portuguese**: works with the Spotify web player in either language.

## 🚀 Quick start

You need Python 3.12+, Google Chrome or Chromium, a Spotify account, and an app from the
[Spotify Developer Dashboard](https://developer.spotify.com/dashboard).
No redirect URI is used. Check Spotify's current
[access requirements](https://developer.spotify.com/documentation/web-api) for developer apps.

**1. Install**

```sh
git clone https://github.com/matheus-souza/spotify-playlist-manager.git
cd spotify-playlist-manager
python3 -m venv .venv
source .venv/bin/activate
pip install -e .
```

**2. Configure**

```sh
cp .env.example .env
```

Set `SPOTIFY_CLIENT_ID`, `SPOTIFY_CLIENT_SECRET`, and `SPOTIFY_PLAYLIST_URL` in `.env`.

**3. Start Chrome** with a dedicated profile, then sign in to Spotify in that window:

```sh
google-chrome --remote-debugging-port=9222 --user-data-dir="$HOME/.spotify-playlist-manager-profile"
```

> [!WARNING]
> Anyone who can reach the debugging port can control this browser session.
> Keep it on your own machine and use this profile only for Spotify.
> Chrome 136 and later [require a non-default profile](https://developer.chrome.com/blog/remote-debugging-port).

**4. Import**

```sh
# Resolve the songs first, without changing the playlist
playlist-manager import --csv examples/tracks.csv --resolve-only

# Add the first 10 queued tracks
playlist-manager import --csv examples/tracks.csv --limit 10

# Add everything that is left
playlist-manager import --csv examples/tracks.csv
```

## 📄 CSV format

```csv
title,artist,uri,type
Song title,Artist name,spotify:track:TRACK_ID,track
Album title,Artist name,,album
Any label,Artist name,,artist
```

| Column | Required | Description |
| --- | :---: | --- |
| `title` | ✅ | Song or album title. For `artist` rows, any label. |
| `artist` | ✅ | Artist name. |
| `uri` | | Spotify URI for a `track` or `album` row. Skips the search. |
| `type` | | `track` (default), `album`, or `artist`. |

- `track` adds one song, `album` adds every track on the album, and `artist` adds the first track found when searching for that artist.
- Rows without a title or an artist are skipped.
- The Portuguese headers `obra`, `interprete`, and `tipo` also work.

> [!TIP]
> Search uses the first Spotify result. Provide a `uri` when you need an exact version.

## 🧰 Command options

| Option | Description |
| --- | --- |
| `--csv PATH` | Input CSV file. Required. |
| `--playlist-url URL` | Target playlist URL or ID. Overrides `.env`. |
| `--playlist-name NAME` | Exact playlist name in the Spotify menu. Read from the playlist page when omitted. |
| `--limit N` | Process at most `N` queued tracks. May stop partway through an album. |
| `--resolve-only` | Resolve and queue tracks without opening the browser. |
| `--database-path PATH` | Use another SQLite database. |

## ⚙️ Configuration

The CLI reads these variables from `.env`:

| Variable | Default | Description |
| --- | --- | --- |
| `SPOTIFY_CLIENT_ID` | *required* | Spotify app client ID. |
| `SPOTIFY_CLIENT_SECRET` | *required* | Spotify app client secret. |
| `SPOTIFY_PLAYLIST_URL` | | Target playlist. Required unless you pass `--playlist-url`. |
| `SPOTIFY_PLAYLIST_NAME` | | Exact playlist name in the Spotify menu. |
| `CHROME_DEBUGGING_PORT` | `9222` | Chrome remote debugging port. |
| `PLAYLIST_DATABASE_PATH` | `state/playlist_manager.sqlite3` | Progress database. |
| `DELAY_BETWEEN_TRACKS` | `3` | Seconds between tracks of the same album. |
| `PAUSE_EVERY_TRACKS` | `20` | Take a longer pause after this many items. Albums are not interrupted. `0` disables it. |
| `PAUSE_DURATION_SECONDS` | `10` | Length of that longer pause, in seconds. |

## 🧠 How it works

```mermaid
flowchart LR
    CSV[CSV file] --> CLI[CLI]
    CLI --> APP[Application service]
    APP <--> DB[(SQLite queue)]
    APP -->|search catalog| API[Spotify Web API]
    APP -->|add tracks| CHROME[Chrome via Playwright]
    CHROME --> PLAYLIST[Your playlist]
```

The Web API is used only to look up public catalog data, through the
[client credentials flow](https://developer.spotify.com/documentation/web-api/tutorials/client-credentials-flow).
Your signed-in Chrome session makes the playlist changes.

### Resuming and failures

| Situation | What happens |
| --- | --- |
| The run stops or reaches `--limit` | Remaining tracks stay queued. Run the command again to continue. |
| An album track fails | The run stops and reports the disc, track, Spotify ID, and cause. That track and the rest stay queued. |
| A standalone track fails | It is marked as failed and the run continues. Later runs do not retry it. |
| No Spotify match is found | The row is marked as unresolved. |

Keep `state/` between runs, because it holds your progress.
If you used the older scripts, read the [data migration guide](docs/data-migration.md).

### Project layout

```text
src/spotify_playlist_manager/
├── domain/           Core data types
├── application/      Import workflow and ports
├── infrastructure/   SQLite, Spotify API, and Playwright adapters
└── interfaces/       Command line
```

## 🐳 Docker

The Compose setup uses host networking to reach Chrome on `127.0.0.1`, so it is intended for Linux.
Start Chrome as shown above, put your file at `data/tracks.csv`, and run:

```sh
docker compose run --rm app import --csv /data/tracks.csv
```

Progress is stored in `./state` on the host.

## 🩺 Troubleshooting

| Problem | Try this |
| --- | --- |
| Cannot connect to Chrome | Start Chrome with the command above and check that the ports match. |
| `Sign in to Spotify in the Chrome session first.` | Sign in using the dedicated Chrome window. |
| `Playlist '...' was not found in the picker.` | Set `--playlist-name` to the exact name, and check that the account can edit the playlist. |
| `Could not open the track options menu.` | Check that the page loads in English or Portuguese. Spotify may also have changed its interface. |

## 🧪 Development

```sh
pip install -e ".[dev]"
ruff check .
pytest
```

Tests run offline and need neither Spotify credentials nor a browser.

## 🗺️ Roadmap

- [ ] Web API that calls the same application service
- [ ] Background jobs and progress endpoints
- [ ] Web interface

## 🔒 Privacy

`.env`, `state/`, databases, and CSV files outside `examples/` are ignored by Git.
Credentials are sent only to Spotify, and progress stays on your machine.

## 📜 License and disclaimer

Released under the [MIT License](LICENSE).

This is an independent project, not affiliated with or endorsed by Spotify.
It automates the Spotify web player, so interface changes can break it.
Review [Spotify's terms](https://www.spotify.com/legal/end-user-agreement/) and use it at your own risk.

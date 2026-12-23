import argparse
import asyncio
import sys
from dataclasses import replace
from pathlib import Path

from spotify_playlist_manager.application.import_playlist import (
    ImportPlaylist,
    playlist_id_from_url,
)
from spotify_playlist_manager.config import Settings
from spotify_playlist_manager.domain.models import ProcessingPolicy
from spotify_playlist_manager.infrastructure.playwright_adapter import SpotifyWebPlayer
from spotify_playlist_manager.infrastructure.spotify_client import SpotifyClient
from spotify_playlist_manager.infrastructure.sqlite_repository import SQLiteTrackRepository


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="playlist-manager")
    commands = parser.add_subparsers(dest="command", required=True)
    importer = commands.add_parser("import", help="Import tracks into a Spotify playlist")
    importer.add_argument("--csv", required=True, type=Path, help="Input CSV file")
    importer.add_argument("--playlist-url", help="Spotify playlist URL or ID")
    importer.add_argument("--playlist-name", help="Playlist name in the Spotify menu")
    importer.add_argument("--limit", type=int, help="Maximum queued tracks to process")
    importer.add_argument(
        "--resolve-only",
        action="store_true",
        help="Resolve track URIs without opening the browser",
    )
    importer.add_argument("--database-path", type=Path, help="SQLite database path")
    return parser


def main() -> None:
    parser = build_parser()
    args = parser.parse_args()
    settings = Settings.from_environment()
    playlist_url = args.playlist_url or settings.playlist_url
    if not playlist_url:
        parser.error("Set --playlist-url or SPOTIFY_PLAYLIST_URL.")
    if not settings.spotify_client_id or not settings.spotify_client_secret:
        parser.error("Set SPOTIFY_CLIENT_ID and SPOTIFY_CLIENT_SECRET in .env.")
    if args.database_path:
        settings = replace(settings, database_path=args.database_path)

    try:
        playlist_id = playlist_id_from_url(playlist_url)
        resolver = SpotifyClient(settings.spotify_client_id, settings.spotify_client_secret)
        repository = SQLiteTrackRepository(settings.database_path, playlist_id)
        browser = SpotifyWebPlayer(settings.chrome_debugging_port)
        service = ImportPlaylist(
            repository,
            resolver,
            browser,
            ProcessingPolicy(
                settings.track_delay_seconds,
                settings.pause_every_tracks,
                settings.pause_seconds,
            ),
        )
        summary = asyncio.run(
            service.execute(
                args.csv,
                playlist_url,
                playlist_name=args.playlist_name or settings.playlist_name,
                limit=args.limit,
                resolve_only=args.resolve_only,
            )
        )
    except Exception as error:
        print(f"Error: {error}", file=sys.stderr)
        raise SystemExit(1) from error

    print("\nImport summary")
    print(f"New source rows: {summary.imported}")
    print(f"Tracks added to queue: {summary.queued}")
    print(f"Queue items processed: {summary.processed}")
    print(f"Tracks added to playlist: {summary.added}")
    print(f"Failed: {summary.failed}")
    print(f"Unresolved: {summary.unresolved}")

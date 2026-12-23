import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parents[2]
load_dotenv(PROJECT_ROOT / ".env")


@dataclass(frozen=True, slots=True)
class Settings:
    spotify_client_id: str | None
    spotify_client_secret: str | None
    playlist_url: str | None
    playlist_name: str | None
    chrome_debugging_port: int
    database_path: Path
    track_delay_seconds: float
    pause_every_tracks: int
    pause_seconds: float

    @classmethod
    def from_environment(cls) -> "Settings":
        database_path = Path(
            os.getenv("PLAYLIST_DATABASE_PATH", "state/playlist_manager.sqlite3")
        )
        if not database_path.is_absolute():
            database_path = PROJECT_ROOT / database_path

        return cls(
            spotify_client_id=os.getenv("SPOTIFY_CLIENT_ID"),
            spotify_client_secret=os.getenv("SPOTIFY_CLIENT_SECRET"),
            playlist_url=os.getenv("SPOTIFY_PLAYLIST_URL"),
            playlist_name=os.getenv("SPOTIFY_PLAYLIST_NAME"),
            chrome_debugging_port=int(os.getenv("CHROME_DEBUGGING_PORT", "9222")),
            database_path=database_path,
            track_delay_seconds=float(os.getenv("DELAY_BETWEEN_TRACKS", "3")),
            pause_every_tracks=int(os.getenv("PAUSE_EVERY_TRACKS", "20")),
            pause_seconds=float(os.getenv("PAUSE_DURATION_SECONDS", "10")),
        )

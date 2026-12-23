from pathlib import Path
from typing import Protocol

from spotify_playlist_manager.domain.models import (
    QueueTrack,
    ResolvedTrack,
    Track,
    TrackStatus,
)


class TrackRepository(Protocol):
    def import_csv(self, csv_path: Path) -> int: ...

    def pending_sources(self) -> list[Track]: ...

    def status_counts(self) -> dict[str, int]: ...

    def albums_without_queue(self) -> list[Track]: ...

    def requeue_source(self, source_item_id: int) -> None: ...

    def enqueue_resolved(self, source: Track, resolved_tracks: list[ResolvedTrack]) -> int: ...

    def pending_queue(self, limit: int | None = None) -> list[QueueTrack]: ...

    def explicit_track_uris(self) -> set[str]: ...

    def album_track_uris(self) -> set[str]: ...

    def update_source(
        self, source_item_id: int, status: TrackStatus, error: str | None = None
    ) -> None: ...

    def update_queue_item(
        self, queue_item_id: int, status: TrackStatus, error: str | None = None
    ) -> None: ...

    def refresh_source_status(self, source_item_id: int) -> None: ...

    def close(self) -> None: ...


class TrackResolver(Protocol):
    def resolve(self, track: Track) -> list[ResolvedTrack]: ...

    def close(self) -> None: ...


class PlaylistWriter(Protocol):
    connected: bool

    async def connect(self) -> None: ...

    async def playlist_name(self, playlist_url: str) -> str | None: ...

    async def add_track(
        self,
        track_id: str,
        uri: str,
        playlist_name: str,
        *,
        allow_duplicate: bool = False,
    ) -> bool: ...

    async def close(self) -> None: ...

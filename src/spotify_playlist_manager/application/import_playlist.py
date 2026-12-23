import asyncio
import re
from dataclasses import dataclass
from pathlib import Path

from spotify_playlist_manager.application.ports import (
    PlaylistWriter,
    TrackRepository,
    TrackResolver,
)
from spotify_playlist_manager.domain.models import (
    ProcessingPolicy,
    QueueTrack,
    TrackStatus,
    TrackType,
)


@dataclass(frozen=True, slots=True)
class ImportSummary:
    imported: int
    queued: int
    processed: int
    added: int
    failed: int
    unresolved: int


class AlbumTrackAdditionError(RuntimeError):
    """Raised after an album track fails so the queue can be resumed safely."""


def playlist_id_from_url(value: str) -> str:
    match = re.search(r"/playlist/([A-Za-z0-9]{22})(?:[/?]|$)", value)
    if match:
        return match.group(1)
    if re.fullmatch(r"[A-Za-z0-9]{22}", value):
        return value
    raise ValueError("Provide a Spotify playlist URL or 22-character playlist ID.")


class ImportPlaylist:
    def __init__(
        self,
        repository: TrackRepository,
        resolver: TrackResolver,
        playlist_writer: PlaylistWriter,
        policy: ProcessingPolicy,
    ):
        self.repository = repository
        self.resolver = resolver
        self.playlist_writer = playlist_writer
        self.policy = policy

    async def execute(
        self,
        csv_path: Path,
        playlist_url: str,
        *,
        playlist_name: str | None = None,
        limit: int | None = None,
        resolve_only: bool = False,
    ) -> ImportSummary:
        if not csv_path.is_file():
            raise FileNotFoundError(f"CSV file not found: {csv_path}")

        imported = queued = processed = added = failed = unresolved = 0
        try:
            imported = self.repository.import_csv(csv_path)
            for album in self.repository.albums_without_queue():
                self.repository.requeue_source(album.id)

            sources = self.repository.pending_sources()
            for index, source in enumerate(sources, start=1):
                try:
                    resolved_tracks = self.resolver.resolve(source)
                except Exception as error:
                    self.repository.update_source(source.id, TrackStatus.FAILED, str(error))
                    failed += 1
                    continue

                if not resolved_tracks:
                    self.repository.update_source(
                        source.id,
                        TrackStatus.UNRESOLVED,
                        "No matching Spotify item was found.",
                    )
                    unresolved += 1
                    continue

                queued += self.repository.enqueue_resolved(source, resolved_tracks)
                self.repository.refresh_source_status(source.id)

                pause_every = self.policy.pause_every_tracks
                if pause_every > 0 and index % pause_every == 0:
                    await asyncio.sleep(self.policy.pause_seconds)

            if resolve_only:
                return ImportSummary(imported, queued, 0, 0, failed, unresolved)

            queue = self.repository.pending_queue(limit + 1 if limit is not None else None)
            if not queue:
                return ImportSummary(imported, queued, 0, 0, failed, unresolved)
            process_queue = queue[:limit] if limit is not None else queue
            if not process_queue:
                return ImportSummary(imported, queued, 0, 0, failed, unresolved)

            resolved_name = playlist_name
            if not resolved_name:
                await self.playlist_writer.connect()
                resolved_name = await self.playlist_writer.playlist_name(playlist_url)
            if not resolved_name:
                raise RuntimeError("Set --playlist-name or SPOTIFY_PLAYLIST_NAME.")
            if not self.playlist_writer.connected:
                await self.playlist_writer.connect()

            album_uris = self.repository.album_track_uris()
            explicit_track_uris = self.repository.explicit_track_uris()
            pause_every = self.policy.pause_every_tracks
            next_pause_at = pause_every if pause_every > 0 else None
            for index, item in enumerate(process_queue):
                processed += 1
                allow_duplicate = item.uri in album_uris and item.uri in explicit_track_uris
                addition_error = None
                try:
                    success = await self.playlist_writer.add_track(
                        item.spotify_track_id,
                        item.uri,
                        resolved_name,
                        allow_duplicate=allow_duplicate,
                    )
                except Exception as cause:
                    addition_error = f"{type(cause).__name__}: {cause}"
                    if item.source_type == TrackType.ALBUM:
                        self._leave_album_track_pending(
                            item.id, item.source_item_id, addition_error
                        )
                        failed += 1
                        raise self._album_addition_error(item, addition_error) from cause
                    success = False

                status = TrackStatus.ADDED if success else TrackStatus.FAILED
                error = None if success else (
                    addition_error
                    or getattr(self.playlist_writer, "last_error", None)
                    or "The Spotify web player did not confirm the addition."
                )
                if not success and item.source_type == TrackType.ALBUM:
                    self._leave_album_track_pending(item.id, item.source_item_id, error)
                    failed += 1
                    raise self._album_addition_error(item, error)

                self.repository.update_queue_item(item.id, status, error)
                self.repository.refresh_source_status(item.source_item_id)
                if success:
                    added += 1
                else:
                    failed += 1

                next_item = queue[index + 1] if index + 1 < len(queue) else None
                continues_album = (
                    next_item is not None
                    and next_item.source_item_id == item.source_item_id
                    and item.source_type == TrackType.ALBUM
                )
                if continues_album and self.policy.track_delay_seconds > 0:
                    await asyncio.sleep(self.policy.track_delay_seconds)
                album_boundary = (
                    item.source_type != TrackType.ALBUM
                    or next_item is None
                    or next_item.source_item_id != item.source_item_id
                )
                if next_pause_at is not None and processed >= next_pause_at and album_boundary:
                    await asyncio.sleep(self.policy.pause_seconds)
                    next_pause_at = processed + pause_every

            return ImportSummary(imported, queued, processed, added, failed, unresolved)
        finally:
            try:
                await self.playlist_writer.close()
            finally:
                try:
                    self.resolver.close()
                finally:
                    self.repository.close()

    def _leave_album_track_pending(
        self, queue_item_id: int, source_item_id: int, error: str
    ) -> None:
        self.repository.update_queue_item(queue_item_id, TrackStatus.PENDING, error)
        self.repository.refresh_source_status(source_item_id)

    @staticmethod
    def _album_addition_error(item: QueueTrack, cause: str) -> AlbumTrackAdditionError:
        return AlbumTrackAdditionError(
            "Album insertion stopped at "
            f"disc {item.disc_number}, track {item.track_number} "
            f"(Spotify track ID {item.spotify_track_id}). Cause: {cause}. "
            "The failed track and the rest of this album remain queued; fix the issue "
            "and rerun this import to resume."
        )

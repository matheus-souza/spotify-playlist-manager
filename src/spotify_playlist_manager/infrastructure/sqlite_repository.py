import csv
import sqlite3
from datetime import datetime
from pathlib import Path

from spotify_playlist_manager.domain.models import (
    QueueTrack,
    ResolvedTrack,
    Track,
    TrackStatus,
    TrackType,
)


class SQLiteTrackRepository:
    def __init__(self, database_path: Path, playlist_id: str):
        self.database_path = database_path
        self.playlist_id = playlist_id
        self.database_path.parent.mkdir(parents=True, exist_ok=True)
        self.connection = sqlite3.connect(self.database_path)
        self.connection.row_factory = sqlite3.Row
        self._create_schema()

    def _create_schema(self) -> None:
        self.connection.executescript(
            """
            CREATE TABLE IF NOT EXISTS playlist_tracks (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                playlist_id TEXT NOT NULL,
                title TEXT NOT NULL,
                artist TEXT NOT NULL,
                type TEXT NOT NULL DEFAULT 'track',
                uri TEXT,
                spotify_track_id TEXT,
                status TEXT NOT NULL DEFAULT 'pending',
                added_at TEXT,
                error TEXT,
                attempts INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                UNIQUE (playlist_id, title, artist, type)
            );
            CREATE INDEX IF NOT EXISTS idx_playlist_tracks_status
                ON playlist_tracks (playlist_id, status, id);
            CREATE TABLE IF NOT EXISTS playlist_queue (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                playlist_id TEXT NOT NULL,
                source_item_id INTEGER NOT NULL,
                source_type TEXT NOT NULL,
                title TEXT NOT NULL,
                artist TEXT NOT NULL,
                spotify_track_id TEXT NOT NULL,
                uri TEXT NOT NULL,
                disc_number INTEGER NOT NULL DEFAULT 1,
                track_number INTEGER NOT NULL DEFAULT 1,
                status TEXT NOT NULL DEFAULT 'pending',
                added_at TEXT,
                error TEXT,
                attempts INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                UNIQUE (playlist_id, source_item_id, disc_number, track_number),
                FOREIGN KEY (source_item_id) REFERENCES playlist_tracks (id)
            );
            CREATE INDEX IF NOT EXISTS idx_playlist_queue_order
                ON playlist_queue (playlist_id, status, source_item_id, disc_number, track_number);
            """
        )
        self.connection.commit()

    def import_csv(self, csv_path: Path) -> int:
        inserted = 0
        with csv_path.open(newline="", encoding="utf-8-sig") as source:
            reader = csv.DictReader(source)
            fieldnames = set(reader.fieldnames or [])
            if not ({"title", "artist"} <= fieldnames or {"obra", "interprete"} <= fieldnames):
                raise ValueError(
                    "CSV must contain title and artist columns, or legacy obra and interprete columns."
                )
            for row in reader:
                title = self._value(row, "title", "obra")
                artist = self._value(row, "artist", "interprete")
                if not title or not artist:
                    continue

                track_type = self._value(row, "type", "tipo").lower() or "track"
                if track_type == "faixa":
                    track_type = TrackType.TRACK.value
                elif track_type == "artista":
                    track_type = TrackType.ARTIST.value
                if track_type not in {item.value for item in TrackType}:
                    track_type = TrackType.TRACK.value
                if self._value(row, "e_album").upper() == "SIM":
                    track_type = TrackType.ALBUM.value

                cursor = self.connection.execute(
                    """
                    INSERT OR IGNORE INTO playlist_tracks
                        (playlist_id, title, artist, type, uri)
                    VALUES (?, ?, ?, ?, ?)
                    """,
                    (
                        self.playlist_id,
                        title,
                        artist,
                        track_type,
                        self._value(row, "uri") or None,
                    ),
                )
                inserted += cursor.rowcount

        self.connection.commit()
        return inserted

    @staticmethod
    def _value(row: dict[str, str | None], *keys: str) -> str:
        for key in keys:
            value = (row.get(key) or "").strip()
            if value:
                return value
        return ""

    def pending_sources(self) -> list[Track]:
        rows = self.connection.execute(
            """
            SELECT id, playlist_id, title, artist, type, uri, spotify_track_id
            FROM playlist_tracks
            WHERE playlist_id = ? AND status = ?
            ORDER BY id
            """,
            (self.playlist_id, TrackStatus.PENDING.value),
        ).fetchall()
        return [self._track_from_row(row) for row in rows]

    def albums_without_queue(self) -> list[Track]:
        rows = self.connection.execute(
            """
            SELECT source.id, source.playlist_id, source.title, source.artist,
                   source.type, source.uri, source.spotify_track_id
            FROM playlist_tracks AS source
            WHERE source.playlist_id = ?
              AND source.type = ?
              AND NOT EXISTS (
                  SELECT 1 FROM playlist_queue AS queued
                  WHERE queued.playlist_id = source.playlist_id
                    AND queued.source_item_id = source.id
              )
            ORDER BY source.id
            """,
            (self.playlist_id, TrackType.ALBUM.value),
        ).fetchall()
        return [self._track_from_row(row) for row in rows]

    def requeue_source(self, source_item_id: int) -> None:
        self.connection.execute(
            """
            UPDATE playlist_tracks
            SET status = ?, error = NULL
            WHERE id = ? AND playlist_id = ?
            """,
            (TrackStatus.PENDING.value, source_item_id, self.playlist_id),
        )
        self.connection.commit()

    def enqueue_resolved(
        self, source: Track, resolved_tracks: list[ResolvedTrack]
    ) -> int:
        ordered_tracks = sorted(
            enumerate(resolved_tracks),
            key=lambda item: (
                item[1].disc_number,
                item[1].track_number,
                item[0],
            ),
        )
        inserted = 0
        with self.connection:
            for _, item in ordered_tracks:
                cursor = self.connection.execute(
                    """
                    INSERT OR IGNORE INTO playlist_queue (
                        playlist_id, source_item_id, source_type, title, artist,
                        spotify_track_id, uri, disc_number, track_number
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        self.playlist_id,
                        source.id,
                        source.type.value,
                        item.title or source.title,
                        item.artist or source.artist,
                        item.spotify_track_id,
                        item.uri,
                        item.disc_number,
                        item.track_number,
                    ),
                )
                inserted += cursor.rowcount
            self.connection.execute(
                """
                UPDATE playlist_tracks
                SET status = ?, error = NULL
                WHERE id = ? AND playlist_id = ?
                """,
                (TrackStatus.QUEUED.value, source.id, self.playlist_id),
            )
        return inserted

    def pending_queue(self, limit: int | None = None) -> list[QueueTrack]:
        sql = """
            SELECT id, playlist_id, source_item_id, source_type, title, artist,
                   spotify_track_id, uri, disc_number, track_number
            FROM playlist_queue
            WHERE playlist_id = ? AND status = ?
            ORDER BY source_item_id, disc_number, track_number, id
        """
        params: tuple[object, ...] = (self.playlist_id, TrackStatus.PENDING.value)
        if limit is not None:
            sql += " LIMIT ?"
            params += (limit,)
        rows = self.connection.execute(sql, params).fetchall()
        return [
            QueueTrack(
                id=row["id"],
                playlist_id=row["playlist_id"],
                source_item_id=row["source_item_id"],
                source_type=TrackType(row["source_type"]),
                title=row["title"],
                artist=row["artist"],
                spotify_track_id=row["spotify_track_id"],
                uri=row["uri"],
                disc_number=row["disc_number"],
                track_number=row["track_number"],
            )
            for row in rows
        ]

    def album_track_uris(self) -> set[str]:
        rows = self.connection.execute(
            """
            SELECT DISTINCT uri FROM playlist_queue
            WHERE playlist_id = ? AND source_type = ?
            """,
            (self.playlist_id, TrackType.ALBUM.value),
        ).fetchall()
        return {row["uri"] for row in rows}

    def explicit_track_uris(self) -> set[str]:
        rows = self.connection.execute(
            """
            SELECT uri FROM playlist_queue
            WHERE playlist_id = ? AND source_type = ?
            UNION
            SELECT uri FROM playlist_tracks
            WHERE playlist_id = ? AND type = ? AND uri IS NOT NULL
            """,
            (
                self.playlist_id,
                TrackType.TRACK.value,
                self.playlist_id,
                TrackType.TRACK.value,
            ),
        ).fetchall()
        return {row["uri"] for row in rows}

    def update_source(self, source_item_id: int, status: TrackStatus, error: str | None = None) -> None:
        completed_at = datetime.now().astimezone().isoformat(timespec="seconds")
        self.connection.execute(
            """
            UPDATE playlist_tracks
            SET status = ?, error = ?, attempts = attempts + ?,
                added_at = CASE WHEN ? = 'added' THEN ? ELSE added_at END
            WHERE id = ? AND playlist_id = ?
            """,
            (
                status.value,
                error,
                int(status in {TrackStatus.FAILED, TrackStatus.UNRESOLVED}),
                status.value,
                completed_at,
                source_item_id,
                self.playlist_id,
            ),
        )
        self.connection.commit()

    def update_queue_item(self, queue_item_id: int, status: TrackStatus, error: str | None = None) -> None:
        added_at = datetime.now().astimezone().isoformat(timespec="seconds")
        self.connection.execute(
            """
            UPDATE playlist_queue
            SET status = ?, error = ?,
                added_at = CASE WHEN ? = 'added' THEN ? ELSE added_at END,
                attempts = attempts + ?
            WHERE id = ? AND playlist_id = ?
            """,
            (
                status.value,
                error,
                status.value,
                added_at,
                int(status in {TrackStatus.ADDED, TrackStatus.FAILED} or error is not None),
                queue_item_id,
                self.playlist_id,
            ),
        )
        self.connection.commit()

    def refresh_source_status(self, source_item_id: int) -> None:
        row = self.connection.execute(
            """
            SELECT COUNT(*) AS total,
                   SUM(status = 'added') AS added,
                   SUM(status = 'failed') AS failed
            FROM playlist_queue
            WHERE playlist_id = ? AND source_item_id = ?
            """,
            (self.playlist_id, source_item_id),
        ).fetchone()
        total = row["total"]
        if not total:
            return
        added = row["added"] or 0
        failed = row["failed"] or 0
        if added + failed == total:
            status = TrackStatus.FAILED if failed else TrackStatus.ADDED
        else:
            status = TrackStatus.QUEUED
        self.update_source(source_item_id, status)

    def status_counts(self) -> dict[str, int]:
        rows = self.connection.execute(
            """
            SELECT status, COUNT(*) AS total
            FROM playlist_tracks
            WHERE playlist_id = ?
            GROUP BY status
            """,
            (self.playlist_id,),
        ).fetchall()
        return {row["status"]: row["total"] for row in rows}

    @staticmethod
    def _track_from_row(row: sqlite3.Row) -> Track:
        return Track(
            id=row["id"],
            playlist_id=row["playlist_id"],
            title=row["title"],
            artist=row["artist"],
            type=TrackType(row["type"]),
            uri=row["uri"],
            spotify_track_id=row["spotify_track_id"],
        )

    def close(self) -> None:
        self.connection.close()

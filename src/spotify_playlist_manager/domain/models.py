from dataclasses import dataclass
from enum import StrEnum


class TrackType(StrEnum):
    TRACK = "track"
    ALBUM = "album"
    ARTIST = "artist"


class TrackStatus(StrEnum):
    PENDING = "pending"
    QUEUED = "queued"
    ADDED = "added"
    FAILED = "failed"
    UNRESOLVED = "unresolved"


@dataclass(frozen=True, slots=True)
class Track:
    id: int
    playlist_id: str
    title: str
    artist: str
    type: TrackType
    uri: str | None = None
    spotify_track_id: str | None = None


@dataclass(frozen=True, slots=True)
class ResolvedTrack:
    spotify_track_id: str
    uri: str
    source: str
    title: str = ""
    artist: str = ""
    disc_number: int = 1
    track_number: int = 1


@dataclass(frozen=True, slots=True)
class QueueTrack:
    id: int
    playlist_id: str
    source_item_id: int
    source_type: TrackType
    title: str
    artist: str
    spotify_track_id: str
    uri: str
    disc_number: int
    track_number: int


@dataclass(frozen=True, slots=True)
class ProcessingPolicy:
    track_delay_seconds: float = 3
    pause_every_tracks: int = 20
    pause_seconds: float = 10

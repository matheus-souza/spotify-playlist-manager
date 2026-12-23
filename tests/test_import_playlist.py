import asyncio

import pytest

from spotify_playlist_manager.application.import_playlist import (
    AlbumTrackAdditionError,
    ImportPlaylist,
    playlist_id_from_url,
)
from spotify_playlist_manager.domain.models import ProcessingPolicy, ResolvedTrack, TrackType
from spotify_playlist_manager.infrastructure.sqlite_repository import SQLiteTrackRepository

PLAYLIST_ID = "A" * 22
ALBUM_AND_TRACK = "title,artist,uri,type\nAlbum,Band,,album\nSong,Band,spotify:track:t2,track\n"


class FakeResolver:
    """Resolve albums to three tracks, deliberately out of order."""

    def resolve(self, track):
        if track.type == TrackType.ALBUM:
            positions = [("t3", 2, 1), ("t1", 1, 1), ("t2", 1, 2)]
            return [
                ResolvedTrack(i, f"spotify:track:{i}", "album", i, "Band", disc, number)
                for i, disc, number in positions
            ]
        if not track.uri:
            return []
        return [ResolvedTrack(track.uri.split(":")[-1], track.uri, "provided")]

    def close(self):
        pass


class FakeWriter:
    def __init__(self, failing=()):
        self.connected = False
        self.last_error = None
        self.failing = failing
        self.calls = []

    async def connect(self):
        self.connected = True

    async def playlist_name(self, playlist_url):
        return "My playlist"

    async def add_track(self, track_id, uri, playlist_name, *, allow_duplicate=False):
        self.calls.append((track_id, allow_duplicate))
        self.last_error = "picker closed" if track_id in self.failing else None
        return track_id not in self.failing

    async def close(self):
        self.connected = False


@pytest.fixture
def run(tmp_path):
    def _run(content, writer, *, policy=ProcessingPolicy(0, 0, 0), **options):
        csv_path = tmp_path / "tracks.csv"
        csv_path.write_text(content, encoding="utf-8")
        repository = SQLiteTrackRepository(tmp_path / "state.sqlite3", PLAYLIST_ID)
        service = ImportPlaylist(repository, FakeResolver(), writer, policy)
        return asyncio.run(service.execute(csv_path, PLAYLIST_ID, **options))

    return _run


@pytest.mark.parametrize(
    "value",
    [
        PLAYLIST_ID,
        f"https://open.spotify.com/playlist/{PLAYLIST_ID}",
        f"https://open.spotify.com/playlist/{PLAYLIST_ID}?si=abc",
    ],
)
def test_playlist_id_is_extracted(value):
    assert playlist_id_from_url(value) == PLAYLIST_ID


def test_invalid_playlist_url_is_rejected():
    with pytest.raises(ValueError):
        playlist_id_from_url("https://open.spotify.com/album/123")


def test_album_is_expanded_in_order_and_only_overlaps_allow_duplicates(run):
    writer = FakeWriter()
    summary = run(ALBUM_AND_TRACK, writer)
    assert writer.calls == [("t1", False), ("t2", True), ("t3", False), ("t2", True)]
    assert (summary.imported, summary.queued, summary.added) == (2, 4, 4)


def test_limit_stops_mid_album_and_next_run_resumes(run):
    run(ALBUM_AND_TRACK, FakeWriter(), limit=2)
    writer = FakeWriter()
    summary = run(ALBUM_AND_TRACK, writer)
    assert [track_id for track_id, _ in writer.calls] == ["t3", "t2"]
    assert (summary.imported, summary.queued) == (0, 0)


def test_album_failure_stops_and_remains_resumable(run):
    with pytest.raises(AlbumTrackAdditionError, match="disc 1, track 2 .*t2.*picker closed"):
        run(ALBUM_AND_TRACK, FakeWriter(failing={"t2"}))
    writer = FakeWriter()
    run(ALBUM_AND_TRACK, writer)
    assert [track_id for track_id, _ in writer.calls] == ["t2", "t3", "t2"]


def test_standalone_failure_continues_and_is_not_retried(run):
    content = "title,artist,uri\nOne,Band,spotify:track:s1\nTwo,Band,spotify:track:s2\n"
    summary = run(content, FakeWriter(failing={"s1"}))
    assert (summary.added, summary.failed) == (1, 1)
    writer = FakeWriter()
    run(content, writer)
    assert writer.calls == []


def test_resolve_only_does_not_touch_the_browser(run):
    writer = FakeWriter()
    summary = run(ALBUM_AND_TRACK, writer, resolve_only=True)
    assert writer.calls == []
    assert (summary.queued, summary.processed) == (4, 0)


def test_unmatched_row_is_unresolved(run):
    assert run("title,artist\nUnknown,Nobody\n", FakeWriter()).unresolved == 1


def test_track_delay_applies_only_within_an_album(run, monkeypatch):
    delays = []

    async def fake_sleep(seconds):
        delays.append(seconds)

    monkeypatch.setattr(asyncio, "sleep", fake_sleep)
    run(ALBUM_AND_TRACK, FakeWriter(), policy=ProcessingPolicy(3, 0, 0))
    assert delays == [3, 3]

import pytest

from spotify_playlist_manager.infrastructure.sqlite_repository import SQLiteTrackRepository


def write_csv(tmp_path, content):
    path = tmp_path / "tracks.csv"
    path.write_text(content, encoding="utf-8")
    return path


def test_progress_is_scoped_by_playlist(tmp_path):
    path = write_csv(tmp_path, "title,artist\nSong,Band\n")
    first = SQLiteTrackRepository(tmp_path / "state.sqlite3", "first")
    second = SQLiteTrackRepository(tmp_path / "state.sqlite3", "second")
    assert first.import_csv(path) == 1
    assert first.import_csv(path) == 0
    assert second.pending_sources() == []
    assert second.import_csv(path) == 1
    first.close()
    second.close()


def test_legacy_headers_and_types_are_accepted(tmp_path):
    path = write_csv(
        tmp_path, "obra,interprete,tipo\nA,Band,faixa\nB,Band,artista\nC,Band,album\n"
    )
    repository = SQLiteTrackRepository(tmp_path / "state.sqlite3", "playlist")
    repository.import_csv(path)
    assert [item.type.value for item in repository.pending_sources()] == [
        "track",
        "artist",
        "album",
    ]
    repository.close()


def test_missing_columns_are_rejected(tmp_path):
    repository = SQLiteTrackRepository(tmp_path / "state.sqlite3", "playlist")
    with pytest.raises(ValueError, match="title and artist"):
        repository.import_csv(write_csv(tmp_path, "name\nSong\n"))
    repository.close()

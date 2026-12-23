import requests

from spotify_playlist_manager.domain.models import ResolvedTrack, Track, TrackType


class SpotifyClient:
    API_BASE = "https://api.spotify.com/v1"
    TOKEN_URL = "https://accounts.spotify.com/api/token"

    def __init__(self, client_id: str, client_secret: str):
        self.client_id = client_id
        self.client_secret = client_secret
        self.session = requests.Session()
        self.access_token = self._request_access_token()
        self.session.headers.update({"Authorization": f"Bearer {self.access_token}"})

    def resolve(self, track: Track) -> list[ResolvedTrack]:
        if track.uri:
            if track.type == TrackType.ALBUM:
                album_id = track.uri.removeprefix("spotify:album:")
                return self._album_tracks_by_id(album_id)
            track_id = track.uri.removeprefix("spotify:track:")
            return [
                ResolvedTrack(
                    track_id,
                    track.uri,
                    "provided",
                    title=track.title,
                    artist=track.artist,
                )
            ]
        if track.type == TrackType.ARTIST:
            return self._search_artist_track(track.artist)
        if track.type == TrackType.ALBUM:
            return self._album_tracks(track.title, track.artist)
        return self._search_track(track.title, track.artist)

    def _get(self, path: str, **params):
        response = self.session.get(
            f"{self.API_BASE}{path}", params=params or None, timeout=30
        )
        if response.status_code == 401:
            self.access_token = self._request_access_token()
            self.session.headers.update({"Authorization": f"Bearer {self.access_token}"})
            response = self.session.get(
                f"{self.API_BASE}{path}", params=params or None, timeout=30
            )
        response.raise_for_status()
        return response.json()

    def _request_access_token(self) -> str:
        response = requests.post(
            self.TOKEN_URL,
            auth=(self.client_id, self.client_secret),
            data={"grant_type": "client_credentials"},
            timeout=30,
        )
        response.raise_for_status()
        return response.json()["access_token"]

    def _search_track(self, title: str, artist: str) -> list[ResolvedTrack]:
        data = self._get("/search", q=f"{title} {artist}", type="track", limit=5)
        items = data.get("tracks", {}).get("items", [])
        if not items:
            return []
        track = items[0]
        return [self._to_resolved_track(track, "search")]

    def _search_artist_track(self, artist: str) -> list[ResolvedTrack]:
        # The artist top-tracks endpoint was removed in February 2026.
        # https://developer.spotify.com/documentation/web-api/references/changes/february-2026
        data = self._get("/search", q=artist, type="track", limit=1)
        tracks = data.get("tracks", {}).get("items", [])
        return [self._to_resolved_track(tracks[0], "artist")] if tracks else []

    def _album_tracks(self, title: str, artist: str) -> list[ResolvedTrack]:
        data = self._get("/search", q=f"{title} {artist}", type="album", limit=1)
        albums = data.get("albums", {}).get("items", [])
        if not albums:
            return []
        return self._album_tracks_by_id(albums[0]["id"])

    def _album_tracks_by_id(self, album_id: str) -> list[ResolvedTrack]:
        url = f"{self.API_BASE}/albums/{album_id}/tracks"
        items = []
        while url:
            data = self._get_absolute(url, limit=50)
            items.extend(data.get("items", []))
            url = data.get("next")
        items.sort(key=lambda item: (item.get("disc_number", 1), item.get("track_number", 1)))
        return [self._to_resolved_track(item, "album") for item in items]

    @staticmethod
    def _to_resolved_track(item: dict, source: str) -> ResolvedTrack:
        artist_names = [artist["name"] for artist in item.get("artists", [])]
        return ResolvedTrack(
            spotify_track_id=item["id"],
            uri=item["uri"],
            source=source,
            title=item.get("name", ""),
            artist=", ".join(artist_names),
            disc_number=item.get("disc_number", 1),
            track_number=item.get("track_number", 1),
        )

    def _get_absolute(self, url: str, **params):
        response = self.session.get(url, params=params or None, timeout=30)
        if response.status_code == 401:
            self.access_token = self._request_access_token()
            self.session.headers.update({"Authorization": f"Bearer {self.access_token}"})
            response = self.session.get(url, params=params or None, timeout=30)
        response.raise_for_status()
        return response.json()

    def close(self) -> None:
        self.session.close()

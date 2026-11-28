from __future__ import annotations

from dataclasses import dataclass
import json
from typing import Any
from urllib.parse import urlencode

try:
    import httpx
except ImportError:
    httpx = None

import asyncio
import urllib.request
import urllib.error


@dataclass
class Track:
    title: str
    artist: str
    album: str | None = None
    cover_art: str | None = None
    recording_mbid: str | None = None
    recording_msid: str | None = None
    release_mbid: str | None = None

    def __eq__(self, other: Any) -> bool:
        if not isinstance(other, Track):
            return False
        return (self.title, self.artist, self.album, self.cover_art) == (
            other.title,
            other.artist,
            other.album,
            other.cover_art,
        )


class ListenBrainzClient:
    def __init__(
        self,
        username: str,
        auth_token: str | None = None,
        api_url: str = "https://api.listenbrainz.org/1",
        timeout: float = 10.0,
        user_agent: str = "telegram-bio/1.0",
    ):
        self.username = username
        self.auth_token = auth_token
        self.api_url = api_url.rstrip("/")
        self.timeout = timeout
        self.user_agent = user_agent
        self._async_client = None

    def _get_headers(self) -> dict[str, str]:
        headers = {
            "User-Agent": self.user_agent,
            "Accept": "application/json",
        }
        if self.auth_token:
            headers["Authorization"] = f"Token {self.auth_token}"
        return headers

    async def _request_json(self, url: str, params: dict[str, str] | None = None) -> dict[str, Any] | None:
        """Execute GET request returning JSON or None on 404."""
        if params:
            url = f"{url}?{urlencode(params)}"

        if httpx is not None:
            if self._async_client is None or self._async_client.is_closed:
                self._async_client = httpx.AsyncClient(timeout=self.timeout)
            resp = await self._async_client.get(url, headers=self._get_headers())
            if resp.status_code == 404:
                return None
            resp.raise_for_status()
            return resp.json()
        else:
            # Fallback to urllib in a thread
            def _fetch():
                req = urllib.request.Request(url, headers=self._get_headers())
                try:
                    with urllib.request.urlopen(req, timeout=self.timeout) as response:
                        return json.loads(response.read().decode("utf-8"))
                except urllib.error.HTTPError as e:
                    if e.code == 404:
                        return None
                    raise

            return await asyncio.to_thread(_fetch)

    async def close(self):
        if self._async_client is not None and not self._async_client.is_closed:
            await self._async_client.aclose()

    @staticmethod
    def extract_cover_art(track_metadata: dict[str, Any]) -> str | None:
        mbid_mapping = track_metadata.get("mbid_mapping") or {}
        additional_info = track_metadata.get("additional_info") or {}

        caa_id = mbid_mapping.get("caa_id")
        caa_release_mbid = mbid_mapping.get("caa_release_mbid")
        if caa_id and caa_release_mbid:
            return f"https://coverartarchive.org/release/{caa_release_mbid}/{caa_id}-500.jpg"

        release_mbid = (
            caa_release_mbid
            or mbid_mapping.get("release_mbid")
            or additional_info.get("release_mbid")
        )
        if release_mbid:
            return f"https://coverartarchive.org/release/{release_mbid}/front-500.jpg"

        return None

    async def fetch_fallback_cover_art(self, artist: str, title: str, album: str | None = None) -> str | None:
        """Fetch album cover art from external free APIs (Deezer, iTunes) when Cover Art Archive has none."""
        clean_artist = artist.replace('"', "")
        clean_title = title.replace('"', "")

        # 1. Deezer API (free, no auth required)
        try:
            q = f'artist:"{clean_artist}" track:"{clean_title}"'
            data = await self._request_json("https://api.deezer.com/search", params={"q": q, "limit": "1"})
            items = data.get("data", []) if data else []
            if not items:
                # Fallback to general query
                data = await self._request_json(
                    "https://api.deezer.com/search",
                    params={"q": f"{clean_artist} {clean_title}", "limit": "1"},
                )
                items = data.get("data", []) if data else []

            if items:
                album_info = items[0].get("album") or {}
                cover = (
                    album_info.get("cover_big")
                    or album_info.get("cover_xl")
                    or album_info.get("cover_medium")
                    or album_info.get("cover")
                )
                if cover:
                    return cover
        except Exception:
            pass

        # 2. iTunes Search API (free fallback, no auth required)
        try:
            term = f"{clean_artist} {clean_title}"
            data = await self._request_json(
                "https://itunes.apple.com/search",
                params={"term": term, "media": "music", "entity": "song", "limit": "1"},
            )
            results = data.get("results", []) if data else []
            if results:
                artwork = results[0].get("artworkUrl100")
                if artwork:
                    return artwork.replace("100x100bb.jpg", "600x600bb.jpg")
        except Exception:
            pass

        return None

    async def _parse_track_metadata(self, track_metadata: dict[str, Any]) -> Track | None:
        title = track_metadata.get("track_name")
        artist = track_metadata.get("artist_name")
        if not title or not artist:
            return None

        album = track_metadata.get("release_name")
        mbid_mapping = track_metadata.get("mbid_mapping") or {}
        additional_info = track_metadata.get("additional_info") or {}

        # 1. Try Cover Art Archive
        cover_art = self.extract_cover_art(track_metadata)

        # 2. If no cover from CAA, try free fallback APIs (Deezer, iTunes)
        if not cover_art:
            cover_art = await self.fetch_fallback_cover_art(
                artist=str(artist),
                title=str(title),
                album=str(album) if album else None,
            )

        recording_mbid = mbid_mapping.get("recording_mbid") or additional_info.get("recording_mbid")
        recording_msid = additional_info.get("recording_msid")
        release_mbid = (
            mbid_mapping.get("release_mbid")
            or mbid_mapping.get("caa_release_mbid")
            or additional_info.get("release_mbid")
        )

        return Track(
            title=str(title),
            artist=str(artist),
            album=str(album) if album else None,
            cover_art=cover_art,
            recording_mbid=str(recording_mbid) if recording_mbid else None,
            recording_msid=str(recording_msid) if recording_msid else None,
            release_mbid=str(release_mbid) if release_mbid else None,
        )

    async def get_now_playing(self) -> Track | None:
        if not self.username:
            return None

        url = f"{self.api_url}/user/{self.username}/playing-now"
        data = await self._request_json(url)
        if not data:
            return None

        payload = data.get("payload", {})
        listens = payload.get("listens") or data.get("listens") or []
        is_playing = payload.get("playing_now")
        if is_playing is None:
            is_playing = data.get("playing_now")

        # If playing_now is explicitly False or there are no listens
        if is_playing is False or not listens:
            return None

        return await self._parse_track_metadata(listens[0].get("track_metadata", {}))

    async def get_last_listen(self) -> Track | None:
        """Fetch the most recently played track from user's history."""
        if not self.username:
            return None

        url = f"{self.api_url}/user/{self.username}/listens"
        data = await self._request_json(url, params={"count": "1"})
        if not data:
            return None

        payload = data.get("payload", {})
        listens = payload.get("listens") or data.get("listens") or []
        if not listens:
            return None

        return await self._parse_track_metadata(listens[0].get("track_metadata", {}))

    async def get_user_loved(self, track: Track) -> bool:
        if not self.username:
            return False

        if not track.recording_mbid and not track.recording_msid:
            return False

        params: dict[str, str] = {}
        if track.recording_mbid:
            params["recording_mbids"] = track.recording_mbid
        if track.recording_msid:
            params["recording_msids"] = track.recording_msid

        url = f"{self.api_url}/feedback/user/{self.username}/get-feedback-for-recordings"
        try:
            data = await self._request_json(url, params=params)
        except Exception:
            return False

        if not data:
            return False

        feedbacks = data.get("feedback", [])
        for fb in feedbacks:
            if fb.get("score") == 1:
                return True

        return False

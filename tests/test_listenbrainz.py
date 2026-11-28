from __future__ import annotations

import sys
import unittest
from unittest.mock import AsyncMock, MagicMock, patch

# Provide mock modules if third-party packages are not installed on the host
for _mod in ["telegram", "telegram.ext", "telegram.constants", "telegram.error", "jsonpickle"]:
    if _mod not in sys.modules:
        try:
            __import__(_mod)
        except ImportError:
            sys.modules[_mod] = MagicMock()

from utils.listenbrainz import ListenBrainzClient, Track


class TestListenBrainz(unittest.IsolatedAsyncioTestCase):
    def test_track_equality(self):
        t1 = Track(title="Song", artist="Artist", album="Album", cover_art="http://cover.jpg")
        t2 = Track(title="Song", artist="Artist", album="Album", cover_art="http://cover.jpg")
        t3 = Track(title="Song 2", artist="Artist", album="Album", cover_art="http://cover.jpg")
        t4 = Track(title="Song", artist="Artist 2", album="Album", cover_art="http://cover.jpg")
        t5 = Track(title="Song", artist="Artist", album="Different Album", cover_art="http://cover.jpg")
        t6 = Track(title="Song", artist="Artist", album="Album", cover_art="http://different.jpg")

        self.assertEqual(t1, t2)
        self.assertNotEqual(t1, t3)
        self.assertNotEqual(t1, t4)
        self.assertNotEqual(t1, t5)
        self.assertNotEqual(t1, t6)
        self.assertNotEqual(t1, "not a track")

    def test_extract_cover_art_caa(self):
        metadata = {
            "mbid_mapping": {
                "caa_id": 123456789,
                "caa_release_mbid": "ea640f54-a168-414e-8875-7bfcbf2518cb",
            }
        }
        url = ListenBrainzClient.extract_cover_art(metadata)
        self.assertEqual(
            url,
            "https://coverartarchive.org/release/ea640f54-a168-414e-8875-7bfcbf2518cb/123456789-500.jpg",
        )

    def test_extract_cover_art_release_mbid_fallback(self):
        metadata = {
            "mbid_mapping": {
                "release_mbid": "ea640f54-a168-414e-8875-7bfcbf2518cb",
            }
        }
        url = ListenBrainzClient.extract_cover_art(metadata)
        self.assertEqual(
            url,
            "https://coverartarchive.org/release/ea640f54-a168-414e-8875-7bfcbf2518cb/front-500.jpg",
        )

    def test_extract_cover_art_none(self):
        metadata = {
            "track_name": "Test",
            "artist_name": "Artist",
        }
        url = ListenBrainzClient.extract_cover_art(metadata)
        self.assertIsNone(url)

    async def test_fetch_fallback_cover_art_deezer(self):
        client = ListenBrainzClient(username="testuser")
        deezer_response = {
            "data": [
                {
                    "album": {
                        "cover_big": "https://cdn.deezer.com/cover/500x500.jpg",
                        "cover_medium": "https://cdn.deezer.com/cover/250x250.jpg",
                    }
                }
            ]
        }
        with patch.object(client, "_request_json", new=AsyncMock(return_value=deezer_response)):
            cover = await client.fetch_fallback_cover_art("Daft Punk", "Get Lucky")
            self.assertEqual(cover, "https://cdn.deezer.com/cover/500x500.jpg")

    async def test_fetch_fallback_cover_art_itunes(self):
        client = ListenBrainzClient(username="testuser")
        # Deezer returns nothing, iTunes returns artwork
        async def mock_request(url, params=None):
            if "deezer" in url:
                return {"data": []}
            if "itunes" in url:
                return {"results": [{"artworkUrl100": "https://is1-ssl.mzstatic.com/image/thumb/100x100bb.jpg"}]}
            return None

        with patch.object(client, "_request_json", new=AsyncMock(side_effect=mock_request)):
            cover = await client.fetch_fallback_cover_art("Daft Punk", "Get Lucky")
            self.assertEqual(cover, "https://is1-ssl.mzstatic.com/image/thumb/600x600bb.jpg")

    async def test_fetch_fallback_cover_art_none(self):
        client = ListenBrainzClient(username="testuser")
        with patch.object(client, "_request_json", new=AsyncMock(return_value=None)):
            cover = await client.fetch_fallback_cover_art("Unknown", "Unknown")
            self.assertIsNone(cover)

    async def test_get_now_playing_with_fallback_cover(self):
        client = ListenBrainzClient(username="testuser")
        lb_response = {
            "payload": {
                "count": 1,
                "playing_now": True,
                "listens": [
                    {
                        "track_metadata": {
                            "track_name": "Random Indie Song",
                            "artist_name": "Indie Band",
                        }
                    }
                ],
            }
        }
        with patch.object(client, "_request_json", new=AsyncMock(return_value=lb_response)):
            with patch.object(client, "fetch_fallback_cover_art", new=AsyncMock(return_value="https://cdn.deezer.com/cover/indie.jpg")):
                track = await client.get_now_playing()
                self.assertIsNotNone(track)
                self.assertEqual(track.title, "Random Indie Song")
                self.assertEqual(track.artist, "Indie Band")
                self.assertEqual(track.cover_art, "https://cdn.deezer.com/cover/indie.jpg")

    async def test_get_now_playing_active(self):
        client = ListenBrainzClient(username="testuser")
        mock_response = {
            "payload": {
                "count": 1,
                "playing_now": True,
                "listens": [
                    {
                        "track_metadata": {
                            "track_name": "Midnight City",
                            "artist_name": "M83",
                            "release_name": "Hurry Up, We're Dreaming",
                            "mbid_mapping": {
                                "recording_mbid": "rec-123",
                                "release_mbid": "rel-456",
                                "caa_id": 99999,
                                "caa_release_mbid": "rel-456",
                            },
                            "additional_info": {
                                "recording_msid": "msid-789",
                            },
                        }
                    }
                ],
            }
        }

        with patch.object(client, "_request_json", new=AsyncMock(return_value=mock_response)):
            track = await client.get_now_playing()
            self.assertIsNotNone(track)
            self.assertEqual(track.title, "Midnight City")
            self.assertEqual(track.artist, "M83")
            self.assertEqual(track.album, "Hurry Up, We're Dreaming")
            self.assertEqual(track.cover_art, "https://coverartarchive.org/release/rel-456/99999-500.jpg")
            self.assertEqual(track.recording_mbid, "rec-123")
            self.assertEqual(track.recording_msid, "msid-789")
            self.assertEqual(track.release_mbid, "rel-456")

    async def test_get_now_playing_inactive(self):
        client = ListenBrainzClient(username="testuser")
        mock_response = {
            "payload": {
                "count": 0,
                "playing_now": False,
                "listens": [],
            }
        }

        with patch.object(client, "_request_json", new=AsyncMock(return_value=mock_response)):
            track = await client.get_now_playing()
            self.assertIsNone(track)

    async def test_get_now_playing_empty(self):
        client = ListenBrainzClient(username="testuser")
        with patch.object(client, "_request_json", new=AsyncMock(return_value=None)):
            track = await client.get_now_playing()
            self.assertIsNone(track)

    async def test_get_last_listen(self):
        client = ListenBrainzClient(username="testuser")
        mock_response = {
            "payload": {
                "count": 500,
                "listens": [
                    {
                        "track_metadata": {
                            "track_name": "Get Lucky",
                            "artist_name": "Daft Punk",
                            "release_name": "Random Access Memories",
                        }
                    }
                ],
            }
        }
        with patch.object(client, "_request_json", new=AsyncMock(return_value=mock_response)):
            track = await client.get_last_listen()
            self.assertIsNotNone(track)
            self.assertEqual(track.title, "Get Lucky")
            self.assertEqual(track.artist, "Daft Punk")
            self.assertEqual(track.album, "Random Access Memories")

    async def test_get_user_loved_true(self):
        client = ListenBrainzClient(username="testuser")
        track = Track(title="Song", artist="Artist", recording_mbid="mbid-1")
        mock_response = {
            "feedback": [
                {"recording_mbid": "mbid-1", "score": 1}
            ]
        }
        with patch.object(client, "_request_json", new=AsyncMock(return_value=mock_response)):
            is_loved = await client.get_user_loved(track)
            self.assertTrue(is_loved)

    async def test_get_user_loved_false(self):
        client = ListenBrainzClient(username="testuser")
        track = Track(title="Song", artist="Artist", recording_mbid="mbid-1")
        mock_response = {
            "feedback": [
                {"recording_mbid": "mbid-1", "score": 0}
            ]
        }
        with patch.object(client, "_request_json", new=AsyncMock(return_value=mock_response)):
            is_loved = await client.get_user_loved(track)
            self.assertFalse(is_loved)

    async def test_get_user_loved_no_ids(self):
        client = ListenBrainzClient(username="testuser")
        track = Track(title="Song", artist="Artist")
        is_loved = await client.get_user_loved(track)
        self.assertFalse(is_loved)

    def test_message_template_formatting(self):
        from bot import MESSAGE_TEMPLATE, MUSIC_LINKS_PREMIUM
        from urllib.parse import quote_plus
        import html

        title = "Rock & Roll <Live>"
        artist = "AC/DC"
        album = "Back in Black"
        cover_url = "https://coverartarchive.org/release/123/456-500.jpg"
        query = quote_plus(f"{title} {artist}")

        display_data = {
            "status_header": "<b>Now playing:</b>",
            "track_icon": "❤️",
            "titolo": html.escape(title),
            "artista": html.escape(artist),
            "album_cover_tag": f'<a href="{html.escape(cover_url)}">\u200B</a>\n',
            "album_line": f'\n💿 {html.escape(album)}',
            "times": "(x5)",
            "links": MUSIC_LINKS_PREMIUM.format(
                spoti_link=f"https://open.spotify.com/search/{query}",
                ytmusic_link=f"https://music.youtube.com/search?q={query}",
                deezer_link=f"https://www.deezer.com/search/{query}",
                soundcloud_link=f"https://soundcloud.com/search?q={query}",
            ),
        }
        formatted = MESSAGE_TEMPLATE.format(**display_data)
        self.assertIn("<b>Now playing:</b>", formatted)
        self.assertIn("Rock &amp; Roll &lt;Live&gt;", formatted)
        self.assertIn("https://coverartarchive.org/release/123/456-500.jpg", formatted)
        self.assertIn("💿 Back in Black", formatted)
        self.assertIn("(x5)", formatted)
        self.assertIn("❤️", formatted)


if __name__ == "__main__":
    unittest.main()

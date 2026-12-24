#!/usr/bin/env python3
"""Offline tests, no live Spotify account, real tokens or network required."""
import io
from contextlib import nullcontext
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import urllib.error
import spotify_api as s

TRACK={"id":"abc123","uri":"spotify:track:abc123","name":"Example title","duration_ms":180000,"artists":[{"name":"Example artist"}],
       "album":{"images":[{"url":"https://i.scdn.co/image/big","width":640},{"url":"https://i.scdn.co/image/medium","width":300}]},
       "external_urls":{"spotify":"https://open.spotify.com/track/abc123"}}

class TestSpotify(unittest.TestCase):
    def test_song_like_reads_and_sets_exact_track(self):
        uri="spotify:track:abc123"
        query="uris=spotify%3Atrack%3Aabc123"
        with patch.object(s,"load_auth",return_value={"scope":s.SCOPES}),patch.object(s,"api") as api:
            for liked in (True,False):
                api.return_value=[liked]
                result=s.request({"op":"like_state","uri":uri})
                self.assertEqual(result,{"kind":"like_state","uri":uri,"liked":liked,"can_modify":True})
                api.assert_called_with("/me/library/contains?"+query)
                result=s.request({"op":"set_liked","uri":uri,"liked":liked})
                self.assertIs(result["liked"],liked)
                api.assert_called_with("/me/library?"+query,"PUT" if liked else "DELETE")
            api.side_effect=s.ApiError("forbidden","Not allowed")
            with self.assertRaises(s.ApiError):s.request({"op":"set_liked","uri":uri,"liked":True})

    def test_song_like_scope_and_invalid_input(self):
        uri="spotify:track:abc123"
        with patch.object(s,"load_auth",return_value={"scope":"user-library-read"}),patch.object(s,"api",return_value=[True]) as api:
            self.assertFalse(s.request({"op":"like_state","uri":uri})["can_modify"])
            api.reset_mock()
            for obj in ({"op":"set_liked","uri":uri,"liked":True},{"op":"like_state","uri":"spotify:episode:test"},{"op":"set_liked","uri":uri,"liked":"false"}):
                with self.assertRaises(s.ApiError):s.request(obj)
            api.assert_not_called()
        with patch.object(s,"load_auth",return_value={"scope":""}),patch.object(s,"api") as api:
            self.assertIsNone(s.request({"op":"like_state","uri":uri})["liked"])
            api.assert_not_called()

    def test_song_like_malformed_response_is_not_unliked(self):
        with patch.object(s,"load_auth",return_value={"scope":s.SCOPES}),patch.object(s,"api",return_value=[]):
            with self.assertRaises(s.ApiError):s.request({"op":"like_state","uri":"spotify:track:abc123"})

    def test_artwork_and_metadata(self):
        v={"item":TRACK,"device":{"name":"Phone","id":"dev123","volume_percent":45},"is_playing":True,"progress_ms":1000}
        with patch.object(s,"api",return_value=v) as api,patch.object(s,"art_bytes",return_value=b"cover") as art:
            a=s.snapshot()
            self.assertEqual(a["track"]["title"],"Example title")
            self.assertEqual(a["device_id"],"dev123")
            self.assertEqual(a["volume"],45)
            self.assertNotIn("cover",a)
            self.assertNotIn("qr",a)
            art.assert_not_called()
            self.assertEqual(s.request({"op":"artwork","key":"abc123","url":a["track"]["art"]})["cover"],"Y292ZXI=")
            art.assert_called_once_with("https://i.scdn.co/image/medium")
            api.assert_called_once_with("/me/player")
    def test_no_device(self):
        with patch.object(s,"api",return_value=None):
            a=s.snapshot()
            self.assertIsNone(a["track"])
            self.assertFalse(a["playing"])
    def test_unsupported_volume(self):
        with patch.object(s,"api",return_value={"device":{"name":"Phone","supports_volume":False,"volume_percent":50,"is_restricted":True}}):
            a=s.snapshot()
            self.assertIsNone(a["volume"])
            self.assertTrue(a["restricted"])
    def test_mutation_success_non_json(self):
        auth={"access_token":"fake","expires_at":s.time.time()+3600}
        for status,body in [(204,b""),(200,b"OK"),(200,b" "), (202,b"Accepted")]:
            with patch.object(s,"load_auth",return_value=auth),patch.object(s,"http_request",return_value=(status,body)):
                self.assertEqual(s.request({"op":"pause"}),{"kind":"command"})
    def test_thumbnail_uses_small_image_without_changing_full_cover(self):
        track=dict(TRACK,album={"images":[{"url":"https://i.scdn.co/image/big","width":640},
                    {"url":"https://i.scdn.co/image/medium","width":300},{"url":"https://i.scdn.co/image/small","width":64}]})
        t=s.track_info(track)
        self.assertEqual(t["art"],"https://i.scdn.co/image/medium")
        self.assertEqual(t["thumb"],"https://i.scdn.co/image/small")
    def test_playlist_miniature_with_mosaic_host(self):
        p={"id":"p1","name":"My playlist","images":[{"url":"https://mosaic.scdn.co/image/cover","width":300},{"url":"https://mosaic.scdn.co/image/small","width":64}]}
        t=s.playlist_info(p)
        self.assertEqual(t["thumb"],"https://mosaic.scdn.co/image/small")
        with patch.object(s,"http_request",return_value=(200,b"\xff\xd8fake")) as http:
            self.assertEqual(s.art_bytes(t["thumb"]),b"\xff\xd8fake")
            http.assert_called_once_with(t["thumb"],limit=s.MAX_ART)
            self.assertIsNone(s.art_bytes("https://mosaic.scdn.co.attacker.invalid/a"))
    def test_missing_image_is_blank(self):
        self.assertEqual(s.playlist_info({"id":"p1","name":"No cover","images":None})["thumb"],"")
        self.assertEqual(s.smallest_image([]),"")
    def test_pins_device(self):
        with patch.object(s,"api",return_value=None) as api:
            for op,endpoint in [("next","next"),("previous","previous"),("play","play"),("pause","pause")]:
                s.request({"op":op,"device_id":"dev+1"})
                api.assert_called_with("/me/player/"+endpoint+"?device_id=dev%2B1","POST" if op in ("next","previous") else "PUT")
            s.request({"op":"seek","value":123,"device_id":"dev+1"})
            api.assert_called_with("/me/player/seek?position_ms=123&device_id=dev%2B1","PUT")
            s.request({"op":"volume","value":30,"device_id":"dev+1"})
            api.assert_called_with("/me/player/volume?volume_percent=30&device_id=dev%2B1","PUT")
    def test_restricted_command_error(self):
        err=urllib.error.HTTPError(s.API,403,"forbidden",{},io.BytesIO(b'{"error":{"reason":"RESTRICTION_VIOLATED"}}'))
        with patch.object(s.OPENER,"open",side_effect=err):
            with self.assertRaises(s.ApiError) as cm:s.http_request(s.API)
            self.assertEqual(cm.exception.message,"Action restricted by Spotify or device")
            self.assertEqual(cm.exception.status,"forbidden")
    def test_playback_commands(self):
        with patch.object(s,"api",return_value=None) as api:
            cases=[({"op":"pause"},("/me/player/pause","PUT")),
                   ({"op":"play"},("/me/player/play","PUT")),
                   ({"op":"next"},("/me/player/next","POST")),
                   ({"op":"previous"},("/me/player/previous","POST")),
                   ({"op":"volume","value":200},("/me/player/volume?volume_percent=100","PUT")),
                   ({"op":"seek","value":12345},("/me/player/seek?position_ms=12345","PUT")),
                   ({"op":"track","uri":"spotify:track:abc123"},("/me/player/play","PUT",{"uris":["spotify:track:abc123"]}))]
            for obj,args in cases:
                self.assertEqual(s.request(obj)["kind"],"command")
                api.assert_called_with(*args)
            with self.assertRaises(s.ApiError):s.request({"op":"track","uri":"https://example.invalid"})
    def test_liked_pages_and_scopes(self):
        response={"items":[{"track":TRACK},None,{"track":None}],"next":"https://untrusted.invalid/never-fetch","limit":20}
        with patch.object(s,"load_auth",return_value={"scope":s.SCOPES}),patch.object(s,"api",return_value=response) as api:
            r=s.request({"op":"liked","offset":20})
            self.assertEqual(r["items"][0]["uri"],"spotify:track:abc123")
            self.assertEqual(r["items"][0]["position"],20)
            self.assertEqual(len(r["items"]),1)
            self.assertEqual((r["prev_offset"],r["next_offset"]),(0,40))
            api.assert_called_once_with("/me/tracks?limit=20&offset=20")
    def test_missing_library_scope_does_not_call_api(self):
        with patch.object(s,"load_auth",return_value={"scope":"user-read-playback-state"}),patch.object(s,"api") as api:
            with self.assertRaises(s.ApiError) as cm:s.request({"op":"liked"})
            self.assertEqual(cm.exception.status,"scope")
            api.assert_not_called()
    def test_playlist_list(self):
        with patch.object(s,"load_auth",return_value={"scope":s.SCOPES}),patch.object(s,"api",return_value={"items":[{"id":"pl1","name":"Road Trip","owner":{"display_name":"Owner"}}],"next":None}) as api:
            r=s.request({"op":"playlists","offset":0})
            self.assertEqual(r["items"][0]["uri"],"spotify:playlist:pl1")
            self.assertIsNone(r["next_offset"])
            api.assert_called_once_with("/me/playlists?limit=20&offset=0")
    def test_playlist_items_preserve_position(self):
        data={"items":[{"item":None},{"item":TRACK},{"track":TRACK}],"next":None}
        with patch.object(s,"load_auth",return_value={"scope":s.SCOPES}),patch.object(s,"api",return_value=data) as api:
            r=s.request({"op":"playlist_items","playlist":"pl1","offset":40})
            self.assertEqual([x["position"] for x in r["items"]],[41,42])
            api.assert_called_once_with("/playlists/pl1/items?limit=20&offset=40")
            with self.assertRaises(s.ApiError):s.request({"op":"playlist_items","playlist":"../../secret"})
    def test_play_playlist_and_liked_queue(self):
        with patch.object(s,"api",return_value=None) as api:
            s.request({"op":"playlist","uri":"spotify:playlist:pl1","position":42,"device_id":"dev"})
            api.assert_called_with("/me/player/play?device_id=dev","PUT",{"context_uri":"spotify:playlist:pl1","offset":{"position":42}})
            s.request({"op":"playlist","uri":"spotify:playlist:pl1","position":None})
            api.assert_called_with("/me/player/play","PUT",{"context_uri":"spotify:playlist:pl1"})
            s.request({"op":"tracks","uris":["spotify:track:abc123","spotify:track:def456"]})
            api.assert_called_with("/me/player/play","PUT",{"uris":["spotify:track:abc123","spotify:track:def456"]})
            with self.assertRaises(s.ApiError):s.request({"op":"tracks","uris":["https://invalid.example"]})
    def test_recent(self):
        with patch.object(s,"api",return_value={"items":[{"track":TRACK}]}) as api:
            self.assertEqual(s.request({"op":"recent"})["tracks"][0]["uri"],"spotify:track:abc123")
            api.assert_called_once_with("/me/player/recently-played?limit=12")
    def test_private_token_storage(self):
        with tempfile.TemporaryDirectory() as root:
            with patch.dict(os.environ,{"XDG_CONFIG_HOME":root}):
                with self.assertRaises(s.ApiError):s.load_auth()
                state={"client_id":"test","access_token":"fake","refresh_token":"fake2","expires_at":123}
                s.save_auth(state)
                self.assertEqual(s.load_auth(),state)
                self.assertEqual(s.auth_path().stat().st_mode & 0o777,0o600)
                s.auth_path().chmod(0o644)
                with self.assertRaises(s.ApiError):s.load_auth()
    def test_rate_limit(self):
        err=urllib.error.HTTPError(s.API,429,"limit",{"Retry-After":"120"},io.BytesIO(b""))
        with patch.object(s.OPENER,"open",side_effect=err):
            with self.assertRaises(s.ApiError) as cm:s.http_request(s.API)
            self.assertEqual(cm.exception.retry,120)
        err=urllib.error.HTTPError(s.API,429,"quota",{},io.BytesIO(b""))
        with patch.object(s.OPENER,"open",side_effect=err):
            with self.assertRaises(s.ApiError) as cm:s.http_request(s.API)
            self.assertEqual(cm.exception.retry,3600)
    def test_image_origin(self):
        with patch.object(s,"http_request") as http:
            self.assertIsNone(s.art_bytes("https://evil.invalid/image"))
            self.assertIsNone(s.art_bytes("http://i.scdn.co/image"))
            http.assert_not_called()
    def test_refresh_replaces_token(self):
        old={"client_id":"test","refresh_token":"old"}
        with patch.object(s,"token_request",return_value={"access_token":"new","expires_in":3600}) as token,patch.object(s,"save_auth"),patch.object(s,"load_auth",return_value=old),patch.object(s,"auth_guard",return_value=nullcontext()):
            a=s.refresh(old)
            self.assertEqual(a["refresh_token"],"old")
            token.assert_called_once_with({"grant_type":"refresh_token","refresh_token":"old","client_id":"test"})

if __name__=="__main__":unittest.main()

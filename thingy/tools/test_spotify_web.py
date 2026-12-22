#!/usr/bin/env python3
"""Offline verification of browser OAuth and session isolation."""
import hashlib
import base64
import http.cookiejar
import json
import os
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.parse import parse_qs,urlsplit,urlencode
from urllib.request import build_opener,HTTPCookieProcessor,Request
from urllib.error import HTTPError

import config_server as c
import spotify_api as s

CLIENT="a"*32
class WebSpotify(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        home=Path(self.temp.name)
        env=patch.dict(os.environ,XDG_CONFIG_HOME=str(home))
        env.start();self.addCleanup(env.stop)
        cfg=home/"thingy"
        config=patch.multiple(c,CONFIG=cfg,MEDIA=cfg/"media",ACTIONS=cfg/"deck-actions")
        config.start();self.addCleanup(config.stop)
        self.server=c.BoundedHTTPServer(("127.0.0.1",0),c.Handler)
        self.server.editor=c.Editor()
        self.thread=threading.Thread(target=self.server.serve_forever,daemon=True);self.thread.start()
        self.addCleanup(self.server.server_close);self.addCleanup(self.server.shutdown)
        self.base="http://127.0.0.1:"+str(self.server.server_port)
        self.a=build_opener(HTTPCookieProcessor(http.cookiejar.CookieJar()))
        self.b=build_opener(HTTPCookieProcessor(http.cookiejar.CookieJar()))
    def req(self,client,path,data=None,headers=None):
        h={"Content-Type":"application/json"};h.update(headers or {})
        r=Request(self.base+path,data=None if data is None else json.dumps(data).encode(),headers=h)
        with client.open(r,timeout=8) as resp:return json.loads(resp.read())
    def denied(self,code,client,path,data=None,headers=None):
        with self.assertRaises(HTTPError) as err:self.req(client,path,data,headers)
        self.assertEqual(err.exception.code,code)
    def login(self,client):
        self.req(client,"/api/login",{"pin":self.server.editor.pin})
    def test_isolation_exchange_disconnect(self):
        status="/api/spotify/status";start="/api/spotify/start";finish="/api/spotify/finish"
        self.denied(403,self.a,status)
        self.denied(403,self.a,start,{"client_id":CLIENT})
        self.login(self.a);self.login(self.b)
        self.denied(403,self.a,start,{"client_id":CLIENT},{"Origin":"http://other.local"})
        self.denied(400,self.a,start,{"client_id":"bad"})
        self.assertFalse(self.req(self.a,status)["linked"])
        response=self.req(self.a,start,{"client_id":CLIENT})
        self.assertEqual(set(response),{"url","expires_in"})
        auth=urlsplit(response["url"]);query=parse_qs(auth.query)
        self.assertEqual(auth.netloc,"accounts.spotify.com")
        self.assertEqual(query["redirect_uri"],[s.REDIRECT])
        self.assertEqual(query["code_challenge_method"],["S256"])
        state=query["state"][0]
        attempt=next(iter(self.server.editor.spotify_pending.values()))
        challenge=base64.urlsafe_b64encode(hashlib.sha256(attempt["verifier"].encode()).digest()).decode().rstrip("=")
        self.assertEqual(query["code_challenge"],[challenge])
        callback=s.REDIRECT+"?"+urlencode({"state":state,"code":"example-code"})
        self.denied(400,self.b,finish,{"callback":callback})
        self.denied(400,self.a,finish,{"callback":callback.replace("127.0.0.1","example.invalid")})
        self.denied(400,self.a,finish,{"callback":s.REDIRECT+"?state=bad&code=x"})
        with patch.object(s,"token_request",return_value={"access_token":"fake-access","refresh_token":"fake-refresh","expires_in":3600}) as exchange:
            self.assertEqual(self.req(self.a,finish,{"callback":callback}),{"linked":True,"client_id":CLIENT})
            exchange.assert_called_once_with({"grant_type":"authorization_code","code":"example-code","redirect_uri":s.REDIRECT,"client_id":CLIENT,"code_verifier":attempt["verifier"]})
            self.denied(400,self.a,finish,{"callback":callback})
        self.assertEqual(s.auth_path().stat().st_mode&0o777,0o600)
        self.assertEqual(self.req(self.b,status),{"linked":True,"client_id":CLIENT})
        with patch.object(s,"api",return_value={"device":{"name":"Test PC"}}):
            self.assertEqual(self.req(self.a,"/api/spotify/check",{}),{"ok":True,"device":"Test PC"})
        previous=s.load_auth()
        self.assertEqual(self.req(self.a,"/api/spotify/disconnect",{}),{"linked":False,"client_id":""})
        self.assertFalse(s.auth_path().exists())
        with self.assertRaises(s.ApiError):s.refresh(previous)
        self.assertFalse(s.auth_path().exists())
    def test_expired_cancel_and_relink_preserve_existing(self):
        self.login(self.a)
        saved={"client_id":CLIENT,"access_token":"existing","refresh_token":"existing-refresh","expires_at":time.time()+300}
        s.save_auth(saved)
        r=self.req(self.a,"/api/spotify/start",{"client_id":CLIENT})
        q=parse_qs(urlsplit(r["url"]).query);callback=s.REDIRECT+"?"+urlencode({"state":q["state"][0],"code":"test-code"})
        next(iter(self.server.editor.spotify_pending.values()))["deadline"]=time.monotonic()-1
        self.denied(400,self.a,"/api/spotify/finish",{"callback":callback})
        self.assertEqual(s.load_auth(),saved)
        self.req(self.a,"/api/spotify/start",{"client_id":CLIENT})
        self.req(self.a,"/api/spotify/cancel",{})
        self.assertFalse(self.server.editor.spotify_pending)
        self.assertEqual(s.load_auth(),saved)
        stale=dict(saved,access_token="older")
        with patch.object(s,"token_request") as token:
            self.assertEqual(s.refresh(stale),saved);token.assert_not_called()
if __name__=="__main__":unittest.main()

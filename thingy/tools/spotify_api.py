#!/usr/bin/env python3
"""Thingy's private Spotify Connect helper. Python stdlib only.
All network operations run in a subprocess launched by the Rust worker, never
the SDL thread. OAuth PKCE does not use or store a client secret.
"""
import base64
from contextlib import contextmanager
import fcntl
import hashlib
import hmac
import http.server
import json
import os
from pathlib import Path
import re
import secrets
import stat
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request

AUTH_URL = "https://accounts.spotify.com/authorize"
TOKEN_URL = "https://accounts.spotify.com/api/token"
API = "https://api.spotify.com/v1"
REDIRECT = "http://127.0.0.1:8765/callback"
SCOPES = "user-read-playback-state user-modify-playback-state user-read-recently-played user-library-read user-library-modify playlist-read-private playlist-read-collaborative"
PAGE_SIZE = 20
MAX_JSON = 1024 * 1024
MAX_ART = 1024 * 1024
TIMEOUT = 6

class ApiError(Exception):
    def __init__(self, status, message, retry=0):
        self.status, self.message, self.retry = status, message, retry
        super().__init__(message)

class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None

OPENER = urllib.request.build_opener(NoRedirect())

def auth_path():
    root = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home()/".config")
    return root/"thingy"/"spotify.json"

def load_auth():
    p = auth_path()
    try:
        # Refuse symlinks, world-readable files, or another user's credentials.
        with os.fdopen(os.open(p, os.O_RDONLY | getattr(os,"O_NOFOLLOW",0)), "r") as f:
            st = os.fstat(f.fileno())
            if not stat.S_ISREG(st.st_mode) or st.st_uid != os.getuid() or st.st_mode & 0o077:
                raise ApiError("auth", "Spotify token file must be private")
            a = json.load(f)
        if not isinstance(a,dict) or not a.get("client_id") or not a.get("refresh_token"):
            raise ApiError("auth", "Reconnect in Thingy Studio → Spotify")
        return a
    except FileNotFoundError:
        raise ApiError("auth", "Connect Spotify in Thingy Studio → Spotify", 30) from None
    except (OSError, ValueError, TypeError):
        raise ApiError("auth", "Cannot read Spotify login; sign in again", 30) from None

def save_auth(a):
    p = auth_path()
    p.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
    fd, name = tempfile.mkstemp(prefix=".spotify-",dir=p.parent)
    try:
        with os.fdopen(fd,"w") as f:
            json.dump(a,f)
            f.flush()
            os.fsync(f.fileno())
        os.replace(name,p)
    finally:
        if os.path.exists(name): os.unlink(name)

@contextmanager
def auth_guard():
    """Serialize token replacement, refresh and logout across helper processes."""
    p=auth_path()
    p.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
    fd=os.open(p.parent/"spotify.lock", os.O_CREAT|os.O_RDWR|getattr(os,"O_NOFOLLOW",0),0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        yield
    finally:
        os.close(fd)

def disconnect():
    with auth_guard():
        auth_path().unlink(missing_ok=True)

def authorization(client_id):
    if not isinstance(client_id,str) or not re.fullmatch(r"[a-fA-F0-9]{32}",client_id):
        raise ApiError("auth","Client ID should be 32 hexadecimal characters")
    state=secrets.token_urlsafe(32)
    verifier=secrets.token_urlsafe(64)
    challenge=base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")
    query=urllib.parse.urlencode({"client_id":client_id,"response_type":"code","redirect_uri":REDIRECT,
        "code_challenge_method":"S256","code_challenge":challenge,"state":state,"scope":SCOPES})
    return {"client_id":client_id,"state":state,"verifier":verifier,
            "deadline":time.monotonic()+300,"url":AUTH_URL+"?"+query}

def callback_code(pending, callback):
    if not isinstance(callback,str) or len(callback)>8192:
        raise ApiError("auth","Paste the complete callback URL from your browser")
    try:
        url=urllib.parse.urlsplit(callback.strip())
        if (url.scheme,url.netloc,url.path,url.fragment)!=("http","127.0.0.1:8765","/callback",""):
            raise ValueError()
        q=urllib.parse.parse_qs(url.query, strict_parsing=True, max_num_fields=12)
    except ValueError:
        raise ApiError("auth","Paste the complete http://127.0.0.1:8765/callback URL") from None
    if len(q.get("state",[]))!=1 or not hmac.compare_digest(q["state"][0].encode(),pending["state"].encode()):
        raise ApiError("auth","That callback belongs to another authorization attempt. Start again.")
    if q.get("error"):
        raise ApiError("auth","Spotify authorization was declined. Start again.")
    codes=q.get("code",[])
    if len(codes)!=1 or not 1<=len(codes[0])<=4096 or any(ord(c)<33 or ord(c)>126 for c in codes[0]):
        raise ApiError("auth","No valid authorization code. Start again.")
    return codes[0]

def exchange_authorization(pending,code):
    with auth_guard():
        tokens=token_request({"grant_type":"authorization_code","code":code,"redirect_uri":REDIRECT,
            "client_id":pending["client_id"],"code_verifier":pending["verifier"]})
        store_token(pending["client_id"],tokens)

def connection_status():
    try:
        a=load_auth()
        return {"linked":True,"client_id":a["client_id"]}
    except ApiError:
        return {"linked":False,"client_id":""}

def http_request(url, method="GET", body=None, headers=None, limit=MAX_JSON):
    req = urllib.request.Request(url, data=body, headers=headers or {}, method=method)
    try:
        with OPENER.open(req, timeout=TIMEOUT) as r:
            data = r.read(limit+1)
            if len(data)>limit: raise ApiError("network","Response too large",30)
            return r.status, data
    except urllib.error.HTTPError as e:
        if e.code==429:
            retry_header=e.headers.get("Retry-After")
            try: delay=max(1,int(retry_header))
            except (TypeError,ValueError): delay=3600
            # A quota response may not specify a retry time. Back off rather
            # than guessing a short interval and hammering the endpoint.
            raise ApiError("rate", "Spotify request limit; waiting", delay) from None
        if e.code==401: raise ApiError("unauthorized","Spotify login expired",30) from None
        if e.code==403:
            # Show only known, safe reason codes; never log raw responses.
            try: reason=(json.loads(e.read(4096)).get("error") or {}).get("reason","")
            except (ValueError,TypeError,AttributeError,OSError): reason=""
            messages={"RESTRICTION_VIOLATED":"Action restricted by Spotify or device",
                      "PREMIUM_REQUIRED":"Spotify Premium required",
                      "NO_ACTIVE_DEVICE":"No active Spotify playback device"}
            raise ApiError("forbidden",messages.get(reason,"Action not allowed by Spotify or device"),0) from None
        if e.code==404: raise ApiError("device","No active Spotify playback device",15) from None
        if e.code==400: raise ApiError("bad_request","Spotify rejected the request",0) from None
        raise ApiError("network",f"Spotify HTTP {e.code}",30) from None
    except (OSError, urllib.error.URLError, TimeoutError):
        raise ApiError("network","Spotify unavailable; check network",20) from None

def decoded(raw):
    try: return json.loads(raw)
    except (ValueError,TypeError):
        raise ApiError("network","Invalid Spotify response",30) from None

def token_request(fields):
    body=urllib.parse.urlencode(fields).encode()
    _,raw=http_request(TOKEN_URL,"POST",body,{"Content-Type":"application/x-www-form-urlencoded"})
    v=decoded(raw)
    if not isinstance(v,dict) or not v.get("access_token"):
        raise ApiError("auth","Spotify authorization failed")
    return v

def store_token(client_id, update, old=None):
    old=old or {}
    result={"client_id":client_id,"access_token":update["access_token"],
            "refresh_token":update.get("refresh_token") or old.get("refresh_token"),
            "expires_at":time.time()+max(30,int(update.get("expires_in",3600))),
            "scope":update.get("scope",old.get("scope",SCOPES))}
    if not result["refresh_token"]: raise ApiError("auth","Spotify did not return a refresh token")
    save_auth(result)
    return result

def refresh(a):
    try:
        with auth_guard():
            current=load_auth()
            # A new browser link or another refresh may have completed while
            # this process was polling. Never overwrite those credentials.
            if current!=a:return current
            update=token_request({"grant_type":"refresh_token","refresh_token":current["refresh_token"],"client_id":current["client_id"]})
            return store_token(current["client_id"],update,current)
    except ApiError as e:
        if e.status in ("bad_request","unauthorized"):
            raise ApiError("auth","Spotify login expired; reconnect in Thingy Studio",30) from None
        raise

def api(path, method="GET", data=None):
    a=load_auth()
    if not a.get("access_token") or time.time() >= float(a.get("expires_at",0))-60:
        a=refresh(a)
    for attempt in range(2):
        headers={"Authorization":"Bearer "+a["access_token"]}
        body=None
        if data is not None:
            headers["Content-Type"]="application/json"
            body=json.dumps(data).encode()
        elif method in ("PUT","POST"): body=b""
        try:
            code,raw=http_request(API+path,method,body,headers)
            # Playback mutations are successful on any 2xx response. Some
            # Spotify devices/proxies return a non-JSON success body.
            # Do not parse it as playback state or report a false failure.
            return None if method != "GET" or code==204 or not raw.strip() else decoded(raw)
        except ApiError as e:
            if e.status=="unauthorized" and attempt==0:
                a=refresh(a)
                continue
            raise

def login(client_id):
    pending=authorization(client_id)
    state=pending["state"]
    outcome={}
    class Handler(http.server.BaseHTTPRequestHandler):
        def log_message(self, *_): pass  # never log OAuth callback paths/codes
        def do_GET(self):
            path=urllib.parse.urlsplit(self.path)
            q=urllib.parse.parse_qs(path.query)
            if path.path!="/callback" or not hmac.compare_digest(q.get("state",[""])[0],state):
                self.send_response(400); self.end_headers(); self.wfile.write(b"Invalid callback."); return
            if q.get("error"):
                outcome["error"]=True
            elif q.get("code"):
                outcome["code"]=q["code"][0]
            text=b"Spotify authorization received. Return to your Pi SSH terminal."
            self.send_response(200); self.send_header("Content-Type","text/plain; charset=utf-8"); self.end_headers(); self.wfile.write(text)
    with http.server.HTTPServer(("127.0.0.1",8765),Handler) as server:
        server.timeout=1
        print("Open this URL in the computer browser connected through the SSH port forward:\n")
        print(pending["url"],flush=True)
        deadline=pending["deadline"]
        while not outcome and time.monotonic()<deadline:
            server.handle_request()
    if not outcome.get("code"): raise ApiError("auth","Authorization declined or timed out")
    exchange_authorization(pending,outcome["code"])
    print("Spotify login saved privately. You can close the browser and open Spotify in Thingy.")

def nonnegative(x, default=0):
    try: return max(0,int(x))
    except (ValueError,TypeError,OverflowError): return default

def smallest_image(images):
    candidates=[i for i in (images or []) if isinstance(i,dict) and isinstance(i.get("url"),str) and i["url"]]
    if not candidates: return ""
    def rank(i):
        w=nonnegative(i.get("width"))
        return (w==0, w<56, w if w>=56 else -w)
    return min(candidates,key=rank)["url"]

def track_info(item):
    if not isinstance(item,dict) or not item.get("name"): return None
    album=item.get("album") or {}
    show=item.get("show") or {}
    artists=", ".join(str(a.get("name","")) for a in (item.get("artists") or []) if isinstance(a,dict) and a.get("name")) or show.get("name") or ""
    images=album.get("images") or item.get("images") or show.get("images") or []
    candidates=[i for i in images if isinstance(i,dict) and i.get("url")]
    # Use the smallest artwork at least 250px, if available.
    candidates.sort(key=lambda i: (nonnegative(i.get("width"))<250, abs(nonnegative(i.get("width"))-300)))
    uri=str(item.get("uri") or "")
    external=(item.get("external_urls") or {}).get("spotify") or ""
    if not re.fullmatch(r"https://open\.spotify\.com/(track|episode)/[A-Za-z0-9]+",external):
        match=re.fullmatch(r"spotify:(track|episode):([A-Za-z0-9]+)",uri)
        external=f"https://open.spotify.com/{match[1]}/{match[2]}" if match else ""
    return {"key":str(item.get("id") or uri or item["name"])[:256],
            "title":str(item["name"])[:300],"artist":str(artists)[:300],
            "duration_ms":nonnegative(item.get("duration_ms")),"uri":uri,
            "url":external,"art":candidates[0]["url"] if candidates else "","thumb":smallest_image(images)}

def art_bytes(url):
    p=urllib.parse.urlsplit(url)
    # Fetch only Spotify's HTTPS image hosts, with no redirects and no token.
    if p.scheme!="https" or not p.hostname or p.username or p.password or p.port not in (None,443):
        return None
    if not (p.hostname.endswith(".scdn.co") or p.hostname.endswith(".spotifycdn.com")): return None
    try:
        _,raw=http_request(url,limit=MAX_ART)
        if raw.startswith(b"\xff\xd8") or raw.startswith(b"\x89PNG\r\n\x1a\n"): return raw
    except ApiError: pass
    return None

def b64(data): return base64.b64encode(data).decode() if data else None

def snapshot():
    value=api("/me/player")
    if not isinstance(value,dict):
        return {"kind":"snapshot","track":None,"device":"","device_id":"","playing":False,"progress_ms":0,"volume":None}
    device=value.get("device") or {}
    return {"kind":"snapshot","track":track_info(value.get("item")),
            "device":str(device.get("name") or "")[:160],
            "device_id":str(device.get("id") or "")[:256],
            "restricted":bool(device.get("is_restricted")),
            "playing":bool(value.get("is_playing")),"progress_ms":nonnegative(value.get("progress_ms")),
            "volume":device.get("volume_percent") if device.get("supports_volume",True) else None,
            "disallows":(value.get("actions") or {}).get("disallows") or {}}

def require_scopes(*needed):
    granted=set(str(load_auth().get("scope","")).split())
    if not set(needed).issubset(granted):
        raise ApiError("scope","Sign in again for library access",0)

def playlist_info(item):
    if not isinstance(item,dict) or not item.get("name"):
        return None
    ident=str(item.get("id") or "")
    if not re.fullmatch(r"[A-Za-z0-9]{1,64}",ident): return None
    owner=item.get("owner") or {}
    return {"key":ident,"title":str(item["name"])[:300],
            "artist":str(owner.get("display_name") or owner.get("id") or "")[:300],
            "uri":"spotify:playlist:"+ident,"duration_ms":0,"art":"","thumb":smallest_image(item.get("images")),"url":"https://open.spotify.com/playlist/"+ident}

def library_page(obj):
    op=obj.get("op")
    offset=min(1_000_000,nonnegative(obj.get("offset")))
    query=urllib.parse.urlencode({"limit":PAGE_SIZE,"offset":offset})
    if op=="liked":
        require_scopes("user-library-read")
        path="/me/tracks?"+query
    elif op=="playlists":
        require_scopes("playlist-read-private","playlist-read-collaborative")
        path="/me/playlists?"+query
    else:
        require_scopes("playlist-read-private")
        ident=str(obj.get("playlist",""))
        if not re.fullmatch(r"[A-Za-z0-9]{1,64}",ident):
            raise ApiError("bad_request","Invalid playlist")
        path="/playlists/"+ident+"/items?"+query
    v=api(path) or {}
    if not isinstance(v,dict) or not isinstance(v.get("items"),list):
        raise ApiError("bad_request","Spotify list unavailable")
    items=[]
    for i,entry in enumerate(v["items"][:PAGE_SIZE]):
        if not isinstance(entry,dict): continue
        if op=="playlists":
            item=playlist_info(entry)
        else:
            # Personal API uses 'item' on playlist entries. Older replies may use 'track'.
            raw=entry.get("item") or entry.get("track")
            item=track_info(raw)
            if item and (not re.fullmatch(r"spotify:track:[A-Za-z0-9]{1,64}",item["uri"]) or raw.get("is_local") or raw.get("is_playable") is False):
                item=None
        if item:
            item["position"]=offset+i  # preserve absolute playlist position even if rows are filtered
            items.append(item)
    # Never fetch arbitrary URLs from API response; compute the next bounded offset.
    limit=min(PAGE_SIZE,max(1,nonnegative(v.get("limit"),PAGE_SIZE)))
    return {"kind":"page","items":items,
            "next_offset":offset+limit if v.get("next") and offset+limit<=1_000_000 else None,
            "prev_offset":max(0,offset-limit) if offset else None}

def player_path(endpoint,obj,**params):
    device_id=obj.get("device_id")
    if isinstance(device_id,str) and device_id:
        params["device_id"]=device_id[:256]
    return "/me/player/"+endpoint+("?" + urllib.parse.urlencode(params) if params else "")

def song_like(obj):
    """Read or explicitly set one track's saved state, independently of playback."""
    uri=obj.get("uri")
    if not isinstance(uri,str) or not re.fullmatch(r"spotify:track:[A-Za-z0-9]{1,64}",uri):
        raise ApiError("bad_request","This song cannot be liked")
    scopes=set(load_auth().get("scope","").split())
    can_read="user-library-read" in scopes
    can_modify=can_read and "user-library-modify" in scopes
    query=urllib.parse.urlencode({"uris":uri})
    if obj["op"]=="set_liked":
        liked=obj.get("liked")
        if type(liked) is not bool:
            raise ApiError("bad_request","Invalid liked-song state")
        if not can_modify:
            raise ApiError("forbidden","Reconnect Spotify in Studio")
        api("/me/library?"+query,"PUT" if liked else "DELETE")
    elif not can_read:
        liked=None
    else:
        result=api("/me/library/contains?"+query)
        if not isinstance(result,list) or len(result)!=1 or type(result[0]) is not bool:
            raise ApiError("invalid_response","Cannot check Liked Songs")
        liked=result[0]
    return {"kind":"like_state","uri":uri,"liked":liked,"can_modify":can_modify}

def request(obj):
    op=obj.get("op")
    if op=="snapshot": return snapshot()
    if op in ("like_state","set_liked"): return song_like(obj)
    if op=="artwork":
        return {"kind":"artwork","key":str(obj.get("key",""))[:300],
                "cover":b64(art_bytes(str(obj.get("url",""))))}
    if op in ("liked","playlists","playlist_items"): return library_page(obj)
    if op=="recent":
        v=api("/me/player/recently-played?limit=12") or {}
        tracks=[t for item in v.get("items",[]) if (t:=track_info(item.get("track"))) is not None]
        return {"kind":"recent","tracks":tracks[:12]}
    if op=="play": api(player_path("play",obj),"PUT")
    elif op=="pause": api(player_path("pause",obj),"PUT")
    elif op=="next": api(player_path("next",obj),"POST")
    elif op=="previous": api(player_path("previous",obj),"POST")
    elif op=="seek": api(player_path("seek",obj,position_ms=min(86400000,nonnegative(obj.get("value")))),"PUT")
    elif op=="volume": api(player_path("volume",obj,volume_percent=min(100,nonnegative(obj.get("value")))),"PUT")
    elif op=="track":
        uri=str(obj.get("uri",""))
        if not re.fullmatch(r"spotify:track:[A-Za-z0-9]{1,64}",uri):
            raise ApiError("bad_request","This track cannot be played")
        api(player_path("play",obj),"PUT",{"uris":[uri]})
    elif op=="tracks":
        uris=obj.get("uris")
        if not isinstance(uris,list) or not 1<=len(uris)<=PAGE_SIZE or not all(isinstance(u,str) and re.fullmatch(r"spotify:track:[A-Za-z0-9]{1,64}",u) for u in uris):
            raise ApiError("bad_request","Invalid track list")
        api(player_path("play",obj),"PUT",{"uris":uris})
    elif op=="playlist":
        uri=str(obj.get("uri",""))
        if not re.fullmatch(r"spotify:playlist:[A-Za-z0-9]{1,64}",uri):
            raise ApiError("bad_request","Invalid playlist")
        body={"context_uri":uri}
        if obj.get("position") is not None:
            body["offset"]={"position":min(1_000_000,nonnegative(obj["position"]))}
        api(player_path("play",obj),"PUT",body)
    else: raise ApiError("bad_request","Unknown Spotify command")
    return {"kind":"command"}

def main():
    if len(sys.argv)==3 and sys.argv[1]=="login":
        try: login(sys.argv[2])
        except (ApiError,OSError) as e:
            print(e.message if isinstance(e,ApiError) else "Cannot complete Spotify login. Check port 8765 and network.",file=sys.stderr)
            return 1
        return 0
    if sys.argv[1:]==["reauthorize"]:
        try: login(load_auth()["client_id"])
        except (ApiError,OSError) as e:
            print(e.message if isinstance(e,ApiError) else "Cannot complete Spotify login. Check port 8765 and network.",file=sys.stderr)
            return 1
        return 0
    if sys.argv[1:]==["check"]:
        try:
            v=api("/me/player")
            if isinstance(v,dict):
                name=(v.get("device") or {}).get("name") or "unknown"
                print("Spotify authorization OK. Active device:", name)
            else: print("Spotify authorization OK. Start a track on your phone/PC.")
            return 0
        except ApiError as e:
            print(e.message,file=sys.stderr);return 1
    if sys.argv[1:]==["link"]:
        try:
            t=snapshot().get("track")
            print(t["url"] if t and t["url"] else "No current Spotify track link")
            return 0
        except ApiError as e:
            print(e.message,file=sys.stderr);return 1
    if sys.argv[1:]==["logout"]:
        disconnect()
        print("Removed local Spotify login. Revoke app access in Spotify account settings if desired.")
        return 0
    if sys.argv[1:]==["request"]:
        try:
            obj=json.loads(sys.stdin.readline(16384))
            result=request(obj)
            result["ok"]=True
        except ApiError as e:
            result={"ok":False,"status":e.status,"message":e.message,"retry":e.retry}
        except Exception:
            # Never include raw HTTP responses, auth file contents or tokens.
            result={"ok":False,"status":"network","message":"Spotify helper error","retry":30}
        print(json.dumps(result,ensure_ascii=True,separators=(",",":")),flush=True)
        return 0
    print("Usage: spotify_api.py login CLIENT_ID | reauthorize | check | link | logout | request",file=sys.stderr)
    return 2

if __name__=="__main__": sys.exit(main())

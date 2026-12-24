#!/usr/bin/env python3
"""Thingy local editor. No shell execution, cloud accounts, or inbound PC listener."""
import base64, hashlib, hmac, http.server, io, ipaddress, json, math, os, re, secrets, socket, threading, time
from pathlib import Path
from urllib.parse import urlparse, parse_qs, urlencode
from urllib.request import urlopen, build_opener, HTTPRedirectHandler, Request
from PIL import Image, ImageOps, ImageDraw
import spotify_api

ROOT=Path(__file__).resolve().parents[1]
CONFIG=Path(os.environ.get("XDG_CONFIG_HOME") or Path.home()/".config")/"thingy"
MEDIA=CONFIG/"media"; ACTIONS=CONFIG/"deck-actions"
PORT=int(os.environ.get("THINGY_CONFIG_PORT","8080"))
MEDIA_ID=re.compile(r"^[0-9a-f]{24}$")
ENERGY_FIELDS="temperature_2m,apparent_temperature,relative_humidity_2m,weather_code,wind_speed_10m"
MAX_BODY=3*1024*1024
Image.MAX_IMAGE_PIXELS=20_000_000

def write_json(path,value):
    tmp=path.with_name(f".{path.name}.{secrets.token_hex(4)}.tmp")
    try:
        with tmp.open("w",encoding="utf-8") as f: json.dump(value,f,separators=(",",":"),ensure_ascii=False,allow_nan=False)
        os.chmod(tmp,0o600);os.replace(tmp,path)
    finally:
        tmp.unlink(missing_ok=True)

def read_json(path,default):
    try:return json.loads(path.read_text(encoding="utf-8"))
    except (OSError,ValueError):return default

COMPANION_VERSION="0.11.8"
ICON_NAMES=("music","mic","speaker","volume-up","volume-down","mute","play","pause","clock","weather","picture","deck","settings","pc","lock","power","sleep","browser","folder","terminal")
DASH_TILES=("deck","spotify","weather","clock","picture","settings","clock_widget","weather_widget","pc_widget","empty")
POWER_TARGETS=("lock","sleep","shutdown","restart")
def app_id(v):return isinstance(v,str) and bool(re.fullmatch(r"[a-zA-Z0-9_-]{1,48}",v))
def process_id(v):return isinstance(v,str) and bool(re.fullmatch(r"[a-z0-9._-]{1,48}",v))
def app_audio_target(v):
    parts=v.split(":") if isinstance(v,str) else []
    return len(parts)==2 and parts[0] in ("mute","up","down") and process_id(parts[1])
DASH_PAGE_LIMIT=8
def blank_dashboard():
    # Keep the first page in the legacy "tiles" field so a rollback or older
    # installation can still render the existing layout.
    return {"enabled":False,"color":"#202125","photo":"","tiles":list(DASH_TILES[:6]),"extra_pages":[]}
def valid_dashboard_tiles(tiles):
    return isinstance(tiles,list) and len(tiles)==6 and all(isinstance(t,str) and t in DASH_TILES for t in tiles)
def dashboard_config(raw):
    d=blank_dashboard()
    if not isinstance(raw,dict):return d
    tiles=raw.get("tiles")
    if not valid_dashboard_tiles(tiles):tiles=d["tiles"]
    tiles=list(tiles)
    extra=raw.get("extra_pages",[])
    if not isinstance(extra,list) or len(extra)>=DASH_PAGE_LIMIT or any(not valid_dashboard_tiles(p) for p in extra):
        raise ValueError("Use up to eight dashboard pages with six valid tiles each")
    extra=[list(p) for p in extra]
    # Settings must remain reachable on at least one of the swipeable pages.
    if not any("settings" in p for p in [tiles,*extra]):tiles[-1]="settings"
    return {"enabled":raw.get("enabled") is True,"color":color(raw.get("color"),"#202125"),"photo":media(raw.get("photo"),"photo"),"tiles":tiles,"extra_pages":extra}
def advanced_snapshot(raw,apps):
    if not isinstance(raw,dict):return {}
    ids={a["id"] for a in apps if app_id(a.get("id"))}
    running=raw.get("running",[])
    foreground=raw.get("foreground")
    version=raw.get("version")
    a=raw.get("app_audio")
    audio={}
    if isinstance(a,dict):
        for k,v in list(a.items())[:100]:
            if process_id(k) and isinstance(v,dict) and type(v.get("muted")) is bool and type(v.get("volume")) is int and 0<=v["volume"]<=100:
                audio[k]={"muted":v["muted"],"volume":v["volume"]}
    return {"version":version if isinstance(version,str) and re.fullmatch(r"[0-9]{1,3}\.[0-9]{1,3}\.[0-9]{1,3}",version) else "",
            "foreground":foreground if app_id(foreground) and foreground in ids else "",
            "running":sorted({v for v in running[:100] if app_id(v) and v in ids}) if isinstance(running,list) else [],
            "app_audio":audio,"power":raw.get("power") is True}
def blank_button():return {"label":"","show_label":True,"kind":"none","target":"","color":"#424242","icon":"","icon_size":100,"muted_icon":"","muted_color":"#b4232f","active_when_running":False,"active_icon":"","active_color":"#20855d","shape":"rounded","text_size":17,"text_position":"auto","icon_x":50,"icon_y":50,"steps":[]}
def blank_page(name="Main"):return {"name":name,"profile_app":"","buttons":[blank_button() for _ in range(12)]}
def defaults():
    return {"revision":"initial","pages":[blank_page()],"dashboard":blank_dashboard(),"clock":{"layout":"plain","photo":"","dim":30,"color":"#ffffff","date":True,"hour":"device","weather":False},
            "picture":{"photos":[],"seconds":15,"fit":"cover"},"weather":{"photo":"","dim":45,"color":"#ffffff","place":"","lat":None,"lon":None,"unit":"C"}}
def short(v,n=80):return str(v or "").replace("\x00","").strip()[:n]
def choice(v,allowed,default):return v if isinstance(v,str) and v in allowed else default
def color(v,default="#ffffff"):return v.lower() if isinstance(v,str) and re.fullmatch(r"#[0-9a-fA-F]{6}",v) else default
def integer(v,lo,hi,default):
    try:return max(lo,min(hi,int(v)))
    except (ValueError,TypeError,OverflowError):return default
def media(v,kind):
    if v=="figma" and kind=="photo":return v
    if kind=="icon" and isinstance(v,str) and v.startswith("icon:") and v[5:] in ICON_NAMES:return v
    if isinstance(v,str) and MEDIA_ID.fullmatch(v) and (MEDIA/(v+("-icon.png" if kind=="icon" else "-screen.png"))).is_file():return v
    return ""
def coordinate(v,limit):
    if v is None or v=="":return None
    try:
        f=float(v);return round(f,5) if math.isfinite(f) and abs(f)<=limit else None
    except (ValueError,TypeError):return None
def valid_url(url):
    try:
        p=urlparse(url)
        return p.scheme in ("http","https") and bool(p.hostname) and not p.username and not p.password and not any(ord(c)<32 for c in url)
    except ValueError:return False
MODS={"CTRL","ALT","SHIFT","WIN"}
KEYS=set("ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789")|{f"F{i}" for i in range(1,13)}|{"ENTER","TAB","ESC","SPACE","BACKSPACE","DELETE","UP","DOWN","LEFT","RIGHT","HOME","END","PAGEUP","PAGEDOWN","VOLUMEUP","VOLUMEDOWN","MUTE","PLAYPAUSE","NEXTTRACK","PREVTRACK"}
def valid_steam_id(value):
    return isinstance(value,str) and bool(re.fullmatch(r"[1-9][0-9]{0,9}",value)) and int(value)<=4294967295

def steam_catalog(raw):
    games={}
    if isinstance(raw,list):
        for g in raw[:1000]:
            if isinstance(g,dict) and valid_steam_id(g.get("id")):
                name=short(g.get("name"),100)
                if name:games[g["id"]]=name
    return [{"id":k,"name":v} for k,v in sorted(games.items(),key=lambda item:(item[1].casefold(),item[0]))]

def valid_hotkey(value):
    keys=value.upper().split("+")
    return 1<=len(keys)<=5 and keys[-1] in KEYS and all(k in MODS for k in keys[:-1]) and len(set(keys))==len(keys)
MAX_STEPS=12
MAX_DELAY_MS=10000
MAX_TOTAL_DELAY_MS=30000
def validate_steps(steps):
    if not isinstance(steps,list) or not 1<=len(steps)<=MAX_STEPS:
        raise ValueError(f"A macro needs 1–{MAX_STEPS} actions")
    out=[];total_delay=0
    for i,step in enumerate(steps,1):
        if not isinstance(step,dict):raise ValueError(f"Macro action {i} is invalid")
        kind=step.get("kind");target=short(step.get("target"),512)
        if kind=="delay":
            ms=step.get("ms")
            if type(ms) is not int or not 100<=ms<=MAX_DELAY_MS:
                raise ValueError(f"Action {i}: delay must be 100–{MAX_DELAY_MS} ms")
            total_delay+=ms;out.append({"kind":"delay","ms":ms})
            continue
        if kind=="url" and not valid_url(target):raise ValueError(f"Action {i}: enter an HTTP(S) URL")
        if kind=="hotkey" and not valid_hotkey(target):raise ValueError(f"Action {i}: invalid shortcut")
        if kind=="app" and not re.fullmatch(r"[a-zA-Z0-9_-]{1,48}",target):
            raise ValueError(f"Action {i}: choose an approved app")
        if kind=="steam" and not valid_steam_id(target):raise ValueError(f"Action {i}: choose an installed Steam game")
        if kind not in ("app","url","hotkey","steam"):raise ValueError(f"Action {i}: unsupported macro action")
        out.append({"kind":kind,"target":target})
    if total_delay>MAX_TOTAL_DELAY_MS:raise ValueError("A macro can wait at most 30 seconds in total")
    if all(s["kind"]=="delay" for s in out):raise ValueError("Add at least one app, game, website or shortcut")
    return out

THINGY_APPS=("spotify","clock","weather","picture")
AUDIO_TARGETS={"speaker_mute":"speaker","volume_up":"speaker","volume_down":"speaker","mic_mute":"microphone","mic_up":"microphone","mic_down":"microphone"}
def audio_snapshot(raw):
    result={}
    if isinstance(raw,dict):
        for endpoint in ("speaker","microphone"):
            v=raw.get(endpoint)
            if isinstance(v,dict) and type(v.get("muted")) is bool and type(v.get("volume")) is int and 0<=v["volume"]<=100:
                result[endpoint]={"muted":v["muted"],"volume":v["volume"]}
    return result

def validate(raw):
    if not isinstance(raw,dict):raise ValueError("Invalid configuration")
    d=defaults()
    pages=raw.get("pages")
    if not isinstance(pages,list) or not 1<=len(pages)<=8:raise ValueError("Use 1–8 pages")
    d["pages"]=[]
    for p in pages:
        if not isinstance(p,dict):raise ValueError("Invalid page")
        page=blank_page(short(p.get("name"),22) or "Page")
        page["profile_app"]=p.get("profile_app") if app_id(p.get("profile_app")) else ""
        buttons=p.get("buttons")
        if not isinstance(buttons,list) or len(buttons)!=12:raise ValueError("Each page requires 12 buttons")
        for i,b in enumerate(buttons):
            if not isinstance(b,dict):raise ValueError("Invalid button")
            kind=choice(b.get("kind"),("none","url","app","hotkey","page","macro","steam","thingy_app","audio","app_audio","power"),"none")
            target=short(b.get("target"),512)
            if kind=="url" and not valid_url(target):raise ValueError(f"{page['name']}: button {i+1} requires an HTTP(S) URL")
            if kind=="hotkey" and not valid_hotkey(target):raise ValueError(f"{page['name']}: button {i+1} has an invalid shortcut")
            if kind=="app" and not re.fullmatch(r"[a-zA-Z0-9_-]{1,48}",target):raise ValueError("Choose a PC app ID")
            if kind=="steam" and not valid_steam_id(target):raise ValueError("Choose a Steam game")
            if kind=="thingy_app" and target not in THINGY_APPS:raise ValueError("Choose a Thingy app")
            if kind=="audio" and target not in AUDIO_TARGETS:raise ValueError("Choose a supported PC audio action")
            if kind=="app_audio" and not app_audio_target(target):raise ValueError("Choose an application audio action")
            if kind=="power" and target not in POWER_TARGETS:raise ValueError("Choose a supported power action")
            if kind=="page" and (not target.isdecimal() or not 0<=int(target)<len(pages)):raise ValueError("Invalid page link")
            steps=[]
            if kind=="macro":
                try:steps=validate_steps(b.get("steps"))
                except ValueError as e:raise ValueError(f"{page['name']}: button {i+1}: {e}") from e
                target=""
            page["buttons"][i]={"label":short(b.get("label"),28),"show_label":b.get("show_label",True) is not False,
                "kind":kind,"target":target,"color":color(b.get("color"),"#424242"),"icon":media(b.get("icon"),"icon"),"steam_art":media(b.get("steam_art"),"icon"),"icon_size":integer(b.get("icon_size"),25,100,100),"muted_icon":media(b.get("muted_icon"),"icon"),"muted_color":color(b.get("muted_color"),"#b4232f"),"active_when_running":b.get("active_when_running") is True,"active_icon":media(b.get("active_icon"),"icon"),"active_color":color(b.get("active_color"),"#20855d"),"shape":choice(b.get("shape"),("rounded","square","circle"),"rounded"),"text_size":b.get("text_size") if type(b.get("text_size")) is int and b["text_size"] in (15,17,20,24) else 17,"text_position":choice(b.get("text_position"),("auto","top","center","bottom"),"auto"),"icon_x":integer(b.get("icon_x"),0,100,50),"icon_y":integer(b.get("icon_y"),0,100,50),"steps":steps}
        d["pages"].append(page)
    d["dashboard"]=dashboard_config(raw.get("dashboard"))
    for k in ("clock","picture","weather"):
        if not isinstance(raw.get(k),dict):raise ValueError(f"Invalid {k} settings")
    c=raw["clock"];d["clock"]={"layout":choice(c.get("layout"),("plain","center","compact","split"),"plain"),
        "photo":media(c.get("photo"),"photo"),"dim":integer(c.get("dim"),0,80,30),"color":color(c.get("color")),
        "date":bool(c.get("date",True)),"hour":choice(c.get("hour"),("device","12","24"),"device"),"weather":bool(c.get("weather",False))}
    p=raw["picture"];photos=p.get("photos",[])
    if not isinstance(photos,list) or len(photos)>30:raise ValueError("Use up to 30 slideshow photos")
    d["picture"]={"photos":[x for v in photos if (x:=media(v,"photo"))],"seconds":integer(p.get("seconds"),5,300,15),"fit":choice(p.get("fit"),("cover","contain"),"cover")}
    w=raw["weather"];lat=coordinate(w.get("lat"),90);lon=coordinate(w.get("lon"),180)
    d["weather"]={"photo":media(w.get("photo"),"photo"),"dim":integer(w.get("dim"),0,80,45),"color":color(w.get("color")),
        "place":short(w.get("place"),64),"lat":lat if lon is not None else None,"lon":lon if lat is not None else None,"unit":choice(w.get("unit"),("C","F"),"C")}
    d["revision"]=secrets.token_hex(12)
    # Native renderer deliberately reads at most 256 KiB from disk.
    if len(json.dumps(d,ensure_ascii=False,separators=(",",":")).encode("utf-8"))>=240*1024:
        raise ValueError("Configuration is too large; shorten or remove some macro actions")
    return d

def rounded(im,size,r):
    im=ImageOps.fit(im,size,method=Image.Resampling.LANCZOS).convert("RGBA")
    mask=Image.new("L",size);ImageDraw.Draw(mask).rounded_rectangle((0,0,size[0]-1,size[1]-1),radius=r,fill=255)
    from PIL import ImageChops
    im.putalpha(ImageChops.multiply(im.getchannel("A"),mask));return im

def upload(raw,kind):
    if len(raw)>2_000_000:raise ValueError("Image too large")
    if kind not in ("photo","icon"):raise ValueError("Invalid image kind")
    # Decode and re-encode every input; no supplied path or untrusted SVG.
    with Image.open(io.BytesIO(raw)) as source:
        if source.format not in ("JPEG","PNG","WEBP") or source.width*source.height>20_000_000:raise ValueError("Choose a JPEG, PNG or WebP")
        source.load();im=ImageOps.exif_transpose(source).convert("RGBA" if kind=="icon" else "RGB")
        im.info.clear()
    key=hashlib.sha256(kind.encode()+raw).hexdigest()[:24]
    if len(list(MEDIA.glob("*-screen.png")))+len(list(MEDIA.glob("*-icon.png")))>=100 and not (MEDIA/(key+("-icon.png" if kind=="icon" else "-screen.png"))).exists():raise ValueError("Image library is full")
    if kind=="icon":
        rounded(im,(125,125),15).save(MEDIA/(key+"-icon.png"),optimize=True)
    else:
        im.thumbnail((1200,1200),Image.Resampling.LANCZOS)
        rounded(im,(760,460),24).save(MEDIA/(key+"-full.png"),optimize=True)
        rounded(im,(365,426),24).save(MEDIA/(key+"-split.png"),optimize=True)
        ImageOps.fit(im,(800,480),method=Image.Resampling.LANCZOS).save(MEDIA/(key+"-screen.png"),optimize=True)
        # Letterbox variant retains the whole picture.
        contain=ImageOps.contain(im,(800,480),method=Image.Resampling.LANCZOS)
        canvas=Image.new("RGB",(800,480),(0,0,0));canvas.paste(contain,((800-contain.width)//2,(480-contain.height)//2))
        canvas.save(MEDIA/(key+"-contain.png"),optimize=True)
    return key

STEAM_CDN={"shared.steamstatic.com","shared.fastly.steamstatic.com","shared.akamai.steamstatic.com","shared.cloudflare.steamstatic.com","cdn.fastly.steamstatic.com","store.fastly.steamstatic.com","cdn.cloudflare.steamstatic.com","cdn.akamai.steamstatic.com","steamcdn-a.akamaihd.net","cdn.steamstatic.com","store.akamai.steamstatic.com","store.cloudflare.steamstatic.com"}
def steam_asset_url(url,appid):
    try:
        p=urlparse(url)
        return p.scheme=="https" and p.hostname in STEAM_CDN and not p.username and not p.password and p.port in (None,443) and f"/apps/{appid}/" in p.path
    except (ValueError,TypeError):return False

class SteamRedirect(HTTPRedirectHandler):
    def __init__(self,appid):self.appid=appid
    def redirect_request(self,req,fp,code,msg,headers,newurl):
        if not steam_asset_url(newurl,self.appid):raise ValueError("Unexpected Steam artwork redirect")
        return super().redirect_request(req,fp,code,msg,headers,newurl)

def steam_fetch(url,appid,limit):
    with build_opener(SteamRedirect(appid)).open(Request(url,headers={"User-Agent":"Thingy/0.11"}),timeout=3) as resp:
        data=resp.read(limit+1)
        if len(data)>limit:raise ValueError("Steam artwork response too large")
        return data

def fetch_steam_art(appid):
    if not valid_steam_id(appid):raise ValueError("Invalid Steam game")
    # Portrait art crops naturally into a square tile. Newer titles may
    # use hashed paths; the Steam store's basic metadata supplies a header fallback.
    urls=[f"https://shared.steamstatic.com/store_item_assets/steam/apps/{appid}/library_600x900.jpg",
          f"https://cdn.cloudflare.steamstatic.com/steam/apps/{appid}/library_600x900.jpg"]
    for url in urls:
        try:
            raw=steam_fetch(url,appid,2_000_000)
            with Image.open(io.BytesIO(raw)) as im:
                if im.format in ("JPEG","PNG","WEBP") and im.width*im.height<=20_000_000:return raw
        except (OSError,ValueError,Image.DecompressionBombError):pass
    try:
        meta=json.loads(steam_fetch(f"https://store.steampowered.com/api/appdetails?appids={appid}&filters=basic",appid,256*1024))
        asset=meta[appid]["data"]["header_image"]
        if steam_asset_url(asset,appid):return steam_fetch(asset,appid,2_000_000)
    except (OSError,ValueError,KeyError,TypeError):pass
    raise ValueError("Steam artwork unavailable. You can upload or paste an image instead.")

def remote_json(url):
    with urlopen(url,timeout=8) as resp:
        data=resp.read(256*1024+1)
        if len(data)>256*1024:raise ValueError("Response too large")
        return json.loads(data)
def places(name):
    if len(name.strip())<2:return []
    data=remote_json("https://geocoding-api.open-meteo.com/v1/search?"+urlencode({"name":name[:100],"count":8,"language":"en","format":"json"}))
    return [{"name":", ".join(x for x in [r.get("name"),r.get("admin1"),r.get("country")] if x),"lat":r["latitude"],"lon":r["longitude"]} for r in data.get("results",[])[:8]]
def weather_worker():
    previous=None;next_at=0
    while True:
        w=read_json(CONFIG/"custom.json",defaults()).get("weather",{})
        key=(w.get("lat"),w.get("lon"))
        if key!=previous:previous=key;next_at=0
        if None not in key and time.monotonic()>=next_at:
            try:
                data=remote_json("https://api.open-meteo.com/v1/forecast?"+urlencode({"latitude":key[0],"longitude":key[1],"current":ENERGY_FIELDS,"timezone":"auto"}))
                cur=data["current"]
                report={k:cur[k] for k in ENERGY_FIELDS.split(",")}
                if not all(isinstance(v,(int,float)) and math.isfinite(v) for v in report.values()):raise ValueError("Invalid weather response")
                report.update(lat=key[0],lon=key[1],fetched=int(time.time()))
                write_json(CONFIG/"weather-cache.json",report);next_at=time.monotonic()+600
            except Exception:
                next_at=time.monotonic()+60
        time.sleep(2)

class Editor:
    def __init__(self):
        CONFIG.mkdir(parents=True,exist_ok=True);MEDIA.mkdir(exist_ok=True);ACTIONS.mkdir(exist_ok=True)
        self.lock=threading.RLock();self.pin=f"{secrets.randbelow(1000000):06d}"
        write_json(CONFIG/"editor-info.json",{"pin":self.pin,"port":PORT})
        self.sessions={};self.failures={};self.token=read_json(CONFIG/"pc-token.json",{}).get("token","")
        self.last_pc=0;self.audio_supported=False;self.audio={};self.advanced={};self.apps=[];self.last_status=0;self.picker_supported=False;self.picker=None;self.macro_supported=False;self.macro_busy=False;self.steam_supported=False;self.steam_games=[]
        self.art_gate=threading.BoundedSemaphore(1)
        self.spotify_gate=threading.Lock();self.spotify_pending={}
        for f in ACTIONS.glob("*.json"):f.unlink(missing_ok=True)
        write_json(CONFIG/"pc-status.json",{"last":0})
        if not (CONFIG/"custom.json").exists():write_json(CONFIG/"custom.json",defaults())
    def config(self):return read_json(CONFIG/"custom.json",defaults())
    def session_id(self,cookie):
        if not cookie:return ""
        for value in cookie.split(";"):
            k,_,v=value.strip().partition("=")
            if k=="thingy_session":return v if self.sessions.get(v,0)>time.monotonic() else ""
        return ""
    def session(self,cookie):return bool(self.session_id(cookie))
    def spotify_action(self,session,action,data=None):
        # A separate gate keeps OAuth network calls away from the editor/PC
        # action lock. Pending PKCE secrets stay in memory and are session-bound.
        if action=="status":return spotify_api.connection_status()
        with self.spotify_gate:
            now=time.monotonic()
            self.spotify_pending={k:v for k,v in self.spotify_pending.items()
                if v["deadline"]>now and self.sessions.get(k,0)>now}
            if action=="start":
                pending=spotify_api.authorization(data.get("client_id",""))
                self.spotify_pending[session]=pending
                return {"url":pending["url"],"expires_in":300}
            if action=="finish":
                pending=self.spotify_pending.get(session)
                if not pending:raise ValueError("Authorization expired or already used. Start again.")
                code=spotify_api.callback_code(pending,data.get("callback"))
                # Consume the attempt before exchanging; even a failed exchange
                # must never reuse the authorization code or PKCE state.
                self.spotify_pending.clear()
                spotify_api.exchange_authorization(pending,code)
                return spotify_api.connection_status()
            if action=="cancel":
                self.spotify_pending.pop(session,None);return {"ok":True}
            if action=="disconnect":
                self.spotify_pending.clear();spotify_api.disconnect()
                return {"linked":False,"client_id":""}
            if action=="check":
                result=spotify_api.api("/me/player")
                return {"ok":True,"device":short((result.get("device") or {}).get("name"),100) if isinstance(result,dict) else ""}
            raise ValueError("Invalid Spotify action")
    def login(self,ip,pin):
        now=time.monotonic()
        with self.lock:
            self.failures={k:[t for t in v if now-t<60] for k,v in self.failures.items() if any(now-t<60 for t in v)}
            attempts=self.failures.setdefault(ip,[])
            if len(attempts)>=5:raise PermissionError("Too many attempts. Wait one minute.")
            if not hmac.compare_digest(str(pin),self.pin):attempts.append(now);raise PermissionError("Incorrect PIN")
            self.sessions={k:v for k,v in self.sessions.items() if v>now}
            if len(self.sessions)>=32:self.sessions.pop(next(iter(self.sessions)))
            token=secrets.token_urlsafe(32);self.sessions[token]=now+12*3600;return token
    def pair(self):
        with self.lock:
            self.token=secrets.token_urlsafe(32);write_json(CONFIG/"pc-token.json",{"token":self.token});self.last_pc=0;self.audio_supported=False;self.audio={};self.advanced={};self.apps=[];self.picker_supported=False;self.picker=None;self.macro_supported=False;self.macro_busy=False;self.steam_supported=False;self.steam_games=[]
            write_json(CONFIG/"pc-status.json",{"last":0})
            for f in ACTIONS.glob("*.json"):f.unlink(missing_ok=True)
            return self.token
    def check_pc(self,auth):
        return bool(self.token) and hmac.compare_digest(auth,"Bearer "+self.token)
    def write_pc_status(self,force=False):
        if force or self.last_pc-self.last_status>=3:
            write_json(CONFIG/"pc-status.json",{"last":int(self.last_pc),"macro_supported":self.macro_supported,"macro_busy":self.macro_busy,"steam_supported":self.steam_supported,"steam_ids":[g["id"] for g in self.steam_games],"audio_supported":self.audio_supported,"audio":self.audio,"advanced":self.advanced})
            self.last_status=self.last_pc
    def take_actions(self,blocked=False):
        with self.lock:
            current=self.config();out=[]
            # No interleaving actions into a macro or desktop file picker.
            for f in sorted(ACTIONS.glob("*.json"))[:32]:
                a=read_json(f,{});f.unlink(missing_ok=True)
                if blocked:continue
                try:
                    if a.get("revision")!=current["revision"] or not 0<=time.time()-a["at"]<=4:continue
                    p,i=a["page"],a["button"]
                    if type(p) is not int or type(i) is not int or p<0 or i<0:continue
                    b=current["pages"][p]["buttons"][i]
                    if b["kind"]=="steam":
                        if self.steam_supported and any(g["id"]==b["target"] for g in self.steam_games):
                            out.append({"kind":"steam","target":b["target"],"label":b["label"]})
                    elif b["kind"]=="audio":
                        if self.audio_supported and AUDIO_TARGETS.get(b["target"]) in self.audio:
                            out.append({"kind":"audio","target":b["target"],"label":b["label"]})
                    elif b["kind"]=="app_audio":
                        if app_audio_target(b["target"]) and b["target"].split(":")[1] in self.advanced.get("app_audio",{}):
                            out.append({"kind":"app_audio","target":b["target"],"label":b["label"]})
                    elif b["kind"]=="power":
                        if self.advanced.get("power") is True and a.get("confirmed") is True and b["target"] in POWER_TARGETS:
                            out.append({"kind":"power","target":b["target"],"label":b["label"],"confirmed":True})
                    elif b["kind"] in ("url","app","hotkey"):
                        out.append({"kind":b["kind"],"target":b["target"],"label":b["label"]})
                    elif b["kind"]=="macro" and self.macro_supported:
                        steps=validate_steps(b.get("steps"))
                        known={g["id"] for g in self.steam_games}
                        if any(s["kind"]=="steam" and (not self.steam_supported or s["target"] not in known) for s in steps):continue
                        out.append({"kind":"macro","label":b["label"],"steps":steps})
                        blocked=True;self.macro_busy=True;self.write_pc_status(True)
                except (KeyError,IndexError,TypeError,ValueError):continue
            return out
    def picker_status(self):
        if self.picker and self.picker["state"] in ("requested","opening") and time.monotonic()>self.picker["until"]:
            self.picker["state"]="expired"
        return {k:v for k,v in self.picker.items() if k!="until"} if self.picker else None
    def request_picker(self):
        with self.lock:
            if time.time()-self.last_pc>=8:raise ValueError("Connect the Windows companion first.")
            if not self.picker_supported:raise ValueError("Update and restart the Windows companion to browse PC files.")
            if self.macro_busy:raise ValueError("Wait for the current macro to finish.")
            self.picker_status()
            if self.picker and self.picker["state"] in ("requested","opening"):
                raise ValueError("A Windows file picker is already open.")
            self.picker={"id":secrets.token_hex(16),"state":"requested","until":time.monotonic()+180}
            return self.picker_status()
    def steam_art(self,appid):
        if not valid_steam_id(appid):raise ValueError("Invalid Steam game")
        with self.lock:
            if not any(g["id"]==appid for g in self.steam_games):raise ValueError("Choose a Steam game from the connected PC")
            cache=read_json(CONFIG/"steam-art.json",{})
            if not isinstance(cache,dict):cache={}
            key=media(cache.get(appid),"icon")
            if key:return key
        if not self.art_gate.acquire(blocking=False):raise ValueError("Another Steam image is loading. Try again.")
        try:
            raw=fetch_steam_art(appid)
            with self.lock:
                key=upload(raw,"icon")
                cache=read_json(CONFIG/"steam-art.json",{})
                if not isinstance(cache,dict):cache={}
                cache[appid]=key;write_json(CONFIG/"steam-art.json",dict(list(cache.items())[-1000:]))
                return key
        finally:self.art_gate.release()
    def poll(self,apps,auth,picker_supported=False,picker_result=None,macro_supported=False,macro_busy=False,wait_ms=2000,picker_protocol=1,steam_supported=False,steam_games=None,audio_supported=False,audio=None,advanced=None):
        # The only remotely requested UI is a standard file picker. A user on the
        # PC must explicitly select an executable; paths are never sent to the Pi.
        # Playback and shortcut actions still originate only on the touchscreen.
        until=time.monotonic()+integer(wait_ms,0,2000,2000)/1000
        games=steam_catalog(steam_games) if steam_supported is True else []
        audio_info=audio_snapshot(audio) if audio_supported is True else {}
        while True:
            with self.lock:
                if not self.check_pc(auth):raise PermissionError("Pair again")
                self.apps=[{"id":a["id"],"name":short(a.get("name"),70)} for a in apps[:100] if isinstance(a,dict) and isinstance(a.get("id"),str) and re.fullmatch(r"[a-zA-Z0-9_-]{1,48}",a["id"])]
                self.picker_supported=picker_supported is True
                previous=(self.macro_supported,self.macro_busy,self.steam_supported,self.steam_games,self.audio_supported,self.audio,self.advanced)
                self.macro_supported=macro_supported is True
                self.macro_busy=self.macro_supported and macro_busy is True
                self.steam_supported=steam_supported is True;self.steam_games=games
                self.audio_supported=audio_supported is True;self.audio=audio_info;self.advanced=advanced_snapshot(advanced,self.apps)
                self.last_pc=time.time()
                self.write_pc_status(previous!=(self.macro_supported,self.macro_busy,self.steam_supported,self.steam_games,self.audio_supported,self.audio,self.advanced))
                self.picker_status()
                was_picking=self.picker and self.picker["state"] in ("requested","opening")
                if self.picker and self.picker["state"]=="opening" and isinstance(picker_result,dict) and picker_result.get("id")==self.picker["id"]:
                    app_id=picker_result.get("app_id")
                    app=next((a for a in self.apps if a["id"]==app_id),None)
                    if picker_result.get("state")=="selected" and app:
                        self.picker.update(state="selected",app_id=app["id"],name=app["name"])
                    elif picker_result.get("state")=="failed" or picker_result.get("state")=="selected":
                        self.picker["state"]="failed"
                    else:
                        self.picker["state"]="cancelled"
                    picker_result=None
                # Discard any taps while the user is in the desktop file chooser.
                picker_active=self.picker and self.picker["state"] in ("requested","opening")
                actions=self.take_actions(blocked=bool(picker_active or was_picking or self.macro_busy or previous[1]))
                if self.picker_supported and self.picker and (self.picker["state"]=="requested" or (picker_protocol==2 and self.picker["state"]=="opening")):
                    self.picker["state"]="opening"
                    return {"actions":[],"picker":{"id":self.picker["id"]}}
            if actions or time.monotonic()>=until:return {"actions":actions}
            time.sleep(.10)
    def status(self):
        with self.lock:
            return {"pc":time.time()-self.last_pc<8,"apps":self.apps,
                    "picker_supported":self.picker_supported,"picker":self.picker_status(),
                    "macro_supported":self.macro_supported,"macro_busy":self.macro_busy,"steam_supported":self.steam_supported,"steam_games":self.steam_games,
                    "audio_supported":time.time()-self.last_pc<8 and self.audio_supported,"audio":self.audio if time.time()-self.last_pc<8 else {},"advanced":self.advanced if time.time()-self.last_pc<8 else {},"companion_version":COMPANION_VERSION}

class BoundedHTTPServer(http.server.ThreadingHTTPServer):
    daemon_threads=True
    slots=threading.BoundedSemaphore(12)
    def process_request(self,request,address):
        if not self.slots.acquire(blocking=False):self.shutdown_request(request);return
        try:super().process_request(request,address)
        except Exception:self.slots.release();raise
    def process_request_thread(self,request,address):
        try:super().process_request_thread(request,address)
        finally:self.slots.release()

class Handler(http.server.BaseHTTPRequestHandler):
    server_version="Thingy"
    def setup(self):super().setup();self.connection.settimeout(8)
    def log_message(self,*_):pass
    def send(self,status,data,mime="application/json",cookie=None):
        data=json.dumps(data,ensure_ascii=False).encode() if mime=="application/json" else data
        self.send_response(status);self.send_header("Content-Type",mime);self.send_header("Content-Length",str(len(data)))
        self.send_header("Cache-Control","no-store");self.send_header("X-Content-Type-Options","nosniff")
        self.send_header("X-Frame-Options","DENY");self.send_header("Referrer-Policy","no-referrer")
        self.send_header("Content-Security-Policy","default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' blob: data:; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'")
        if cookie:self.send_header("Set-Cookie",f"thingy_session={cookie}; HttpOnly; SameSite=Strict; Path=/; Max-Age=43200")
        self.end_headers();self.wfile.write(data)
    def safe_host(self):
        host=self.headers.get("Host","").split(":")[0].lower()
        try:
            a=ipaddress.ip_address(host);return a.is_private or a.is_loopback
        except ValueError:
            name=socket.gethostname().lower().split(".")[0]
            return host in ("localhost",name,name+".local","thingy","thingy.local")
    def check(self,auth=True,post=False):
        if not ipaddress.ip_address(self.client_address[0]).is_private or not self.safe_host():raise PermissionError("Local network only")
        if post and self.headers.get("Origin") and self.headers["Origin"]!="http://"+self.headers["Host"]:raise PermissionError("Invalid origin")
        if auth and not self.server.editor.session(self.headers.get("Cookie","")):raise PermissionError("Enter PIN")
    def body(self):
        n=int(self.headers.get("Content-Length","0"))
        if not 0<n<=MAX_BODY or self.headers.get("Content-Type","").split(";")[0]!="application/json":raise ValueError("Invalid JSON request")
        return json.loads(self.rfile.read(n))
    def handle_api(self,method):
        url=urlparse(self.path);p=url.path;e=self.server.editor
        self.check(auth=False,post=method=="POST")
        if method=="GET" and p in ("/","/editor.js","/input-tools.js","/editor.css","/poppins.ttf"):
            files={"/":(ROOT/"tools/editor/index.html","text/html; charset=utf-8"),"/editor.js":(ROOT/"tools/editor/editor.js","text/javascript"),"/input-tools.js":(ROOT/"tools/editor/input-tools.js","text/javascript"),"/editor.css":(ROOT/"tools/editor/editor.css","text/css"),"/poppins.ttf":(ROOT/"assets/fonts/Poppins-Bold.ttf","font/ttf"),"/figma-photo.png":(ROOT/"assets/custom/figma-photo.png","image/png")}
            f,m=files[p];return self.send(200,f.read_bytes(),m)
        if method=="POST" and p=="/api/login":
            token=e.login(self.client_address[0],self.body().get("pin",""));return self.send(200,{"ok":True},cookie=token)
        if method=="POST" and p=="/api/pc":
            auth=self.headers.get("Authorization","")
            if not e.check_pc(auth):raise PermissionError("Pair again")
            data=self.body();return self.send(200,e.poll(data.get("apps",[]) if isinstance(data.get("apps"),list) else [],auth,data.get("picker_supported"),data.get("picker_result"),data.get("macro_supported"),data.get("macro_busy"),data.get("wait_ms",2000),data.get("picker_protocol",1),data.get("steam_supported"),data.get("steam_games"),data.get("audio_supported"),data.get("audio"),data.get("advanced")))
        self.check()
        if method=="GET" and p.startswith("/icons/") and p.endswith(".png") and p[7:-4] in ICON_NAMES:return self.send(200,(ROOT/"assets/custom/icons"/(p[7:-4]+".png")).read_bytes(),"image/png")
        if method=="GET" and re.fullmatch(r"/figma-(photo|screen|full|split|contain)\.png",p):return self.send(200,(ROOT/"assets/custom"/Path(p).name).read_bytes(),"image/png")
        if method=="GET" and p=="/pc/Thingy-Windows-Companion.zip":return self.send(200,(ROOT/"pc/Thingy-Windows-Companion.zip").read_bytes(),"application/zip")
        if method=="GET" and p=="/api/spotify/status":
            return self.send(200,e.spotify_action(e.session_id(self.headers.get("Cookie","")),"status"))
        if method=="POST" and p in ("/api/spotify/start","/api/spotify/finish","/api/spotify/cancel","/api/spotify/disconnect","/api/spotify/check"):
            data=self.body()
            if not isinstance(data,dict):raise ValueError("Invalid Spotify request")
            return self.send(200,e.spotify_action(e.session_id(self.headers.get("Cookie","")),p.rsplit("/",1)[1],data))
        if method=="GET" and p=="/api/config":return self.send(200,e.config())
        if method=="GET" and p=="/api/status":return self.send(200,e.status())
        if method=="GET" and p=="/api/places":return self.send(200,places(parse_qs(url.query).get("q",[""])[0]))
        if method=="GET" and re.fullmatch(r"/media/[0-9a-f]{24}-(screen|icon|full|split|contain)\.png",p):return self.send(200,(MEDIA/Path(p).name).read_bytes(),"image/png")
        if method=="POST" and p=="/api/config":
            with e.lock:
                data=self.body();current=e.config()
                if data.get("revision")!=current.get("revision"):return self.send(409,{"error":"Configuration changed. Reload the editor."})
                config=validate(data);write_json(CONFIG/"custom.json",config)
            return self.send(200,config)
        if method=="POST" and p=="/api/upload":
            data=self.body()
            with e.lock:key=upload(base64.b64decode(data.get("data",""),validate=True),data.get("kind","photo"))
            return self.send(200,{"id":key})
        if method=="POST" and p=="/api/steam-art":
            return self.send(200,{"id":e.steam_art(self.body().get("appid"))})
        if method=="POST" and p=="/api/pick-app":
            self.body();return self.send(200,e.request_picker())
        if method=="POST" and p=="/api/pair":
            self.body();return self.send(200,{"token":e.pair()})
        return self.send(404,{"error":"Not found"})
    def request_api(self,method):
        try:self.handle_api(method)
        except spotify_api.ApiError as err:self.send(400,{"error":err.message})
        except PermissionError as err:self.send(403,{"error":str(err)})
        except (ValueError,TypeError,KeyError,Image.DecompressionBombError) as err:self.send(400,{"error":str(err)[:160]})
        except (FileNotFoundError,):self.send(404,{"error":"Not found"})
        except (BrokenPipeError,ConnectionResetError,TimeoutError):pass
        except Exception as err:
            print("Editor request failed:",type(err).__name__,flush=True)
            self.send(503,{"error":"Request failed. Check connection or image."})
    def do_GET(self):self.request_api("GET")
    def do_POST(self):self.request_api("POST")

if __name__=="__main__":
    os.umask(0o077)
    server=BoundedHTTPServer(("0.0.0.0",PORT),Handler)
    server.daemon_threads=True;server.editor=Editor()
    threading.Thread(target=weather_worker,daemon=True).start()
    print(f"Thingy local editor listening on port {PORT}",flush=True)
    server.serve_forever()

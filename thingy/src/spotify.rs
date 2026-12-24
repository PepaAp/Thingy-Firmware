//! Spotify Connect IPC. The SDL thread does no HTTP or JSON parsing.
use base64::{engine::general_purpose::STANDARD,Engine};
use serde_json::{json,Value};
use std::{collections::VecDeque,io::Write,path::PathBuf,process::{Command as Process,Stdio},sync::mpsc,time::{Duration,Instant},thread};
use crate::state::{Screen,State,RECENT_TOP,RECENT_BOTTOM,RECENT_PITCH};
use sdl2::{image::ImageRWops,pixels::{Color,PixelFormatEnum},rect::Rect,rwops::RWops,surface::Surface};

#[derive(Clone,Debug)]
pub struct Track {pub key:String,pub title:String,pub artist:String,pub duration_ms:u64,pub uri:String,pub position:Option<u32>,pub thumb:String,art:String}
impl Track{
    pub(crate) fn parse(v:&Value)->Option<Self>{
        if v.is_null(){return None;}
        Some(Self{key:string(v,"key"),title:string(v,"title"),artist:string(v,"artist"),
             duration_ms:v["duration_ms"].as_u64().unwrap_or(0).min(86_400_000),uri:string(v,"uri"),position:v["position"].as_u64().map(|n|n.min(1_000_000) as u32),art:string(v,"art"),thumb:v["thumb"].as_str().unwrap_or("").chars().filter(|c|!c.is_control()).take(2048).collect()})
    }
}
fn string(v:&Value,k:&str)->String{v[k].as_str().unwrap_or("").chars().filter(|c|!c.is_control()).take(300).collect()}
#[derive(Clone,Debug,PartialEq)]
pub enum Control{Play,Pause,Next,Previous,Seek(u64),Volume(u8),PlayTrack(String),PlayTracks(Vec<String>),PlayPlaylist(String,Option<u32>)}
impl Control{
    fn request(&self,device:&str)->Value{
        let mut v=match self{
            Self::Play=>json!({"op":"play"}),Self::Pause=>json!({"op":"pause"}),
            Self::Next=>json!({"op":"next"}),Self::Previous=>json!({"op":"previous"}),
            Self::Seek(n)=>json!({"op":"seek","value":n}),Self::Volume(n)=>json!({"op":"volume","value":n}),
            Self::PlayTrack(uri)=>json!({"op":"track","uri":uri}),
            Self::PlayTracks(uris)=>json!({"op":"tracks","uris":uris}),
            Self::PlayPlaylist(uri,position)=>json!({"op":"playlist","uri":uri,"position":position})
        };
        v["device_id"]=json!(device);v
    }
    fn replaces(&self,other:&Self)->bool{matches!((self,other),
        (Self::Play|Self::Pause,Self::Play|Self::Pause)|(Self::Seek(_),Self::Seek(_))|(Self::Volume(_),Self::Volume(_)))}
}
#[derive(Clone,Debug,Default)]
struct Disallows{pause:bool,play:bool,next:bool,previous:bool,seek:bool}
impl Disallows{
    fn parse(v:&Value)->Self{Self{pause:v["pausing"].as_bool().unwrap_or(false),play:v["resuming"].as_bool().unwrap_or(false),
        next:v["skipping_next"].as_bool().unwrap_or(false),previous:v["skipping_prev"].as_bool().unwrap_or(false),seek:v["seeking"].as_bool().unwrap_or(false)}}
    fn blocks(&self,c:&Control)->bool{match c{Control::Play=>self.play,Control::Pause=>self.pause,Control::Next=>self.next,
        Control::Previous=>self.previous,Control::Seek(_)=>self.seek,_=>false}}
}
#[derive(Clone,Debug,Default)]
struct Values{playing:bool,progress:f64,volume:Option<u8>}
impl Values{
    fn apply(&mut self,c:&Control){match c{Control::Play=>self.playing=true,Control::Pause=>self.playing=false,
        Control::Seek(n)=>self.progress=*n as f64/1000.,Control::Volume(n)=>self.volume=Some(*n),
        _=>{}}}
    fn advance(&mut self,dt:Duration,duration:f64){if self.playing{self.progress=(self.progress+dt.as_secs_f64()).min(duration);}}
}
// Each expectation has its own expiry. An accepted mutation can take a moment
// to appear in GET /me/player. Never display a stale snapshot as a newer intent.
#[derive(Clone,Debug,Default)]
struct Expected{
    playing:Option<(bool,Instant)>,seek:Option<(f64,Instant)>,volume:Option<(u8,Instant)>,track:Option<(String,Instant)>,
}
impl Expected{
    fn accept(&mut self,c:&Control,m:&Model,now:Instant){
        let until=now+Duration::from_secs(3);
        match c{
            Control::Play=>self.playing=Some((true,until)),Control::Pause=>self.playing=Some((false,until)),
            Control::Seek(n)=>self.seek=Some((*n as f64/1000.,until)),
            Control::Volume(n)=>self.volume=Some((*n,until)),
            Control::Next|Control::Previous|Control::PlayTrack(_)|Control::PlayTracks(_)|Control::PlayPlaylist(_,_)=>{self.seek=None;self.track=Some((m.key().to_owned(),until));}
        }
    }
    fn reconcile(&mut self,actual:&Values,key:&str,now:Instant)->bool{
        if self.playing.is_some_and(|(v,t)|v==actual.playing||now>=t){self.playing=None;}
        if self.volume.is_some_and(|(v,t)|Some(v)==actual.volume||now>=t){self.volume=None;}
        if self.seek.is_some_and(|(v,t)|(v-actual.progress).abs()<2.5||now>=t){self.seek=None;}
        if self.track.as_ref().is_some_and(|(v,t)|v.as_str()!=key||now>=*t){self.track=None;}
        self.playing.is_some()||self.seek.is_some()||self.volume.is_some()||self.track.is_some()
    }
    fn overlay(&self,v:&mut Values,previous_progress:f64){
        if let Some((x,_))=self.playing{v.playing=x;}
        if let Some((_,_))=self.seek{v.progress=previous_progress;}
        if let Some((x,_))=self.volume{v.volume=Some(x);}
    }
}
// One bounded page per library view. Requests carry their identity so delayed
// replies cannot populate a different playlist or page.
pub const PAGE_SIZE:usize=20;
#[derive(Clone,Debug,PartialEq,Eq)]
pub struct PageRequest{pub screen:Screen,pub offset:u32,pub playlist:String}
impl PageRequest{
    fn json(&self)->Value{
        let op=match self.screen{Screen::Liked=>"liked",Screen::Playlists=>"playlists",Screen::PlaylistTracks=>"playlist_items",_=>"invalid"};
        json!({"op":op,"offset":self.offset,"playlist":self.playlist})
    }
}
#[derive(Clone,Debug,Default)]
pub struct Page{
    pub request:Option<PageRequest>,pub items:Vec<Track>,pub next:Option<u32>,pub prev:Option<u32>,pub status:String,
}
struct PageData{items:Vec<Track>,next:Option<u32>,prev:Option<u32>}
#[derive(Clone,Debug)]
pub struct Model{
    pub live:bool,pub ready:bool,pub status:String,pub device:String,pub track:Option<Track>,
    pub recent:Vec<Track>,pub playing:bool,pub progress:f64,pub volume:Option<u8>,
    pub pending:VecDeque<Control>,
    pub liked:Page,pub playlists:Page,pub playlist_tracks:Page,pub playlist_title:String,pub playlist_uri:String,
    pending_page:Option<PageRequest>,
    pub liked_state:Option<bool>,pub like_writable:bool,pub like_checked:bool,pub like_busy:bool,
    pending_like:Option<(String,bool)>,
    device_id:String,restricted:bool,disallows:Disallows,blocked:bool,
    confirmed:Values,preview_seek:Option<f64>,preview_volume:Option<u8>,
}
impl Default for Model{
    fn default()->Self{Self{live:false,ready:false,status:String::new(),device:String::new(),
        track:None,recent:Vec::new(),playing:false,progress:0.,volume:None,pending:VecDeque::new(),
        liked:Page::default(),playlists:Page::default(),playlist_tracks:Page::default(),playlist_title:String::new(),playlist_uri:String::new(),pending_page:None,
        liked_state:None,like_writable:false,like_checked:false,like_busy:false,pending_like:None,
        device_id:String::new(),restricted:false,disallows:Disallows::default(),blocked:false,
        confirmed:Values::default(),preview_seek:None,preview_volume:None}}
}
impl Model{
    pub fn page(&self,screen:Screen)->Option<&Page>{
        match screen{Screen::Liked=>Some(&self.liked),Screen::Playlists=>Some(&self.playlists),Screen::PlaylistTracks=>Some(&self.playlist_tracks),_=>None}
    }
    fn page_mut(&mut self,screen:Screen)->Option<&mut Page>{
        match screen{Screen::Liked=>Some(&mut self.liked),Screen::Playlists=>Some(&mut self.playlists),Screen::PlaylistTracks=>Some(&mut self.playlist_tracks),_=>None}
    }
    pub fn open_page(&mut self,screen:Screen,offset:u32){
        let playlist=if screen==Screen::PlaylistTracks{self.playlist_uri.strip_prefix("spotify:playlist:").unwrap_or("").to_owned()}else{String::new()};
        let req=PageRequest{screen,offset,playlist};
        if let Some(p)=self.page_mut(screen){
            *p=Page{request:Some(req.clone()),status:"Loading...".into(),..Page::default()};
            self.pending_page=Some(req);
        }
    }
    fn finish_page(&mut self,req:&PageRequest,result:Result<PageData,String>){
        if let Some(p)=self.page_mut(req.screen){
            if p.request.as_ref()!=Some(req){return;}
            match result{
                Ok(v)=>{p.items=v.items;p.next=v.next;p.prev=v.prev;p.status=if p.items.is_empty(){"No items".into()}else{String::new()};}
                Err(message)=>{p.status=message;p.prev=if req.offset>0{Some(req.offset.saturating_sub(PAGE_SIZE as u32))}else{None};}
            }
        }
    }
    pub fn duration(&self)->f64{self.track.as_ref().map(|t|t.duration_ms as f64/1000.).unwrap_or(0.)}
    fn key(&self)->&str{self.track.as_ref().map(|t|t.key.as_str()).unwrap_or("")}
    pub fn like_uri(&self)->Option<&str>{
        let uri=self.track.as_ref()?.uri.as_str();
        let id=uri.strip_prefix("spotify:track:")?;
        if id.is_empty()||id.len()>64||!id.bytes().all(|b|b.is_ascii_alphanumeric()){None}else{Some(uri)}
    }
    fn reset_like(&mut self){
        self.liked_state=None;self.like_writable=false;self.like_checked=false;self.like_busy=false;self.pending_like=None;
    }
    pub fn toggle_like(&mut self){
        if !self.live||!self.ready||self.blocked||self.like_busy{return;}
        let Some(uri)=self.like_uri().map(str::to_owned) else{self.status="No song to like".into();return;};
        if !self.like_checked{self.status="Checking Liked Songs...".into();return;}
        if !self.like_writable{self.status="Reconnect Spotify in Studio".into();return;}
        if let Some(liked)=self.liked_state{
            self.pending_like=Some((uri,!liked));self.like_busy=true;self.status.clear();
        }else{self.status="Cannot check Liked Songs".into();}
    }
    fn finish_like(&mut self,uri:&str,liked:Option<bool>,can_modify:bool){
        if self.like_uri()!=Some(uri){return;}
        self.liked_state=liked;self.like_writable=can_modify;self.like_checked=true;self.like_busy=false;
    }
    pub fn display_progress(&self)->f64{self.preview_seek.unwrap_or(self.progress)}
    pub fn display_volume(&self)->Option<u8>{self.preview_volume.or(self.volume)}
    pub fn clear_preview(&mut self)->bool{self.preview_seek.take().is_some()|self.preview_volume.take().is_some()}
    pub fn preview(&mut self,c:Control,commit:bool){
        if commit{self.clear_preview();self.request(c);return;}
        match c{Control::Seek(n) if self.duration()>0.=>self.preview_seek=Some(n as f64/1000.),
            Control::Volume(n) if self.volume.is_some()=>self.preview_volume=Some(n),_=>{}}
    }
    fn set_values(&mut self,v:Values){self.playing=v.playing;self.progress=v.progress.min(self.duration());self.volume=v.volume;}
    fn optimistic(&mut self,c:&Control){
        let mut v=Values{playing:self.playing,progress:self.progress,volume:self.volume};v.apply(c);self.set_values(v);
    }
    pub fn request(&mut self,c:Control){
        if self.blocked{return;}
        if !self.ready{return;}
        if self.device.is_empty(){self.status="Open Spotify on your phone or PC".into();return;}
        if self.restricted{self.status="Spotify device does not allow remote control".into();return;}
        if matches!(c,Control::Volume(_))&&self.volume.is_none(){self.status="Device does not support remote volume".into();return;}
        if matches!(c,Control::Seek(_))&&self.duration()<=0.{return;}
        // Do not reject a rapid reverse play/pause based on the old snapshot.
        let play_pause=matches!(c,Control::Play|Control::Pause);
        if !play_pause&&self.disallows.blocks(&c){self.status="Action unavailable on current playback".into();return;}
        if self.pending.back().is_some_and(|old|c.replaces(old)){self.pending.pop_back();}
        if self.pending.len()>=8{return;}
        self.optimistic(&c);
        self.status.clear();
        self.pending.push_back(c);
    }
    pub fn toggle(&mut self){let c=if self.playing{Control::Pause}else{Control::Play};self.request(c);}
    pub fn tick(&mut self,dt:Duration)->bool{
        if !self.live{return false;}
        let duration=self.duration();
        self.confirmed.advance(dt,duration);
        if !self.playing{return false;}
        let old=self.progress;
        self.progress=(self.progress+dt.as_secs_f64()).min(duration);
        // Keep 1-second labels and a smoothly advancing bar at the 5 FPS idle heartbeat.
        old as u64!=self.progress as u64
    }
}
pub struct Visuals{pub key:String,pub cover:Option<Vec<u8>>}
struct Snapshot{track:Option<Track>,device:String,device_id:String,restricted:bool,disallows:Disallows,values:Values}
enum Reply{Snapshot(Snapshot),Recent(Vec<Track>),Page(PageData),Command,LikeState{uri:String,liked:Option<bool>,can_modify:bool},Artwork(Visuals),Error{status:String,message:String,retry:u64}}
#[derive(Clone,Copy,PartialEq,Eq)]
enum Kind{Snapshot,Recent,Page,Command,LikeState,SetLiked,Artwork}
struct Job{kind:Kind,request:Value}
struct Done{kind:Kind,reply:Reply}
fn error(message:&str)->Reply{Reply::Error{status:"network".into(),message:message.into(),retry:20}}
fn decode_image(v:&Value,key:&str)->Option<Vec<u8>>{
    let s=v[key].as_str()?;
    if s.len()>1_400_000{return None;}
    STANDARD.decode(s).ok().filter(|data|data.len()<=1_048_576)
}
fn parse_reply(v:Value)->Reply{
    if v["ok"].as_bool()!=Some(true){return Reply::Error{
        status:string(&v,"status"),message:string(&v,"message"),retry:v["retry"].as_u64().unwrap_or(20),
    };}
    match v["kind"].as_str(){
        Some("snapshot")=>Reply::Snapshot(Snapshot{track:Track::parse(&v["track"]),device:string(&v,"device"),
            device_id:string(&v,"device_id"),restricted:v["restricted"].as_bool().unwrap_or(false),disallows:Disallows::parse(&v["disallows"]),
            values:Values{playing:v["playing"].as_bool().unwrap_or(false),progress:v["progress_ms"].as_u64().unwrap_or(0) as f64/1000.,
                volume:v["volume"].as_u64().map(|n|n.min(100) as u8)}}),
        Some("recent")=>Reply::Recent(v["tracks"].as_array().into_iter().flatten().take(12).filter_map(Track::parse).collect()),
        Some("page")=>Reply::Page(PageData{
            items:v["items"].as_array().into_iter().flatten().take(PAGE_SIZE).filter_map(Track::parse).collect(),
            next:v["next_offset"].as_u64().map(|n|n.min(1_000_000) as u32),
            prev:v["prev_offset"].as_u64().map(|n|n.min(1_000_000) as u32)}),
        Some("command")=>Reply::Command,
        Some("like_state")=>Reply::LikeState{uri:string(&v,"uri"),liked:v["liked"].as_bool(),can_modify:v["can_modify"].as_bool().unwrap_or(false)},
        Some("artwork")=>Reply::Artwork(Visuals{key:string(&v,"key"),cover:decode_image(&v,"cover")}),
        _=>error("Invalid Spotify helper response"),
    }
}
fn run_job(helper:&PathBuf,job:Value)->Reply{
    let mut child=match Process::new("python3").arg(helper).arg("request").stdin(Stdio::piped())
        .stdout(Stdio::piped()).stderr(Stdio::null()).spawn(){
            Ok(c)=>c,Err(_)=>return error("Spotify helper unavailable"),
        };
    let written=if let Some(mut input)=child.stdin.take(){writeln!(input,"{job}").is_ok()}else{false};
    if !written{let _=child.kill();let _=child.wait();return error("Spotify helper unavailable");}
    match child.wait_with_output(){
        Ok(v) if v.status.success()&&v.stdout.len()<3_000_000=>
            serde_json::from_slice(&v.stdout).map(parse_reply).unwrap_or_else(|_|error("Invalid Spotify helper response")),
        _=>error("Spotify helper unavailable"),
    }
}
fn worker(helper:PathBuf)->(mpsc::Sender<Job>,mpsc::Receiver<Done>){
    let (tx,requests)=mpsc::channel::<Job>();
    let (results,rx)=mpsc::channel::<Done>();
    thread::spawn(move||while let Ok(job)=requests.recv(){
        let reply=run_job(&helper,job.request);
        if results.send(Done{kind:job.kind,reply}).is_err(){break;}
    });(tx,rx)
}

// A separate, serial thumbnail worker never holds up the playback/API
// queue or the now-playing artwork worker. Only 56x56 RGBA buffers reach SDL.
pub const THUMB_SIZE:u32=56;
pub struct Thumbnail{pub key:String,pub pixels:Option<Vec<u8>>}
fn resize_thumbnail(bytes:&[u8])->Option<Vec<u8>>{
    let rw=RWops::from_bytes(bytes).ok()?;
    let src=rw.load().ok()?;
    let (w,h)=(src.width(),src.height());
    if w==0||h==0||w>4096||h>4096{return None;}
    let src=src.convert_format(PixelFormatEnum::RGBA32).ok()?;
    let mut dst=Surface::new(THUMB_SIZE,THUMB_SIZE,PixelFormatEnum::RGBA32).ok()?;
    dst.fill_rect(None,Color::RGB(39,42,45)).ok()?;
    let scale=(THUMB_SIZE as f64/w as f64).min(THUMB_SIZE as f64/h as f64);
    let dw=(w as f64*scale).round().max(1.) as u32;
    let dh=(h as f64*scale).round().max(1.) as u32;
    let r=Rect::new((THUMB_SIZE-dw) as i32/2,(THUMB_SIZE-dh) as i32/2,dw,dh);
    src.blit_scaled(None,&mut dst,r).ok()?;
    let pitch=dst.pitch() as usize;
    let row=THUMB_SIZE as usize*4;
    Some(dst.with_lock(|data|{
        let mut pixels=Vec::with_capacity(row*THUMB_SIZE as usize);
        for y in 0..THUMB_SIZE as usize{pixels.extend_from_slice(&data[y*pitch..y*pitch+row]);}
        pixels
    }))
}
pub fn visible_thumbnails(s:&State)->Vec<String>{
    if !s.screen.is_list(){return Vec::new();}
    let rows=s.spotify.page(s.screen).map(|p|p.items.as_slice()).unwrap_or(s.spotify.recent.as_slice());
    let mut wanted=Vec::new();
    for (i,t) in rows.iter().enumerate(){
        let y=104+i as i32*RECENT_PITCH-s.recent_scroll;
        if y>=RECENT_BOTTOM||y+67<=RECENT_TOP||t.thumb.is_empty(){continue;}
        if !wanted.contains(&t.thumb){wanted.push(t.thumb.clone());}
    }
    wanted
}
struct ThumbLoader{
    tx:mpsc::Sender<String>,rx:mpsc::Receiver<Thumbnail>,busy:bool,failed:VecDeque<(String,Instant)>,stopped:bool,
}
impl ThumbLoader{
    fn new(helper:PathBuf)->Self{
        let (tx,requests)=mpsc::channel::<String>();
        let (results,rx)=mpsc::channel::<Thumbnail>();
        thread::spawn(move||while let Ok(url)=requests.recv(){
            let pixels=match run_job(&helper,json!({"op":"artwork","key":"thumbnail","url":url})){
                Reply::Artwork(a)=>a.cover.as_deref().and_then(resize_thumbnail),_=>None,
            };
            if results.send(Thumbnail{key:url,pixels}).is_err(){break;}
        });
        Self{tx,rx,busy:false,failed:VecDeque::new(),stopped:false}
    }
    fn defer(&mut self,key:String,now:Instant){
        self.failed.retain(|(existing,until)|existing!=&key&&*until>now);
        if self.failed.len()>=32{self.failed.pop_front();}
        self.failed.push_back((key,now+Duration::from_secs(30)));
    }
    fn tick(&mut self,wanted:&[String],now:Instant)->Option<Thumbnail>{
        match self.rx.try_recv(){
            Ok(reply)=>{
                self.busy=false;
                if reply.pixels.is_some(){return Some(reply);}
                self.defer(reply.key,now);
            }
            Err(mpsc::TryRecvError::Disconnected)=>{self.stopped=true;return None;}
            Err(mpsc::TryRecvError::Empty)=>{}
        }
        if !self.busy&&!self.stopped{
            self.failed.retain(|(_,until)|*until>now);
            if let Some(key)=wanted.iter().find(|k|!self.failed.iter().any(|(f,_)|f==*k)){
                self.busy=self.tx.send(key.clone()).is_ok();
                if !self.busy{self.stopped=true;}
            }
        }
        None
    }
}

pub struct Bridge{
    tx:mpsc::Sender<Job>,rx:mpsc::Receiver<Done>,busy:bool,inflight:Option<Control>,
    art_tx:mpsc::Sender<Job>,art_rx:mpsc::Receiver<Done>,art_busy:bool,art_key:String,art_retry:Instant,
    last_screen:Option<Screen>,next_poll:Instant,next_like_poll:Instant,inflight_like:Option<String>,backoff:Instant,recent_due:bool,
    expected:Expected,error_until:Instant,inflight_page:Option<PageRequest>,thumb_loader:ThumbLoader,
}
impl Bridge{
    pub fn new(helper:PathBuf,now:Instant)->Self{
        let (tx,rx)=worker(helper.clone());let (art_tx,art_rx)=worker(helper.clone());let thumb_loader=ThumbLoader::new(helper);
        Self{tx,rx,busy:false,inflight:None,art_tx,art_rx,art_busy:false,art_key:String::new(),art_retry:now,
            last_screen:None,next_poll:now,next_like_poll:now,inflight_like:None,backoff:now,recent_due:false,expected:Expected::default(),error_until:now,inflight_page:None,thumb_loader}
    }
    pub fn thumbnail_tick(&mut self,wanted:&[String],now:Instant)->Option<Thumbnail>{self.thumb_loader.tick(wanted,now)}
    pub fn thumbnail_failed(&mut self,key:String,now:Instant){self.thumb_loader.defer(key,now);}
    fn send(&mut self,kind:Kind,request:Value)->bool{
        if self.tx.send(Job{kind,request}).is_ok(){self.busy=true;true}else{false}
    }
    pub fn tick(&mut self,s:&mut State,now:Instant)->(bool,Option<Visuals>){
        let mut dirty=false;let mut art=None;
        let active=s.screen.is_spotify();
        let new=if active{Some(s.screen)}else{None};
        if new!=self.last_screen{
            if active&&self.last_screen.is_none(){self.next_poll=now;}
            if matches!(s.screen,Screen::Spotify|Screen::Song){self.next_like_poll=now;}
            if s.screen==Screen::Recent{self.recent_due=true;}
            self.last_screen=new;
        }
        let m=&mut s.spotify;
        m.blocked=now<self.backoff;
        if !active{if m.pending_like.take().is_some(){m.like_busy=false;}m.pending.clear();m.pending_page=None;self.recent_due=false;m.clear_preview();}
        match self.rx.try_recv(){
            Ok(done)=>{
                self.busy=false;dirty=active;
                match done.reply{
                    Reply::Snapshot(v)=>{
                        let changed_track=v.track.as_ref().map(|t|t.key.as_str()).unwrap_or("")!=m.key();
                        let changed_device=v.device_id!=m.device_id;
                        let changed_uri=v.track.as_ref().map(|t|t.uri.as_str())!=m.track.as_ref().map(|t|t.uri.as_str());
                        if changed_track||changed_uri||changed_device{m.reset_like();self.next_like_poll=now;}
                        if changed_track{m.clear_preview();self.expected.seek=None;self.art_retry=now;}
                        if changed_device{self.expected=Expected::default();m.pending.clear();m.clear_preview();}
                        m.ready=true;m.device=v.device;m.device_id=v.device_id;m.restricted=v.restricted;m.disallows=v.disallows;m.track=v.track;
                        m.confirmed=v.values;
                        let waiting=self.expected.reconcile(&m.confirmed,m.key(),now);
                        let mut visible=m.confirmed.clone();
                        self.expected.overlay(&mut visible,m.progress);
                        for command in &m.pending{visible.apply(command);}
                        m.set_values(visible);
                        if now>=self.error_until{m.status=if m.device.is_empty(){"Start Spotify on a device"}
                            else if m.restricted{"Device restricts remote control"}else{""}.into();}
                        self.next_poll=now+if waiting{Duration::from_millis(650)}else{Duration::from_secs(if m.playing{5}else{10})};
                        if m.key().is_empty(){self.art_key.clear();art=Some(Visuals{key:String::new(),cover:None});}
                    }
                    Reply::LikeState{uri,liked,can_modify}=>{
                        let expected=self.inflight_like.take();
                        if expected.as_deref()==Some(uri.as_str())&&m.like_uri()==Some(uri.as_str()){
                            m.finish_like(&uri,liked,can_modify);
                            if done.kind==Kind::SetLiked{
                                m.status.clear();
                                if s.screen==Screen::Liked{m.open_page(Screen::Liked,0);}
                            }
                        }else{m.like_busy=false;}
                        self.next_like_poll=now+Duration::from_secs(20);
                    }
                    Reply::Recent(items)=>{m.recent=items;self.recent_due=false;}
                    Reply::Page(page)=>{
                        if let Some(req)=self.inflight_page.take(){m.finish_page(&req,Ok(page));}
                    }
                    Reply::Command=>{
                        if let Some(c)=self.inflight.take(){self.expected.accept(&c,m,now);}
                        if m.pending.is_empty(){m.status.clear();}
                        self.next_poll=now+Duration::from_millis(250);
                    }
                    Reply::Error{status,message,retry}=>{
                        if done.kind==Kind::Page{
                            if let Some(req)=self.inflight_page.take(){m.finish_page(&req,Err(message.clone()));}
                        }else if !message.is_empty(){m.status=message.clone();}
                        self.error_until=now+Duration::from_secs(4);
                        if matches!(done.kind,Kind::LikeState|Kind::SetLiked){
                            self.inflight_like=None;m.like_busy=false;m.pending_like=None;
                            if done.kind==Kind::LikeState{m.liked_state=None;m.like_checked=false;}
                            self.next_like_poll=now+Duration::from_secs(20);
                        }
                        if done.kind==Kind::Recent{self.recent_due=false;}
                        if done.kind==Kind::Command{
                            self.inflight=None;m.pending.clear();self.expected=Expected::default();
                            m.set_values(m.confirmed.clone());
                        }
                        if done.kind==Kind::Snapshot||status=="auth"{m.ready=false;}
                        if status=="auth"{m.status=message.clone();m.reset_like();m.track=None;m.recent.clear();m.liked=Page{status:message.clone(),..Page::default()};m.playlists=Page{status:message.clone(),..Page::default()};m.playlist_tracks=Page{status:message.clone(),..Page::default()};m.pending_page=None;m.device.clear();m.device_id.clear();m.playing=false;
                            self.art_key.clear();art=Some(Visuals{key:String::new(),cover:None});}
                        // A single unsupported command must not disable play/pause or skip.
                        if matches!(status.as_str(),"rate"|"auth"|"network"|"unauthorized")||done.kind==Kind::Snapshot{
                            self.backoff=now+Duration::from_secs(retry.max(1).min(7*86_400));
                            m.blocked=true;m.pending.clear();if m.pending_like.take().is_some(){m.like_busy=false;}
                            self.expected=Expected::default();m.set_values(m.confirmed.clone());
                            if status=="auth"{m.playing=false;}
                            self.next_poll=self.backoff;
                        }else if done.kind==Kind::Command{self.next_poll=now+Duration::from_millis(250);}
                    }
                    Reply::Artwork(_)=>{}
                }
            },
            Err(mpsc::TryRecvError::Disconnected)=>{self.busy=false;m.ready=false;m.reset_like();m.status="Spotify worker stopped".into();self.backoff=now+Duration::from_secs(60);}
            Err(mpsc::TryRecvError::Empty)=>{},
        }
        // Cover download is independent: a slow CDN cannot hold up playback commands.
        match self.art_rx.try_recv(){
            Ok(done)=>{self.art_busy=false;
                if let Reply::Artwork(v)=done.reply{
                    if v.key==m.key(){
                        if v.cover.is_some(){self.art_key=v.key.clone();}
                        else{self.art_retry=now+Duration::from_secs(30);}
                        art=Some(v);dirty|=active;
                    }
                }else{self.art_retry=now+Duration::from_secs(30);}
            }
            Err(mpsc::TryRecvError::Disconnected)=>{self.art_busy=false;self.art_retry=now+Duration::from_secs(30);}
            Err(mpsc::TryRecvError::Empty)=>{}
        }
        if active&&!self.art_busy&&now>=self.art_retry{
            if let Some(track)=m.track.as_ref(){
                if track.key!=self.art_key&&!track.art.is_empty(){
                    self.art_busy=self.art_tx.send(Job{kind:Kind::Artwork,request:json!({"op":"artwork","key":track.key,"url":track.art})}).is_ok();
                }
            }
        }
        if active&&!self.busy&&now>=self.backoff{
            if let Some(command)=m.pending.pop_front(){
                self.error_until=now;
                if self.send(Kind::Command,command.request(&m.device_id)){self.inflight=Some(command);}
                else{m.status="Spotify worker stopped".into();m.set_values(m.confirmed.clone());dirty=true;}
            }else if let Some((uri,liked))=m.pending_like.take(){
                if m.ready&&m.like_uri()==Some(uri.as_str()){
                    if self.send(Kind::SetLiked,json!({"op":"set_liked","uri":uri,"liked":liked})){self.inflight_like=Some(uri);}
                    else{m.like_busy=false;m.status="Spotify worker stopped".into();dirty=true;}
                }else{m.like_busy=false;dirty=true;}
            }else if m.pending_page.as_ref().is_some_and(|req|req.screen==s.screen)&&m.ready{
                if let Some(req)=m.pending_page.take(){
                    if self.send(Kind::Page,req.json()){self.inflight_page=Some(req);}
                    else{m.finish_page(&req,Err("Spotify worker stopped".into()));dirty=true;}
                }
            }else if now>=self.next_poll{
                if !m.ready&&now>=self.error_until{m.status.clear();dirty=true;}
                self.send(Kind::Snapshot,json!({"op":"snapshot"}));
            }else if matches!(s.screen,Screen::Spotify|Screen::Song)&&m.ready&&now>=self.next_like_poll&&m.like_uri().is_some(){
                let uri=m.like_uri().unwrap().to_owned();
                if self.send(Kind::LikeState,json!({"op":"like_state","uri":uri})){
                    self.inflight_like=Some(uri);m.like_busy=true;dirty=true;
                }else{m.status="Spotify worker stopped".into();self.next_like_poll=now+Duration::from_secs(20);dirty=true;}
            }else if s.screen==Screen::Recent&&self.recent_due{
                self.send(Kind::Recent,json!({"op":"recent"}));
            }
        }
        (dirty,art)
    }
}
#[cfg(test)]
mod tests{
    use super::*;
    fn ready()->Model{Model{live:true,ready:true,device:"Phone".into(),volume:Some(40),..Model::default()}}
    #[test]fn spotify_like_toggle_pins_track_and_ignores_rapid_taps(){
        let mut m=ready();
        m.track=Track::parse(&json!({"key":"abc","uri":"spotify:track:abc"}));
        m.finish_like("spotify:track:abc",Some(false),true);
        m.toggle_like();m.toggle_like();
        assert_eq!(m.pending_like,Some(("spotify:track:abc".into(),true)));
        assert_eq!(m.liked_state,Some(false));
        m.pending_like=None;m.finish_like("spotify:track:abc",Some(true),true);
        m.toggle_like();assert_eq!(m.pending_like,Some(("spotify:track:abc".into(),false)));
        m.reset_like();m.track=Track::parse(&json!({"key":"xyz","uri":"spotify:track:xyz"}));
        m.finish_like("spotify:track:abc",Some(true),true);
        assert!(m.liked_state.is_none());assert!(m.pending_like.is_none());
    }
    #[test]fn spotify_like_requires_write_scope_and_valid_track(){
        let mut m=ready();
        m.track=Track::parse(&json!({"key":"abc","uri":"spotify:track:abc"}));
        m.finish_like("spotify:track:abc",Some(true),false);
        m.toggle_like();assert!(m.pending_like.is_none());assert_eq!(m.status,"Reconnect Spotify in Studio");
        m.track=Track::parse(&json!({"key":"abc","uri":"spotify:episode:abc"}));
        assert!(m.like_uri().is_none());
    }
    #[test]fn no_device_blocks_mutation(){let mut m=Model::default();m.ready=true;m.toggle();assert!(m.pending.is_empty());}
    #[test]fn rapid_toggle_uses_visible_state(){let mut m=ready();m.toggle();assert!(m.playing);m.toggle();assert!(!m.playing);assert_eq!(m.pending,VecDeque::from([Control::Pause]));}
    #[test]fn skips_are_ordered(){let mut m=ready();m.request(Control::Next);m.request(Control::Previous);assert_eq!(m.pending,VecDeque::from([Control::Next,Control::Previous]));}
    #[test]fn stale_snapshot_does_not_reverse_pause(){
        let mut m=ready();m.playing=true;let now=Instant::now();let mut e=Expected::default();
        e.accept(&Control::Pause,&m,now);
        let actual=Values{playing:true,..Values::default()};
        assert!(e.reconcile(&actual,"",now));let mut shown=actual.clone();e.overlay(&mut shown,0.);assert!(!shown.playing);
        assert!(!e.reconcile(&actual,"",now+Duration::from_secs(4)));
    }
    #[test]fn preview_does_not_send_until_committed(){
        let mut m=ready();m.preview(Control::Volume(70),false);assert_eq!(m.display_volume(),Some(70));assert!(m.pending.is_empty());
        m.preview(Control::Volume(80),true);assert_eq!(m.volume,Some(80));assert_eq!(m.pending.pop_front(),Some(Control::Volume(80)));
    }
    #[test]fn artwork_and_snapshots_parse_separately(){
        let r=parse_reply(json!({"ok":true,"kind":"snapshot","track":{"key":"t","title":"Title","duration_ms":10000},"device":"Phone","playing":true,"progress_ms":1000,"volume":40}));
        match r{Reply::Snapshot(s)=>{assert_eq!(s.track.unwrap().title,"Title");assert_eq!(s.values.volume,Some(40));},_=>panic!("expected snapshot")}
        match parse_reply(json!({"ok":true,"kind":"artwork","key":"t","cover":"AQID"})){Reply::Artwork(a)=>assert_eq!(a.cover.unwrap(),vec![1,2,3]),_=>panic!("expected art")}
    }
    #[test]fn stale_page_result_does_not_replace_new_playlist(){
        let mut m=ready();m.playlist_uri="spotify:playlist:one".into();m.open_page(Screen::PlaylistTracks,0);
        let old=m.pending_page.take().unwrap();
        m.playlist_uri="spotify:playlist:two".into();m.open_page(Screen::PlaylistTracks,0);
        m.finish_page(&old,Ok(PageData{items:vec![],next:Some(20),prev:None}));
        assert_eq!(m.playlist_tracks.status,"Loading...");assert_eq!(m.playlist_tracks.next,None);
    }
    #[test]fn page_reply_is_bounded(){
        let value=json!({"ok":true,"kind":"page","items":vec![json!({"title":"t","uri":"spotify:track:t","position":42});25],"next_offset":20,"prev_offset":null});
        match parse_reply(value){Reply::Page(p)=>{assert_eq!(p.items.len(),PAGE_SIZE);assert_eq!(p.items[0].position,Some(42));assert_eq!(p.next,Some(20));},_=>panic!("expected page")}
    }
    #[test]fn thumbnail_requests_only_visible_rows(){
        let mut s=State::new(true);s.screen=Screen::Liked;s.spotify.live=true;
        s.spotify.liked.items=(0..20).map(|i|Track::parse(&json!({"title":"Track","thumb":format!("https://i.scdn.co/image/{i}")})).unwrap()).collect();
        let wanted=visible_thumbnails(&s);
        assert_eq!(wanted.len(),5);
        assert!(wanted[0].ends_with("/0"));
        s.recent_scroll=2*RECENT_PITCH;
        let wanted=visible_thumbnails(&s);
        assert_eq!(wanted.len(),5);
        assert!(wanted[0].ends_with("/2"));
        s.screen=Screen::Song;
        assert!(visible_thumbnails(&s).is_empty());
    }
    #[test]fn shared_album_art_downloads_once(){
        let mut s=State::new(true);s.screen=Screen::Liked;
        s.spotify.liked.items=vec![Track::parse(&json!({"title":"Track","thumb":"https://i.scdn.co/image/same"})).unwrap();4];
        assert_eq!(visible_thumbnails(&s).len(),1);
    }
    #[test]fn successful_local_request_has_no_status_text(){
        let mut m=ready();m.toggle();assert!(m.status.is_empty());
    }
    #[test]fn rate_limit_does_not_parse_as_success(){match parse_reply(json!({"ok":false,"status":"rate","message":"wait","retry":90})){Reply::Error{retry,..}=>assert_eq!(retry,90),_=>panic!("expected error")}}
}

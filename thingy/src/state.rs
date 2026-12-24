use std::time::{Duration, Instant};
use crate::spotify::{Model,Control,PAGE_SIZE};
use crate::preferences::{Preferences,Language,Zone};
use crate::device_info::DeviceInfo;

pub const RECENT_COUNT: usize = 12;
pub const RECENT_PITCH: i32 = 77;
pub const RECENT_TOP: i32 = 98;
pub const RECENT_BOTTOM: i32 = 413;
pub const RECENT_MAX_SCROLL: i32 = (RECENT_COUNT as i32 - 4) * RECENT_PITCH;

#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash)]
pub enum Screen {
    Dashboard, Deck, Spotify, Song, Recent, Liked, Playlists, PlaylistTracks, Clock, Settings, AppSettings,
    ClockSettings, Device, Weather, Picture, LanguageSettings, TimeZoneSettings, ResetSettings, WifiSettings, WebSetup, Updates, UpdateConfirm, PowerConfirm,
}
impl Screen {
    pub fn is_library(self)->bool{matches!(self,Self::Liked|Self::Playlists|Self::PlaylistTracks)}
    pub fn is_list(self)->bool{self==Self::Recent||self.is_library()}
    pub fn is_spotify(self)->bool{matches!(self,Self::Spotify|Self::Song|Self::Recent)||self.is_library()}
    pub fn row_capacity(self)->usize{if self.is_library(){PAGE_SIZE}else if self==Self::Recent{RECENT_COUNT}else{0}}
    pub fn asset(self) -> &'static str {
        match self {
            Self::Dashboard => "dashboard", Self::Deck => "deck", Self::Spotify => "spotify",
            Self::Song => "song", Self::Recent|Self::Liked|Self::Playlists|Self::PlaylistTracks => "recent", Self::Clock => "clock",
            Self::Settings => "settings", Self::AppSettings => "app_settings",
            Self::ClockSettings => "clock_settings", Self::Device => "device",
            Self::LanguageSettings=>"language_settings",Self::TimeZoneSettings=>"timezone_settings",Self::ResetSettings=>"reset_settings",Self::WifiSettings=>"wifi_settings",
            Self::Weather | Self::Picture | Self::WebSetup | Self::Updates | Self::UpdateConfirm | Self::PowerConfirm => "clock",
        }
    }

    pub fn slots(self) -> Vec<Slot> {
        let c = Slot::new;
        match self {
            Self::Dashboard => (0..6).map(|i| c(89+(i%3)*234,53+(i/3)*202,154,154)).collect(),
            Self::Deck => (0..12).map(|i| c(44+(i%4)*173,21+(i/4)*150,137,137)).chain([c(716,10,60,60),c(716,332,60,60),c(716,408,60,60)]).collect(),
            Self::Spotify => vec![
                c(48,95,165,165), c(230,95,165,165), c(48,270,165,165),
                c(230,270,165,165), c(423,79,362,362), c(722,0,56,48),
                c(468,312,60,60), c(568,306,72,72), c(680,312,60,60), c(576,227,56,48),
            ],
            Self::Song => vec![c(87,345,60,60),c(355,335,72,72),c(643,345,60,60),c(708,10,60,60),c(492,193,56,48)],
            Self::Recent => (0..RECENT_COUNT).map(|i| c(129,RECENT_TOP+i as i32*RECENT_PITCH,542,79)).chain([c(708,10,60,60)]).collect(),
            Self::Liked|Self::Playlists|Self::PlaylistTracks=>{
                let mut slots:Vec<_>=(0..PAGE_SIZE).map(|i|c(129,RECENT_TOP+i as i32*RECENT_PITCH,542,79)).collect();
                slots.extend([c(708,10,60,60),c(129,425,108,48),c(563,425,108,48)]);
                if self==Self::PlaylistTracks{slots.push(c(572,12,108,48));}
                slots
            }
            Self::Settings => (0..5).map(|i| c(210,95+i*59,383,54)).chain([c(196,409,108,48),c(306,409,189,48),c(708,10,60,60),c(497,409,108,48)]).collect(),
            Self::AppSettings => [232,416].into_iter().map(|x| c(x,163,154,154)).chain([c(708,10,60,60)]).collect(),
            Self::ClockSettings => vec![c(208,129,383,54),c(708,10,60,60),c(208,195,383,54)],
            Self::LanguageSettings=>(0..Language::ALL.len()).map(|i|c(208,129+i as i32*59,383,54)).chain([c(708,10,60,60)]).collect(),
            Self::TimeZoneSettings=>(0..Zone::ALL.len()).map(|i|c(208,88+i as i32*54,383,54)).chain([c(708,10,60,60)]).collect(),
            Self::ResetSettings=>vec![c(204,354,189,48),c(406,354,189,48),c(708,10,60,60)],
            Self::Device => vec![c(708,10,60,60),c(208,409,383,54)],
            Self::WifiSettings => vec![c(708,10,60,60)],
            Self::Updates => vec![c(708,10,60,60),c(208,310,383,54),c(208,380,383,54)],
            Self::UpdateConfirm | Self::PowerConfirm => vec![c(708,10,60,60),c(208,340,383,54)],
            Self::Clock | Self::Weather | Self::Picture | Self::WebSetup => vec![c(708,10,60,60)],
        }
    }
    pub fn grid_width(self) -> usize {
        match self { Self::Dashboard => 3, Self::Deck => 4, Self::Spotify => 2, _ => 1 }
    }
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct Slot { pub x: i32, pub y: i32, pub w: u32, pub h: u32 }
impl Slot {
    pub const fn new(x:i32, y:i32, w:u32, h:u32) -> Self { Self{x,y,w,h} }
    pub fn contains(self,x:i32,y:i32) -> bool {
        x>=self.x && y>=self.y && x<self.x+self.w as i32 && y<self.y+self.h as i32
    }
    pub fn is_visible(self,top:i32,bottom:i32) -> bool {
        self.y < bottom && self.y+self.h as i32 > top
    }
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Slider { Seek, Volume }

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Action {
    Rotate(i32), Vertical(i32), Select, Back, DashboardPage(i32),
    // Preview only changes focus. Tap activates if both ends land on the same target.
    Preview(i32,i32), Tap { start:(i32,i32), end:(i32,i32) },
    Touch(i32,i32), Scroll(i32), Adjust {slider:Slider,x:i32,y:i32,commit:bool}, Quit,
}

#[derive(Clone)]
pub struct State {
    pub screen: Screen,
    pub selected: usize,
    pub prefs: Preferences,
    pub device_info:DeviceInfo,
    pub custom:crate::custom::Model,
    pub update:crate::updates::Model,
    pub update_request:Option<&'static str>,
    pub pending_deck:bool,pub power_request:Option<(usize,usize,String)>,
    pub playing: bool,
    pub position: f64,
    pub toast: Option<(&'static str, Instant)>,
    pub recent_scroll: i32,
    pub focus_visible:bool,
    pub spotify: Model,
    stack: Vec<(Screen,usize,i32)>,
    pub quit: bool,
    pub sleep_requested: bool,
}

impl State {
    pub fn new(hour24:bool) -> Self {
        Self{screen:Screen::Dashboard,selected:0,prefs:Preferences{hour24,..Preferences::default()},device_info:DeviceInfo::default(),custom:crate::custom::Model::default(),update:crate::updates::Model::default(),update_request:None,pending_deck:false,power_request:None,playing:false,position:94.,
            toast:None,recent_scroll:0,focus_visible:false,spotify:Model::default(),stack:Vec::new(),quit:false,sleep_requested:false}
    }
    pub fn depth(&self) -> usize { self.stack.len() }
    fn enter(&mut self, screen:Screen) {
        self.stack.push((self.screen,self.selected,self.recent_scroll));
        self.screen=screen; self.selected=0; self.toast=None; self.spotify.clear_preview();
        if screen.is_list() { self.recent_scroll=0; }
    }
    fn back(&mut self) {
        if self.screen==Screen::WebSetup{self.pending_deck=false;}
        if self.screen==Screen::PowerConfirm{self.power_request=None;}
        if let Some((screen,selected,scroll))=self.stack.pop() {
            self.screen=screen; self.selected=selected; self.recent_scroll=scroll;
            if self.screen==Screen::Dashboard&&self.selected>=self.slots().len(){self.selected=0;} self.toast=None; self.spotify.clear_preview();
        }
    }
    fn notice(&mut self,msg:&'static str,now:Instant) {
        self.toast=Some((self.prefs.language.message(msg),now+Duration::from_secs(2)));
    }
    pub fn slots(&self) -> Vec<Slot> {
        let mut slots=self.screen.slots();
        if !self.spotify.live&&matches!(self.screen,Screen::Spotify|Screen::Song){slots.pop();}
        if self.screen==Screen::Dashboard&&self.custom.config.dashboard.page_count()>1{
            slots.extend([Slot::new(8,210,60,60),Slot::new(732,210,60,60)]);
        }
        if self.screen.is_list() {
            for slot in &mut slots[..self.screen.row_capacity()] { slot.y-=self.recent_scroll; }
        }
        slots
    }
    pub fn hit_test(&self,x:i32,y:i32) -> Option<usize> {
        match self.screen {
            Screen::Dashboard => {
                if self.custom.config.dashboard.page_count()>1{
                    if Slot::new(0,200,72,80).contains(x,y){return Some(6);}
                    if Slot::new(728,200,72,80).contains(x,y){return Some(7);}
                }
                // Include the icon's caption and generous whitespace; preserve focus-ring geometry.
                (0..6).find(|i|Slot::new(72+(*i as i32%3)*234,49+(*i as i32/3)*202,188,192).contains(x,y))
            }
            Screen::AppSettings => {
                if Slot::new(702,4,78,74).contains(x,y) { return Some(2); }
                [230,414].into_iter().position(|left| Slot::new(left,158,158,194).contains(x,y))
            }
            Screen::Spotify => {
                // Back is above the player card; give it priority in its enlarged hitbox.
                if Slot::new(706,0,94,58).contains(x,y) { return Some(5); }
                let slots=self.slots();
                if self.spotify.live {
                    if slots[9].contains(x,y){return Some(9);}
                    let controls=[Slot::new(442,314,120,67),Slot::new(562,314,88,67),Slot::new(650,314,120,67)];
                    if let Some(i)=controls.iter().position(|slot|slot.contains(x,y)){return Some(6+i);}
                }
                slots.iter().take(5).position(|slot|slot.contains(x,y))
            }
            Screen::Song if self.spotify.live=>{
                let controls=[Slot::new(54,334,126,72),Slot::new(331,330,120,77),Slot::new(602,334,112,72),Slot::new(700,0,100,72),Slot::new(492,193,56,48)];
                controls.iter().position(|slot|slot.contains(x,y))
            }
            screen if screen.is_list()=>{
                let cap=screen.row_capacity();
                if Slot::new(700,0,90,75).contains(x,y){return Some(cap);}
                if screen.is_library(){
                    if let Some(p)=self.spotify.page(screen){
                        if Slot::new(129,425,108,48).contains(x,y)&&p.prev.is_some(){return Some(cap+1);}
                        if Slot::new(563,425,108,48).contains(x,y)&&p.next.is_some(){return Some(cap+2);}
                        if screen==Screen::PlaylistTracks&&Slot::new(572,12,108,48).contains(x,y){return Some(cap+3);}
                    }
                }
                if !(RECENT_TOP..RECENT_BOTTOM).contains(&y)||!(129..671).contains(&x){return None;}
                let row_y=y+self.recent_scroll-104;
                if row_y<0{return None;}
                let i=(row_y/RECENT_PITCH) as usize;
                if i<self.list_len()&&row_y%RECENT_PITCH<67{Some(i)}else{None}
            }
            _ => self.slots().iter().position(|slot|slot.contains(x,y)),
        }
    }
    pub fn list_len(&self)->usize{
        if self.screen==Screen::Recent{
            if self.spotify.live{self.spotify.recent.len()}else{RECENT_COUNT}
        }else{self.spotify.page(self.screen).map(|p|p.items.len()).unwrap_or(0)}
    }
    pub fn recent_max(&self)->i32{
        if self.screen==Screen::Recent&&!self.spotify.live{RECENT_MAX_SCROLL}
        else{self.list_len().saturating_sub(4) as i32*RECENT_PITCH}
    }
    pub fn selectable(&self,i:usize)->bool{
        if !self.screen.is_list(){return i<self.slots().len();}
        let cap=self.screen.row_capacity();
        if i<cap{return i<self.list_len();}
        if i==cap{return true;}
        if let Some(p)=self.spotify.page(self.screen){
            return (i==cap+1&&p.prev.is_some())||(i==cap+2&&p.next.is_some())||(i==cap+3&&self.screen==Screen::PlaylistTracks);
        }
        false
    }
    fn open_library(&mut self,screen:Screen){
        self.enter(screen);self.spotify.open_page(screen,0);
    }
    fn play_from_list(&mut self,command:Control){
        let n=self.spotify.pending.len();
        self.spotify.request(command);
        if self.spotify.pending.len()>n{self.enter(Screen::Song);}
        else{self.notice("Cannot start playback",Instant::now());}
    }
    fn library_action(&mut self,i:usize){
        let screen=self.screen;let cap=screen.row_capacity();
        if i==cap{self.back();return;}
        if i==cap+1||i==cap+2{
            let offset=self.spotify.page(screen).and_then(|p|if i==cap+1{p.prev}else{p.next});
            if let Some(offset)=offset{self.recent_scroll=0;self.selected=0;self.spotify.open_page(screen,offset);}
            return;
        }
        if screen==Screen::PlaylistTracks&&i==cap+3{
            self.play_from_list(Control::PlayPlaylist(self.spotify.playlist_uri.clone(),None));return;
        }
        let Some(item)=self.spotify.page(screen).and_then(|p|p.items.get(i)).cloned()else{return;};
        match screen{
            Screen::Playlists=>{
                self.spotify.playlist_title=item.title;self.spotify.playlist_uri=item.uri;
                self.open_library(Screen::PlaylistTracks);
            }
            Screen::Liked=>{
                let uris=self.spotify.liked.items.iter().skip(i).map(|t|t.uri.clone()).collect::<Vec<_>>();
                if !uris.is_empty(){self.play_from_list(Control::PlayTracks(uris));}
            }
            Screen::PlaylistTracks=>self.play_from_list(Control::PlayPlaylist(self.spotify.playlist_uri.clone(),item.position)),
            _=>{}
        }
    }
    fn player_adjust(&mut self,slider:Slider,x:i32,y:i32,commit:bool){
        if !self.spotify.live||!matches!(self.screen,Screen::Song|Screen::Spotify){return;}
        let control=match slider{
            Slider::Seek=>{
                // Clamp away from the exact end, which Spotify can interpret as next.
                let ms=(self.spotify.duration()*1000.) as u64;
                let (start,width)=if self.screen==Screen::Spotify{(449,310.)}else{(56,688.)};
                let target=(ms as f64*((x-start) as f64/width).clamp(0.,1.)) as u64;
                Control::Seek(target.min(ms.saturating_sub(1)))
            }
            Slider::Volume=>Control::Volume(((339-y) as f64/262.*100.).round().clamp(0.,100.) as u8),
        };
        self.spotify.preview(control,commit);
    }
    fn ensure_recent_visible(&mut self) {
        if !self.screen.is_list() || self.selected>=self.screen.row_capacity() { return; }
        let top=self.selected as i32*RECENT_PITCH;
        if top<self.recent_scroll {
            self.recent_scroll=top;
        } else if top>self.recent_scroll+3*RECENT_PITCH {
            self.recent_scroll=top-3*RECENT_PITCH;
        }
        self.recent_scroll=self.recent_scroll.clamp(0,self.recent_max());
    }
    fn turn_dashboard(&mut self,direction:i32){
        let count=self.custom.config.dashboard.page_count();
        if count>1{
            let page=self.custom.dashboard_page.min(count-1) as i32;
            self.custom.dashboard_page=page.saturating_add(direction).rem_euclid(count as i32) as usize;
        }else{self.custom.dashboard_page=0;}
    }
    pub fn act(&mut self, action:Action, now:Instant) {
        match action{
            Action::Rotate(_)|Action::Vertical(_)|Action::Select=>self.focus_visible=true,
            Action::Preview(..)|Action::Tap{..}|Action::Touch(..)|Action::Scroll(_)|Action::Adjust{..}|Action::DashboardPage(_)=>self.focus_visible=false,
            _=>{}
        }
        match action {
            Action::Adjust{slider,x,y,commit}=>{self.player_adjust(slider,x,y,commit);return;}
            Action::Quit => { self.quit=true; return; }
            Action::Back => { self.back(); return; }
            Action::DashboardPage(direction)=>{if self.screen==Screen::Dashboard{self.turn_dashboard(direction);}return;}
            Action::Rotate(n) | Action::Vertical(n) => {
                let step=if matches!(action,Action::Vertical(_)) { self.screen.grid_width() as i32 } else { 1 };
                let len=self.slots().len();
                if self.screen.is_list(){
                    let valid:Vec<_>=(0..len).filter(|i|self.selectable(*i)).collect();
                    if !valid.is_empty(){
                        let current=valid.iter().position(|i|*i==self.selected).unwrap_or(0);
                        self.selected=valid[(current as i32).saturating_add(n.saturating_mul(step)).rem_euclid(valid.len() as i32) as usize];
                    }
                }else{self.selected=(self.selected as i32).saturating_add(n.saturating_mul(step)).rem_euclid(len as i32) as usize;}
                self.ensure_recent_visible(); return;
            }
            Action::Scroll(pixels) => {
                if self.screen.is_list() {
                    self.recent_scroll=self.recent_scroll.saturating_add(pixels).clamp(0,self.recent_max());
                }
                return;
            }
            Action::Preview(x,y) => {
                if let Some(i)=self.hit_test(x,y) { self.selected=i; }
                return;
            }
            Action::Tap{start,end} => {
                if let (Some(a),Some(b))=(self.hit_test(start.0,start.1),self.hit_test(end.0,end.1)) {
                    if a!=b {return;} self.selected=a;
                } else { return; }
            }
            Action::Touch(x,y) => {
                if let Some(i)=self.hit_test(x,y) { self.selected=i; } else { return; }
            }
            Action::Select => {}
        }
        let i=self.selected;
        match self.screen {
            Screen::Dashboard => {
                if i==6||i==7{
                    if self.custom.config.dashboard.page_count()>1{self.turn_dashboard(if i==6{-1}else{1});}
                    return;
                }
                let tile=self.custom.config.dashboard.tile(self.custom.dashboard_page,i).to_owned();
                match tile.as_str(){
                    "deck"=>{if self.custom.pc{self.enter(Screen::Deck);self.custom.apply_profile();}else{self.enter(Screen::WebSetup);self.pending_deck=true;}},
                    "spotify"=>{self.enter(Screen::Spotify);if !self.spotify.live{self.notice("Spotify preview - offline",now);}},
                    "weather"|"weather_widget"=>self.enter(Screen::Weather),
                    "clock"|"clock_widget"=>self.enter(Screen::Clock),
                    "picture"=>{if self.custom.config.picture.photos.is_empty(){self.enter(Screen::WebSetup)}else{self.enter(Screen::Picture)}},
                    "pc_widget"=>self.enter(Screen::WebSetup),"settings"=>self.enter(Screen::Settings),_=>{}
                }
            },
            Screen::Deck => match i{
                12=>self.back(),
                13=>{let len=self.custom.config.pages.len();self.custom.page=(self.custom.page+len-1)%len;},
                14=>{self.custom.page=(self.custom.page+1)%self.custom.config.pages.len();},
                _=>{
                    if i<12&&self.custom.config.pages[self.custom.page].buttons[i].kind=="power"{
                        if self.custom.power_supported(){self.power_request=Some((self.custom.page,i,self.custom.config.revision.clone()));self.enter(Screen::PowerConfirm);}
                        else{self.notice("Update Windows companion",now);}
                        return;
                    }
                    let local=if i<12{let b=&self.custom.config.pages[self.custom.page].buttons[i];
                        if b.kind=="thingy_app"{match b.target.as_str(){"spotify"=>Some(Screen::Spotify),"clock"=>Some(Screen::Clock),"weather"=>Some(Screen::Weather),"picture"=>Some(if self.custom.config.picture.photos.is_empty(){Screen::WebSetup}else{Screen::Picture}),_=>None}}else{None}
                    }else{None};
                    if let Some(screen)=local{self.enter(screen);if screen==Screen::Spotify&&!self.spotify.live{self.notice("Spotify preview - offline",now);}return;}
                    let msg=self.custom.press(i);if msg=="PC companion offline"{self.screen=Screen::WebSetup;self.selected=0;self.pending_deck=true;}else if !msg.is_empty(){self.notice(msg,now);}}
            },
            Screen::Spotify => match i {
                0=>if self.spotify.live{self.open_library(Screen::Liked)}else{self.notice("Spotify preview - offline",now)},1=>self.notice("Search: coming next",now),
                2=>if self.spotify.live{self.open_library(Screen::Playlists)}else{self.notice("Spotify preview - offline",now)},3=>self.enter(Screen::Recent),
                4=>self.enter(Screen::Song),5=>self.back(),
                6 if self.spotify.live=>self.spotify.request(Control::Previous),
                7 if self.spotify.live=>self.spotify.toggle(),
                8 if self.spotify.live=>self.spotify.request(Control::Next),
                9 if self.spotify.live=>self.spotify.toggle_like(),
                _=>self.back(),
            },
            Screen::Recent => if i==RECENT_COUNT { self.back() } else if self.spotify.live {
                if let Some(track)=self.spotify.recent.get(i){
                    let uri=track.uri.clone();
                    if self.spotify.ready&&!self.spotify.device.is_empty(){
                        self.spotify.request(Control::PlayTrack(uri));
                        self.enter(Screen::Song);
                    }else{self.notice("Start Spotify on a device",now);}
                }
            } else {
                self.enter(Screen::Song); self.notice("Playback demo, no audio",now);
            },
            Screen::Liked|Screen::Playlists|Screen::PlaylistTracks=>self.library_action(i),
            Screen::Song if self.spotify.live=>match i {
                0=>self.spotify.request(Control::Previous),
                1=>self.spotify.toggle(),
                2=>self.spotify.request(Control::Next),
                4=>self.spotify.toggle_like(),
                _=>self.back(),
            },
            Screen::Song => match i {
                0=>self.position=(self.position-15.).max(0.),
                1=>{ if self.position>=203. { self.position=0.; }
                    self.playing=!self.playing; self.notice(if self.playing{"Demo playback - no audio"}else{"Demo paused"},now); },
                2=>self.position=(self.position+15.).min(203.),
                _=>self.back(),
            },
            Screen::Settings => match i {
                0=>self.prefs.dark=!self.prefs.dark,1=>self.enter(Screen::AppSettings),
                2=>self.enter(Screen::LanguageSettings),3=>self.enter(Screen::Device),
                4=>self.enter(Screen::TimeZoneSettings),5=>self.enter(Screen::ResetSettings),
                6=>self.enter(Screen::WifiSettings),8=>self.sleep_requested=true,_=>self.back(),
            },
            Screen::AppSettings => match i {
                0=>self.enter(Screen::ClockSettings),1=>self.enter(Screen::WebSetup),_=>self.back(),
            },
            Screen::ClockSettings => match i{0=>self.prefs.hour24=!self.prefs.hour24,2=>self.enter(Screen::WebSetup),_=>self.back()},
            Screen::LanguageSettings=>{if let Some(language)=Language::ALL.get(i){self.prefs.language=*language;}self.back();},
            Screen::TimeZoneSettings=>{if let Some(zone)=Zone::ALL.get(i){self.prefs.zone=*zone;}self.back();},
            Screen::ResetSettings=>{if i==1{self.prefs=Preferences::default();}self.back();},
            Screen::Device=>if i==1{self.enter(Screen::Updates)}else{self.back()},
            Screen::Updates=>match i{1=>self.update_request=Some("check"),2 if self.update.phase=="ready"=>self.enter(Screen::UpdateConfirm),0=>self.back(),_=>{}},
            Screen::PowerConfirm=>{
                let request=self.power_request.take();self.back();
                if i==1{if let Some((page,button,revision))=request{let msg=self.custom.confirm_power(page,button,&revision);if !msg.is_empty(){self.notice(msg,now);}}}
            },
            Screen::UpdateConfirm=>if i==1&&self.update.phase=="ready"{self.update_request=Some("install");self.back()}else{self.back()},
            Screen::Clock|Screen::WifiSettings|Screen::Weather|Screen::Picture|Screen::WebSetup => self.back(),
        }
    }
    pub fn resume_pc_setup(&mut self)->bool{
        if self.screen==Screen::WebSetup&&self.pending_deck&&self.custom.pc{
            self.screen=Screen::Deck;self.selected=0;self.pending_deck=false;self.toast=None;return true;
        }
        false
    }
    pub fn tick(&mut self,dt:Duration,now:Instant)->bool {
        let mut changed=self.spotify.tick(dt)&&matches!(self.screen,Screen::Spotify|Screen::Song);
        if !self.spotify.live&&self.playing {
            let new=(self.position+dt.as_secs_f64()).min(203.);
            if self.position as u32 != new as u32 { changed=self.screen==Screen::Song; }
            self.position=new;
            if new>=203. {self.playing=false;changed=true;}
        }
        if self.toast.is_some_and(|(_,until)|now>=until) { self.toast=None;changed=true; }
        changed
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test] fn live_spotify_home_controls_are_not_navigation(){
        let t=Instant::now();let mut s=State::new(true);
        s.spotify.live=true;s.spotify.ready=true;s.spotify.device="Phone".into();
        s.act(Action::Touch(400,130),t);assert_eq!(s.screen,Screen::Spotify);
        s.act(Action::Tap{start:(600,340),end:(600,340)},t);
        assert_eq!(s.spotify.pending.front(),Some(&Control::Play));
        assert_eq!(s.screen,Screen::Spotify);
    }
    #[test] fn spotify_like_touch_is_separate_from_card_and_seek(){
        let t=Instant::now();let mut s=State::new(true);
        s.screen=Screen::Spotify;s.spotify.live=true;s.spotify.ready=true;
        s.spotify.track=crate::spotify::Track::parse(&serde_json::json!({"key":"abc","uri":"spotify:track:abc"}));
        s.spotify.like_checked=true;s.spotify.like_writable=true;s.spotify.liked_state=Some(false);
        assert_eq!(s.hit_test(604,250),Some(9));
        s.act(Action::Touch(604,250),t);assert!(s.spotify.like_busy);assert_eq!(s.screen,Screen::Spotify);
        assert_eq!(s.hit_test(604,275),Some(4));
        s.screen=Screen::Song;s.spotify.like_busy=false;
        assert_eq!(s.hit_test(520,217),Some(4));
        s.act(Action::Touch(520,217),t);assert!(s.spotify.like_busy);assert_eq!(s.screen,Screen::Song);
        s.spotify.live=false;assert_eq!(s.slots().len(),4);assert_eq!(s.hit_test(520,217),None);
    }
    #[test] fn song_skip_buttons_and_slider_are_distinct(){
        let t=Instant::now();let mut s=State::new(true);
        s.spotify.live=true;s.spotify.ready=true;s.spotify.device="PC".into();s.spotify.volume=Some(40);
        s.act(Action::Touch(400,130),t);s.act(Action::Touch(600,180),t);assert_eq!(s.screen,Screen::Song);
        s.act(Action::Touch(113,370),t);s.act(Action::Touch(669,370),t);
        assert_eq!(s.spotify.pending.pop_front(),Some(Control::Previous));
        assert_eq!(s.spotify.pending.pop_front(),Some(Control::Next));
        s.act(Action::Adjust{slider:Slider::Volume,x:744,y:208,commit:false},t);
        assert_eq!(s.spotify.display_volume(),Some(50));assert!(s.spotify.pending.is_empty());
        s.act(Action::Adjust{slider:Slider::Volume,x:744,y:208,commit:true},t);
        assert_eq!(s.spotify.pending.pop_front(),Some(Control::Volume(50)));
        s.act(Action::Touch(742,372),t);assert!(s.spotify.pending.is_empty());assert_eq!(s.screen,Screen::Song);
    }
    #[test] fn touch_hides_focus_but_encoder_restores_it(){
        let t=Instant::now();let mut s=State::new(true);
        s.act(Action::Rotate(1),t);assert!(s.focus_visible);
        s.act(Action::Preview(165,332),t);assert!(!s.focus_visible);
        s.act(Action::Tap{start:(165,332),end:(165,332)},t);
        assert_eq!(s.screen,Screen::Clock);assert!(!s.focus_visible);
    }
    #[test] fn liked_songs_queue_selected_page(){
        let t=Instant::now();let mut s=State::new(true);s.spotify.live=true;s.spotify.ready=true;s.spotify.device="PC".into();
        s.act(Action::Touch(400,130),t);s.act(Action::Touch(130,160),t);assert_eq!(s.screen,Screen::Liked);
        s.spotify.liked.items=vec![
            crate::spotify::Track::parse(&serde_json::json!({"title":"A","uri":"spotify:track:a"})).unwrap(),
            crate::spotify::Track::parse(&serde_json::json!({"title":"B","uri":"spotify:track:b"})).unwrap()];
        s.act(Action::Touch(400,130),t);assert_eq!(s.screen,Screen::Song);
        assert_eq!(s.spotify.pending.front(),Some(&Control::PlayTracks(vec!["spotify:track:a".into(),"spotify:track:b".into()])));
        s.act(Action::Back,t);assert_eq!(s.screen,Screen::Liked);
    }
    #[test] fn playlists_open_and_play_with_absolute_offset(){
        let t=Instant::now();let mut s=State::new(true);s.spotify.live=true;s.spotify.ready=true;s.spotify.device="PC".into();
        s.act(Action::Touch(400,130),t);s.act(Action::Touch(130,350),t);assert_eq!(s.screen,Screen::Playlists);
        s.spotify.playlists.items=vec![crate::spotify::Track::parse(&serde_json::json!({"title":"Playlist","uri":"spotify:playlist:p"})).unwrap()];
        s.act(Action::Touch(400,130),t);assert_eq!(s.screen,Screen::PlaylistTracks);
        s.spotify.playlist_tracks.items=vec![crate::spotify::Track::parse(&serde_json::json!({"title":"Track","uri":"spotify:track:t","position":42})).unwrap()];
        s.act(Action::Touch(400,130),t);assert_eq!(s.screen,Screen::Song);
        assert_eq!(s.spotify.pending.front(),Some(&Control::PlayPlaylist("spotify:playlist:p".into(),Some(42))));
    }
    #[test] fn library_pagination_resets_scroll(){
        let t=Instant::now();let mut s=State::new(true);s.spotify.live=true;
        s.act(Action::Touch(400,130),t);s.act(Action::Touch(130,160),t);
        s.spotify.liked.next=Some(20);s.recent_scroll=300;s.act(Action::Touch(617,445),t);
        assert_eq!(s.recent_scroll,0);assert_eq!(s.spotify.liked.request.as_ref().unwrap().offset,20);
    }
    #[test] fn live_recent_does_not_activate_sample_tracks(){
        let t=Instant::now();let mut s=State::new(true);s.spotify.live=true;
        s.act(Action::Touch(400,130),t);s.act(Action::Touch(315,350),t);
        assert_eq!(s.screen,Screen::Recent);assert_eq!(s.hit_test(400,130),None);
        s.act(Action::Scroll(500),t);assert_eq!(s.recent_scroll,0);
    }
    #[test] fn wrap_and_back() {
        let t=Instant::now();let mut s=State::new(true);
        s.act(Action::Rotate(-1),t);assert_eq!(s.selected,5);s.act(Action::Select,t);
        assert_eq!(s.screen,Screen::Settings);s.act(Action::Back,t);
        assert_eq!((s.screen,s.selected),(Screen::Dashboard,5));
    }
    #[test] fn clock_setting() {
        let t=Instant::now();let mut s=State::new(true);
        for a in [Action::Rotate(5),Action::Select,Action::Rotate(1),Action::Select,Action::Select,Action::Select]{s.act(a,t)}
        assert_eq!(s.screen,Screen::ClockSettings);assert!(!s.prefs.hour24);
    }
    #[test] fn pc_setup_redirect_and_resume(){
        let t=Instant::now();let mut s=State::new(true);
        s.act(Action::Touch(165,130),t);assert_eq!(s.screen,Screen::WebSetup);assert!(s.pending_deck);
        s.custom.pc=true;assert!(s.resume_pc_setup());assert_eq!(s.screen,Screen::Deck);
        s.act(Action::Back,t);assert_eq!(s.screen,Screen::Dashboard);
        s.act(Action::Touch(165,130),t);assert_eq!(s.screen,Screen::Deck);
    }
    #[test] fn dashboard_pages_open_apps_and_keep_navigation(){
        let t=Instant::now();let mut s=State::new(true);
        s.custom.config=std::sync::Arc::new(crate::custom::Config::parse(&serde_json::json!({"dashboard":{"enabled":true,"tiles":["deck","spotify","weather","clock","picture","empty"],"extra_pages":[["empty","clock_widget","settings","empty","empty","empty"]]}})));
        assert_eq!(s.slots().len(),8);assert_eq!(s.custom.config.dashboard.tile(0,5),"empty");
        assert_eq!(s.hit_test(760,240),Some(7));
        s.act(Action::DashboardPage(1),t);assert_eq!(s.custom.dashboard_page,1);
        s.act(Action::Touch(400,130),t);assert_eq!(s.screen,Screen::Clock);
        s.act(Action::Back,t);assert_eq!(s.screen,Screen::Dashboard);assert_eq!(s.custom.dashboard_page,1);
        s.act(Action::Touch(635,130),t);assert_eq!(s.screen,Screen::Settings);
        s.act(Action::Back,t);assert_eq!(s.custom.dashboard_page,1);
        s.act(Action::Touch(760,240),t);assert_eq!(s.custom.dashboard_page,0);
        s.act(Action::Touch(38,240),t);assert_eq!(s.custom.dashboard_page,1);
        s.custom.config=std::sync::Arc::new(crate::custom::Config::default());
        s.act(Action::DashboardPage(1),t);
        assert_eq!(s.custom.dashboard_page,0);assert_eq!(s.slots().len(),6);
        assert_eq!(s.hit_test(760,240),None);
    }
    #[test] fn advanced_profile_dashboard_and_power_confirmation(){
        let t=Instant::now();let mut s=State::new(true);s.custom.pc=true;
        s.custom.config=std::sync::Arc::new(crate::custom::Config::parse(&serde_json::json!({"dashboard":{"enabled":true,"tiles":["clock_widget","deck","weather_widget","spotify","pc_widget","settings"]},"pages":[{"buttons":[]},{"profile_app":"notepad","buttons":[{"kind":"power","target":"shutdown"}]}]})));
        s.custom.advanced=serde_json::json!({"version":"0.11.5","foreground":"notepad","running":["notepad"],"power":true});
        s.act(Action::Touch(165,130),t);assert_eq!(s.screen,Screen::Clock);s.act(Action::Back,t);
        s.act(Action::Touch(400,130),t);assert_eq!(s.screen,Screen::Deck);assert_eq!(s.custom.page,1);
        s.act(Action::Touch(112,89),t);assert_eq!(s.screen,Screen::PowerConfirm);assert!(s.custom.pending.is_empty());
        s.act(Action::Back,t);assert!(s.custom.pending.is_empty());
        s.act(Action::Touch(112,89),t);s.act(Action::Touch(400,365),t);
        assert_eq!(s.screen,Screen::Deck);assert_eq!(s.custom.pending.len(),1);
    }
    #[test] fn deck_local_app_returns_to_same_page(){
        let t=Instant::now();let mut s=State::new(true);s.custom.pc=true;
        s.custom.config=std::sync::Arc::new(crate::custom::Config::parse(&serde_json::json!({"pages":[{"buttons":[]},{"buttons":[{},{"kind":"thingy_app","target":"spotify"}]}]})));
        s.act(Action::Touch(165,130),t);assert_eq!(s.screen,Screen::Deck);s.custom.page=1;s.selected=1;s.custom.pc=false;
        s.act(Action::Select,t);assert_eq!(s.screen,Screen::Spotify);
        assert!(s.custom.pending.is_empty());s.act(Action::Back,t);
        assert_eq!((s.screen,s.selected,s.custom.page),(Screen::Deck,1,1));
        s.act(Action::Back,t);assert_eq!(s.screen,Screen::Dashboard);
    }
    #[test] fn app_settings_only_clock_and_weather(){
        let t=Instant::now();let mut s=State::new(true);
        s.act(Action::Touch(633,332),t);s.act(Action::Touch(400,181),t);
        assert_eq!(s.screen,Screen::AppSettings);assert_eq!(s.slots().len(),3);
        assert_eq!(s.hit_test(125,240),None);assert_eq!(s.hit_test(675,240),None);
        s.act(Action::Touch(309,240),t);assert_eq!(s.screen,Screen::ClockSettings);
        s.act(Action::Back,t);s.act(Action::Touch(492,240),t);assert_eq!(s.screen,Screen::WebSetup);
    }
    #[test] fn update_install_requires_confirm(){
        let t=Instant::now();let mut s=State::new(true);s.update.phase="ready".into();
        s.act(Action::Touch(633,332),t);s.act(Action::Touch(400,299),t);
        s.act(Action::Touch(400,435),t);assert_eq!(s.screen,Screen::Updates);
        s.act(Action::Touch(400,400),t);assert_eq!(s.screen,Screen::UpdateConfirm);
        assert_eq!(s.update_request,None);s.act(Action::Back,t);assert_eq!(s.update_request,None);
        s.act(Action::Touch(400,400),t);s.act(Action::Touch(400,365),t);
        assert_eq!(s.update_request,Some("install"));
    }
    #[test] fn settings_controls_and_reset(){
        let t=Instant::now();let mut s=State::new(true);
        s.act(Action::Touch(633,332),t);s.act(Action::Touch(400,122),t);assert!(!s.prefs.dark);
        s.act(Action::Touch(400,240),t);assert_eq!(s.screen,Screen::LanguageSettings);
        s.act(Action::Touch(400,273),t);assert_eq!(s.prefs.language,Language::Dutch);assert_eq!(s.screen,Screen::Settings);
        s.act(Action::Touch(400,355),t);assert_eq!(s.screen,Screen::TimeZoneSettings);
        s.act(Action::Touch(400,169),t);assert_eq!(s.prefs.zone,Zone::Prague);
        s.act(Action::Touch(250,433),t);s.act(Action::Touch(300,378),t);assert!(!s.prefs.dark);
        s.act(Action::Touch(250,433),t);s.act(Action::Touch(500,378),t);assert_eq!(s.prefs,Preferences::default());
        s.act(Action::Touch(490,433),t);assert_eq!(s.screen,Screen::WifiSettings);
        s.act(Action::Touch(738,40),t);assert_eq!(s.screen,Screen::Settings);
    }
    #[test] fn sleep_is_a_setting_and_back_is_top_right(){
        let t=Instant::now();let mut s=State::new(true);
        s.act(Action::Touch(633,332),t);
        assert_eq!(s.hit_test(50,45),None);
        s.act(Action::Touch(550,433),t);
        assert!(s.sleep_requested);assert_eq!(s.screen,Screen::Settings);
        s.sleep_requested=false;
        s.act(Action::Touch(738,40),t);assert_eq!(s.screen,Screen::Dashboard);
    }
    #[test] fn spotify_back_takes_priority() {
        let t=Instant::now();let mut s=State::new(true);
        s.act(Action::Touch(400,130),t);assert_eq!(s.screen,Screen::Spotify);
        s.act(Action::Touch(750,45),t);assert_eq!(s.screen,Screen::Dashboard);
    }
    #[test] fn labels_are_tappable() {
        let t=Instant::now();let mut s=State::new(true);s.act(Action::Touch(165,428),t);
        assert_eq!(s.screen,Screen::Clock);
    }
    #[test] fn preview_does_not_navigate() {
        let t=Instant::now();let mut s=State::new(true);s.act(Action::Preview(165,332),t);
        assert_eq!(s.screen,Screen::Dashboard);assert_eq!(s.selected,3);
        s.act(Action::Tap{start:(165,332),end:(400,332)},t);assert_eq!(s.screen,Screen::Dashboard);
        s.act(Action::Tap{start:(165,332),end:(170,337)},t);assert_eq!(s.screen,Screen::Clock);
    }
    #[test] fn recent_scroll_clamps_and_returns_to_row() {
        let t=Instant::now();let mut s=State::new(true);
        s.act(Action::Touch(400,130),t);s.act(Action::Touch(315,350),t);
        assert_eq!(s.screen,Screen::Recent);s.act(Action::Scroll(10000),t);
        assert_eq!(s.recent_scroll,RECENT_MAX_SCROLL);assert_eq!(s.hit_test(400,130),Some(8));
        s.act(Action::Touch(400,130),t);assert_eq!(s.screen,Screen::Song);s.act(Action::Back,t);
        assert_eq!(s.screen,Screen::Recent);assert_eq!(s.selected,8);assert_eq!(s.recent_scroll,RECENT_MAX_SCROLL);
        s.act(Action::Scroll(-10000),t);assert_eq!(s.recent_scroll,0);
    }
    #[test] fn encoder_scrolls_to_selected_row() {
        let t=Instant::now();let mut s=State::new(true);
        s.act(Action::Touch(400,130),t);s.act(Action::Touch(315,350),t);
        s.act(Action::Rotate(10),t);
        assert_eq!(s.selected,10);assert_eq!(s.recent_scroll,7*RECENT_PITCH);
    }
    #[test] fn non_scrolling_focus_inside_display() {
        for screen in [Screen::Dashboard,Screen::Deck,Screen::Spotify,Screen::Song,Screen::Clock,
            Screen::Settings,Screen::AppSettings,Screen::ClockSettings,Screen::Device,Screen::Weather,Screen::Picture,Screen::LanguageSettings,Screen::TimeZoneSettings,Screen::ResetSettings,Screen::WifiSettings,Screen::WebSetup,Screen::Updates,Screen::UpdateConfirm] {
            for r in screen.slots() {
                assert!(r.x>=0&&r.y>=0&&r.x+r.w as i32<=800&&r.y+r.h as i32<=480,"{screen:?} {r:?}");
            }
        }
    }
}

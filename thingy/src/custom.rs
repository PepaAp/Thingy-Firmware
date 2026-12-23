//! Local browser configuration snapshot and bounded local action spool.
//! No networking or image decoding on the UI input thread.
use crate::preferences::Preferences;
use serde_json::{Value,json};
use std::{fs,path::{Path,PathBuf},sync::Arc,time::{SystemTime,UNIX_EPOCH,Instant,Duration},process::{Child,Command,Stdio}};
#[derive(Clone,Debug)]
pub struct Button{pub label:String,pub show_label:bool,pub kind:String,pub target:String,pub color:(u8,u8,u8),pub icon:String,pub icon_size:u8,pub muted_icon:String,pub muted_color:(u8,u8,u8),pub steam_targets:Vec<String>}
impl Default for Button{fn default()->Self{Self{label:String::new(),show_label:true,kind:"none".into(),target:String::new(),color:(66,66,66),icon:String::new(),icon_size:100,muted_icon:String::new(),muted_color:(180,35,47),steam_targets:Vec::new()}}}
#[derive(Clone,Debug)]
pub struct Page{pub name:String,pub buttons:Vec<Button>}
#[derive(Clone,Debug)]
pub struct Clock{pub layout:String,pub photo:String,pub dim:u8,pub color:(u8,u8,u8),pub date:bool,pub hour:String,pub weather:bool}
#[derive(Clone,Debug)]
pub struct Picture{pub photos:Vec<String>,pub seconds:u64,pub fit:String}
#[derive(Clone,Debug)]
pub struct WeatherConfig{pub photo:String,pub dim:u8,pub color:(u8,u8,u8),pub place:String,pub lat:Option<f64>,pub lon:Option<f64>,pub unit:String}
#[derive(Clone,Debug)]
pub struct Config{pub revision:String,pub pages:Vec<Page>,pub clock:Clock,pub picture:Picture,pub weather:WeatherConfig}
fn str_val(v:&Value,key:&str,default:&str)->String{v[key].as_str().unwrap_or(default).chars().take(512).collect()}
pub fn media(v:&str)->bool{v=="figma"||(v.len()==24&&v.bytes().all(|b|b.is_ascii_digit()||matches!(b,b'a'..=b'f')))}
fn media_val(v:&Value,key:&str)->String{let s=str_val(v,key,"");if media(&s){s}else{String::new()}}
fn color(v:&Value,key:&str,fallback:(u8,u8,u8))->(u8,u8,u8){
    let Some(s)=v[key].as_str()else{return fallback;};
    if s.len()!=7||!s.starts_with('#')||!s.as_bytes()[1..].iter().all(u8::is_ascii_hexdigit){return fallback;}
    let c=u32::from_str_radix(&s[1..],16).unwrap_or(0);((c>>16)as u8,(c>>8)as u8,c as u8)
}
impl Default for Config{fn default()->Self{Self::parse(&Value::Null)}}
impl Config{pub fn parse(v:&Value)->Self{
    let mut pages=Vec::new();
    if let Some(ps)=v["pages"].as_array(){for p in ps.iter().take(8){
        let mut buttons=vec![Button::default();12];
        if let Some(bs)=p["buttons"].as_array(){for (i,b) in bs.iter().take(12).enumerate(){
            let kind=str_val(b,"kind","none");let target=str_val(b,"target","");
            let steam_targets=if kind=="steam"{vec![target.clone()]}else if kind=="macro"{
                b["steps"].as_array().into_iter().flatten().filter(|x|x["kind"].as_str()==Some("steam")).take(12).map(|x|str_val(x,"target","")).collect()
            }else{Vec::new()};
            buttons[i]=Button{label:str_val(b,"label",""),show_label:b["show_label"].as_bool().unwrap_or(true),kind,target,color:color(b,"color",(66,66,66)),icon:media_val(b,"icon"),icon_size:b["icon_size"].as_u64().unwrap_or(100).clamp(25,100) as u8,muted_icon:media_val(b,"muted_icon"),muted_color:color(b,"muted_color",(180,35,47)),steam_targets};
        }}
        pages.push(Page{name:str_val(p,"name","Page"),buttons});
    }}
    if pages.is_empty(){pages.push(Page{name:"Main".into(),buttons:vec![Button::default();12]});}
    let c=&v["clock"];let p=&v["picture"];let w=&v["weather"];
    Self{revision:str_val(v,"revision","initial"),pages,clock:Clock{layout:str_val(c,"layout","plain"),photo:media_val(c,"photo"),
        dim:c["dim"].as_u64().unwrap_or(30).min(80) as u8,color:color(c,"color",(255,255,255)),date:c["date"].as_bool().unwrap_or(true),hour:str_val(c,"hour","device"),weather:c["weather"].as_bool().unwrap_or(false)},
        picture:Picture{photos:p["photos"].as_array().into_iter().flatten().filter_map(|x|x.as_str()).filter(|x|media(x)).take(30).map(str::to_owned).collect(),
            seconds:p["seconds"].as_u64().unwrap_or(15).clamp(5,300),fit:str_val(p,"fit","cover")},
        weather:WeatherConfig{photo:media_val(w,"photo"),dim:w["dim"].as_u64().unwrap_or(45).min(80) as u8,color:color(w,"color",(255,255,255)),place:str_val(w,"place",""),
            lat:w["lat"].as_f64(),lon:w["lon"].as_f64(),unit:str_val(w,"unit","C")}}
}}
#[derive(Clone,Debug)]
pub struct Weather{pub temp:f64,pub feels:f64,pub humidity:f64,pub wind:f64,pub code:u64,pub fetched:u64}
impl Weather{
    fn parse(v:&Value,w:&WeatherConfig)->Option<Self>{
        if w.lat.is_none()||w.lon.is_none()||v["lat"].as_f64()!=w.lat||v["lon"].as_f64()!=w.lon{return None;}
        Some(Self{temp:v["temperature_2m"].as_f64()?,feels:v["apparent_temperature"].as_f64()?,humidity:v["relative_humidity_2m"].as_f64()?,wind:v["wind_speed_10m"].as_f64()?,code:v["weather_code"].as_u64()?,fetched:v["fetched"].as_u64()?})
    }
    pub fn temperature(&self,unit:&str,value:f64)->String{if unit=="F"{format!("{:.0} °F",value*1.8+32.)}else{format!("{:.0} °C",value)}}
    pub fn condition(&self,l:crate::preferences::Language)->&'static str{match self.code{
        0=>l.tr("Clear","Jasno","Helder"),1|2=>l.tr("Partly cloudy","Polojasno","Half bewolkt"),3=>l.tr("Cloudy","Zataženo","Bewolkt"),
        45|48=>l.tr("Fog","Mlha","Mist"),51..=57=>l.tr("Drizzle","Mrholení","Motregen"),61..=67|80..=82=>l.tr("Rain","Déšť","Regen"),
        71..=77|85..=86=>l.tr("Snow","Sníh","Sneeuw"),95..=99=>l.tr("Thunderstorm","Bouřka","Onweer"),_=>l.tr("Weather","Počasí","Weer")}}
    pub fn stale(&self)->bool{epoch().saturating_sub(self.fetched)>1800}
}
pub fn epoch()->u64{SystemTime::now().duration_since(UNIX_EPOCH).unwrap_or_default().as_secs()}
fn read(path:&Path)->Value{fs::read(path).ok().filter(|v|v.len()<256*1024).and_then(|v|serde_json::from_slice(&v).ok()).unwrap_or_default()}
#[derive(Clone,Copy,Debug,PartialEq,Eq)]
pub struct AudioEndpoint{pub muted:bool,pub volume:u8}
impl AudioEndpoint{fn parse(v:&Value)->Option<Self>{Some(Self{muted:v["muted"].as_bool()?,volume:v["volume"].as_u64()?.min(100) as u8})}}
pub fn audio_capture(target:&str)->Option<bool>{match target{"speaker_mute"|"volume_up"|"volume_down"=>Some(false),"mic_mute"|"mic_up"|"mic_down"=>Some(true),_=>None}}
impl Button{
    pub fn display_label(&self)->&str{
        if !self.label.is_empty(){return &self.label;}
        match (self.kind.as_str(),self.target.as_str()){
            ("thingy_app","spotify")=>"Spotify",("thingy_app","clock")=>"Clock",("thingy_app","weather")=>"Weather",("thingy_app","picture")=>"Picture Frame",
            ("audio","speaker_mute")=>"Mute PC",("audio","volume_up")=>"Volume +",("audio","volume_down")=>"Volume -",
            ("audio","mic_mute")=>"Mute mic",("audio","mic_up")=>"Mic +",("audio","mic_down")=>"Mic -",_=>""
        }
    }
    pub fn mute_toggle(&self)->bool{self.kind=="audio"&&matches!(self.target.as_str(),"speaker_mute"|"mic_mute")}
    pub fn icon_pixels(&self)->u32{125*u32::from(self.icon_size.clamp(25,100))/100}
    pub fn appearance(&self,muted:Option<bool>)->(&str,(u8,u8,u8)){
        if self.mute_toggle()&&muted==Some(true){(if self.muted_icon.is_empty(){&self.icon}else{&self.muted_icon},self.muted_color)}
        else{(&self.icon,self.color)}
    }
}
#[derive(Clone,Debug)]
pub struct Model{
    pub config:Arc<Config>,pub page:usize,pub photo:usize,pub pin:String,pub port:u16,pub pc:bool,pub macro_supported:bool,pub macro_busy:bool,pub steam_supported:bool,pub steam_ids:Vec<String>,pub audio_supported:bool,pub speaker:Option<AudioEndpoint>,pub microphone:Option<AudioEndpoint>,pub weather:Option<Weather>,
    pub pending:Vec<(usize,usize,String)>,pub photo_until:Option<Instant>,
}
impl Default for Model{fn default()->Self{Self{config:Arc::new(Config::default()),page:0,photo:0,pin:String::new(),port:8080,pc:false,macro_supported:false,macro_busy:false,steam_supported:false,steam_ids:Vec::new(),audio_supported:false,speaker:None,microphone:None,weather:None,pending:Vec::new(),photo_until:None}}}
impl Model{
    pub fn load(&mut self,dir:&Path)->bool{
        let mut changed=false;let value=read(&dir.join("custom.json"));
        let revision=str_val(&value,"revision","initial");
        if revision!=self.config.revision{
            self.config=Arc::new(Config::parse(&value));self.page=self.page.min(self.config.pages.len()-1);self.photo=0;self.photo_until=None;changed=true;
        }
        let info=read(&dir.join("editor-info.json"));
        let pin=str_val(&info,"pin","");let port=info["port"].as_u64().unwrap_or(8080).clamp(1,65535) as u16;
        if pin!=self.pin||port!=self.port{self.pin=pin;self.port=port;changed=true;}
        let pc_status=read(&dir.join("pc-status.json"));
        let pc=epoch().saturating_sub(pc_status["last"].as_u64().unwrap_or(0))<8;
        let macro_supported=pc&&pc_status["macro_supported"].as_bool().unwrap_or(false);
        let macro_busy=pc&&pc_status["macro_busy"].as_bool().unwrap_or(false);
        let steam_supported=pc&&pc_status["steam_supported"].as_bool().unwrap_or(false);
        let steam_ids:Vec<String>=if steam_supported{pc_status["steam_ids"].as_array().into_iter().flatten().filter_map(|x|x.as_str()).take(1000).map(str::to_owned).collect()}else{Vec::new()};
        if steam_supported!=self.steam_supported||steam_ids!=self.steam_ids{self.steam_supported=steam_supported;self.steam_ids=steam_ids;changed=true;}
        if pc!=self.pc||macro_supported!=self.macro_supported||macro_busy!=self.macro_busy{
            self.pc=pc;self.macro_supported=macro_supported;self.macro_busy=macro_busy;changed=true;
        }
        let audio_supported=pc&&pc_status["audio_supported"].as_bool().unwrap_or(false);
        let speaker=if audio_supported{AudioEndpoint::parse(&pc_status["audio"]["speaker"])}else{None};
        let microphone=if audio_supported{AudioEndpoint::parse(&pc_status["audio"]["microphone"])}else{None};
        if audio_supported!=self.audio_supported||speaker!=self.speaker||microphone!=self.microphone{
            self.audio_supported=audio_supported;self.speaker=speaker;self.microphone=microphone;changed=true;
        }
        let weather=Weather::parse(&read(&dir.join("weather-cache.json")),&self.config.weather);
        if weather.as_ref().map(|w|w.fetched)!=self.weather.as_ref().map(|w|w.fetched)||changed{self.weather=weather;changed=true;}
        changed
    }
    pub fn picture_tick(&mut self,now:Instant,visible:bool)->bool{
        if !visible{self.photo_until=None;return false;}
        if self.config.picture.photos.len()<2{return false;}
        if self.photo_until.is_none(){self.photo_until=Some(now+Duration::from_secs(self.config.picture.seconds));return false;}
        if self.photo_until.is_some_and(|t|now>=t){self.photo=(self.photo+1)%self.config.picture.photos.len();self.photo_until=Some(now+Duration::from_secs(self.config.picture.seconds));return true;}false
    }
    pub fn audio_endpoint(&self,target:&str)->Option<AudioEndpoint>{
        if !self.pc||!self.audio_supported{return None;}
        match audio_capture(target)?{true=>self.microphone,false=>self.speaker}
    }
    pub fn press(&mut self,i:usize)->&'static str{
        if i>=12{return "";}
        let b=&self.config.pages[self.page].buttons[i];
        match b.kind.as_str(){
            "page"=>{if let Ok(p)=b.target.parse::<usize>(){if p<self.config.pages.len(){self.page=p;}}""},
            "audio"=>{
                if !self.pc{"PC companion offline"}else if !self.audio_supported{"Update Windows companion"}
                else if self.audio_endpoint(&b.target).is_none(){"Audio device unavailable"}
                else if self.macro_busy{"Macro running"}else{if self.pending.len()<16{self.pending.push((self.page,i,self.config.revision.clone()));}""}
            },
            "url"|"app"|"hotkey"|"macro"|"steam"=>{
                if !self.pc{"PC companion offline"}else if b.kind=="macro"&&!self.macro_supported{"Update Windows companion"}
                else if !b.steam_targets.is_empty()&&!self.steam_supported{"Update Windows companion"}
                else if b.steam_targets.iter().any(|id|!self.steam_ids.contains(id)){"Steam game not installed"}
                else if self.macro_busy{"Macro running"}else{if self.pending.len()<16{self.pending.push((self.page,i,self.config.revision.clone()));}""}
            },
            _=>"Console action not configured",
        }
    }
}
pub struct Service{child:Option<Child>,dir:PathBuf,seq:u64}
impl Service{
    pub fn start()->Option<Self>{
        let dir=Preferences::config_dir()?;let _=fs::create_dir_all(&dir);let _=fs::remove_file(dir.join("editor-info.json"));let _=fs::remove_file(dir.join("pc-status.json"));
        let child=Command::new("python3").arg("tools/config_server.py").stdin(Stdio::null()).spawn().map_err(|e|eprintln!("Editor could not start: {e}")).ok();
        Some(Self{child,dir,seq:0})
    }
    pub fn dir(&self)->&Path{&self.dir}
    pub fn flush(&mut self,m:&mut Model){
        let dir=self.dir.join("deck-actions");if fs::create_dir_all(&dir).is_err(){m.pending.clear();return;}
        for (page,button,revision) in m.pending.drain(..){
            // Unique names, atomic publication; cap spool when companion is offline.
            if fs::read_dir(&dir).map(|d|d.take(33).count()).unwrap_or(33)>=32{break;}
            self.seq+=1;let name=format!("{:020}-{:010}-{:010}",epoch(),std::process::id(),self.seq);
            let final_path=dir.join(format!("{name}.json"));let tmp=dir.join(format!(".{name}.tmp"));
            if fs::write(&tmp,json!({"page":page,"button":button,"revision":revision,"at":epoch()}).to_string()).is_ok(){let _=fs::rename(&tmp,final_path);}else{let _=fs::remove_file(tmp);}
        }
    }
}
impl Drop for Service{fn drop(&mut self){if let Some(mut c)=self.child.take(){let _=c.kill();let _=c.wait();}}}
#[cfg(test)]mod tests{
    use super::*;
    #[test]fn page_actions_and_offline(){let mut m=Model::default();m.config=Arc::new(Config::parse(&json!({"pages":[{"buttons":[{"kind":"page","target":"1"}]},{"buttons":[{"kind":"url","target":"https://example.com"}]}]})));assert_eq!(m.press(0),"");assert_eq!(m.page,1);assert_eq!(m.press(0),"PC companion offline");m.pc=true;assert_eq!(m.press(0),"");assert_eq!(m.pending.len(),1);}
    #[test]fn macro_and_title(){
        let mut m=Model::default();m.config=Arc::new(Config::parse(&json!({"pages":[{"buttons":[
            {"kind":"macro","label":"Work","show_label":false},{"kind":"app","label":"Browser"}]}]})));
        assert!(!m.config.pages[0].buttons[0].show_label);assert!(m.config.pages[0].buttons[1].show_label);
        m.pc=true;assert_eq!(m.press(0),"Update Windows companion");
        m.macro_supported=true;assert_eq!(m.press(0),"");assert_eq!(m.pending.len(),1);
        m.macro_busy=true;assert_eq!(m.press(1),"Macro running");assert_eq!(m.pending.len(),1);
    }
    #[test]fn steam_actions(){
        let mut m=Model::default();m.config=Arc::new(Config::parse(&json!({"pages":[{"buttons":[
            {"kind":"steam","target":"440"},{"kind":"macro","steps":[{"kind":"steam","target":"440"}]}]}]})));
        assert_eq!(m.press(0),"PC companion offline");m.pc=true;m.macro_supported=true;
        assert_eq!(m.press(0),"Update Windows companion");m.steam_supported=true;
        assert_eq!(m.press(0),"Steam game not installed");assert_eq!(m.press(1),"Steam game not installed");
        m.steam_ids=vec!["440".into()];assert_eq!(m.press(0),"");assert_eq!(m.press(1),"");assert_eq!(m.pending.len(),2);
    }
    #[test]fn audio_state_and_size(){
        let mut m=Model::default();m.config=Arc::new(Config::parse(&json!({"pages":[{"buttons":[
            {"kind":"audio","target":"mic_mute","icon_size":60,"muted_color":"#ff0000","icon":"aaaaaaaaaaaaaaaaaaaaaaaa","muted_icon":"bbbbbbbbbbbbbbbbbbbbbbbb"},
            {"kind":"audio","target":"volume_up","icon_size":0}]}]})));
        let b=m.config.pages[0].buttons[0].clone();
        assert_eq!(b.icon_pixels(),75);assert_eq!(m.config.pages[0].buttons[1].icon_size,25);
        assert_eq!(m.config.pages[0].buttons[2].icon_size,100);
        assert_eq!(b.appearance(Some(true)),("bbbbbbbbbbbbbbbbbbbbbbbb",(255,0,0)));
        assert_eq!(b.appearance(Some(false)),("aaaaaaaaaaaaaaaaaaaaaaaa",(66,66,66)));
        assert_eq!(b.appearance(None),b.appearance(Some(false)));
        assert_eq!(m.press(0),"PC companion offline");m.pc=true;
        assert_eq!(m.press(0),"Update Windows companion");m.audio_supported=true;
        assert_eq!(m.press(0),"Audio device unavailable");m.microphone=Some(AudioEndpoint{muted:true,volume:50});
        assert_eq!(m.audio_endpoint("mic_mute").unwrap().muted,true);
        assert_eq!(m.press(0),"");assert_eq!(m.pending.len(),1);
        assert_eq!(m.press(1),"Audio device unavailable");
        m.pc=false;assert!(m.audio_endpoint("mic_mute").is_none());
    }
    #[test]fn bounded_media(){assert!(media("figma"));assert!(!media("../x"));assert!(!media("12345678901234567890123z"));assert_eq!(Config::default().pages[0].buttons.len(),12);}
}

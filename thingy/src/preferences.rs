//! User preferences are separate from the Spotify OAuth token and OS settings.
use chrono::{DateTime,FixedOffset,Local,Utc};
use serde_json::{json,Value};
use std::{env,fs,io,path::{Path,PathBuf}};

#[derive(Debug,Clone,Copy,PartialEq,Eq)]
pub enum Language{English,Czech,Dutch}
impl Language {
    pub const ALL:[Self;3]=[Self::English,Self::Czech,Self::Dutch];
    pub fn id(self)->&'static str{match self{Self::English=>"en",Self::Czech=>"cs",Self::Dutch=>"nl"}}
    pub fn label(self)->&'static str{match self{Self::English=>"English",Self::Czech=>"Čeština",Self::Dutch=>"Nederlands"}}
    pub fn tr<'a>(self,en:&'a str,cs:&'a str,nl:&'a str)->&'a str{match self{Self::English=>en,Self::Czech=>cs,Self::Dutch=>nl}}
    pub fn message<'a>(self,msg:&'a str)->&'a str{match msg {
        "Cannot start playback"=>self.tr("Cannot start playback","Přehrávání nelze spustit","Afspelen kan niet worden gestart"),
        "Spotify preview - offline"=>self.tr("Spotify preview - offline","Náhled Spotify - offline","Spotify-voorbeeld - offline"),
        "Steam game not installed"=>self.tr("Steam game not installed","Hra není nainstalována","Steam-game niet geïnstalleerd"),
        "Macro running"=>self.tr("Macro running","Makro běží","Macro wordt uitgevoerd"),
        "Update Windows companion"=>self.tr("Update Windows companion","Aktualizujte Windows companion","Update Windows-companion"),
        "Audio device unavailable"=>self.tr("Audio device unavailable","Zvukové zařízení není dostupné","Audioapparaat niet beschikbaar"),
        "PC companion offline"=>self.tr("PC companion offline","PC není připojeno","PC niet verbonden"),
        "Console action not configured"=>self.tr("Console action not configured","Akce není nastavena","Console-actie niet ingesteld"),
        "Search: coming next"=>self.tr("Search: coming next","Vyhledávání připravujeme","Zoeken komt later"),
        "Start Spotify on a device"=>self.tr("Start Spotify on a device","Spusťte Spotify na zařízení","Start Spotify op een apparaat"),
        "Playback demo, no audio"=>self.tr("Playback demo, no audio","Ukázka bez zvuku","Afspeeldemo zonder geluid"),
        "Demo playback - no audio"=>self.tr("Demo playback - no audio","Ukázka bez zvuku","Afspeeldemo zonder geluid"),
        "Demo paused"=>self.tr("Demo paused","Ukázka pozastavena","Demo gepauzeerd"),
        "Open Spotify on your phone or PC"=>self.tr("Open Spotify on your phone or PC","Otevřete Spotify na telefonu nebo PC","Open Spotify op je telefoon of pc"),
        "Spotify device does not allow remote control"=>self.tr("Spotify device does not allow remote control","Zařízení neumožňuje vzdálené ovládání","Spotify-apparaat laat geen afstandsbediening toe"),
        "Device does not support remote volume"=>self.tr("Device does not support remote volume","Zařízení nepodporuje vzdálenou hlasitost","Apparaat ondersteunt geen volumeregeling op afstand"),
        "Action unavailable on current playback"=>self.tr("Action unavailable on current playback","Akce není dostupná při přehrávání","Actie niet beschikbaar bij dit afspelen"),
        "Spotify worker stopped"=>self.tr("Spotify worker stopped","Služba Spotify se zastavila","Spotify-service gestopt"),
        "Loading..."=>self.tr("Loading...","Načítání...","Laden..."),
        "No items"=>self.tr("No items","Žádné položky","Geen items"),
        _=>msg,
    }}

}
#[derive(Debug,Clone,Copy,PartialEq,Eq)]
pub enum Zone{System,Prague,Brussels,Amsterdam,London,NewYork,Tokyo}
impl Zone{
    pub const ALL:[Self;7]=[Self::System,Self::Prague,Self::Brussels,Self::Amsterdam,Self::London,Self::NewYork,Self::Tokyo];
    pub fn id(self)->&'static str{match self{
        Self::System=>"system",Self::Prague=>"Europe/Prague",Self::Brussels=>"Europe/Brussels",Self::London=>"Europe/London",
        Self::NewYork=>"America/New_York",Self::Amsterdam=>"Europe/Amsterdam",Self::Tokyo=>"Asia/Tokyo"}}
    pub fn label(self,lang:Language)->&'static str{match self{
        Self::System=>lang.tr("System","Systém","Systeem"),Self::Prague=>lang.tr("Prague","Praha","Praag"),
        Self::Brussels=>lang.tr("Brussels","Brusel","Brussel"),Self::London=>lang.tr("London","Londýn","Londen"),
        Self::NewYork=>"New York",Self::Amsterdam=>"Amsterdam",Self::Tokyo=>lang.tr("Tokyo","Tokio","Tokio")}}
    fn at(self,utc:DateTime<Utc>)->DateTime<FixedOffset>{
        if self==Self::System {return utc.with_timezone(&Local).fixed_offset();}
        // IDs are compiled-in, never passed to a shell or used to change the system clock.
        match self.id().parse::<chrono_tz::Tz>(){Ok(tz)=>utc.with_timezone(&tz).fixed_offset(),Err(_)=>utc.with_timezone(&Local).fixed_offset()}
    }
}
#[derive(Debug,Clone,Copy,PartialEq,Eq)]
pub struct Preferences{pub dark:bool,pub language:Language,pub zone:Zone,pub hour24:bool}
impl Default for Preferences{fn default()->Self{Self{dark:true,language:Language::English,zone:Zone::System,hour24:true}}}
impl Preferences{
    pub fn config_dir()->Option<PathBuf>{env::var_os("XDG_CONFIG_HOME").filter(|p|!p.is_empty()).map(PathBuf::from)
        .or_else(||env::var_os("HOME").map(|h|PathBuf::from(h).join(".config"))).map(|p|p.join("thingy"))}
    pub fn load()->Self{Self::config_dir().map(|p|Self::load_from(&p)).unwrap_or_default()}
    fn load_from(dir:&Path)->Self{
        let mut p=Self::default();
        // Migrate old 24h preference without changing or touching Spotify credentials.
        if let Ok(value)=fs::read_to_string(dir.join("clock24")){p.hour24=value.trim()!="0";}
        if let Ok(data)=fs::read_to_string(dir.join("preferences.json")){
            if let Ok(v)=serde_json::from_str::<Value>(&data){
                if let Some(b)=v["dark"].as_bool(){p.dark=b;}
                if let Some(b)=v["hour24"].as_bool(){p.hour24=b;}
                if let Some(lang)=Language::ALL.into_iter().find(|l|Some(l.id())==v["language"].as_str()){p.language=lang;}
                if let Some(zone)=Zone::ALL.into_iter().find(|z|Some(z.id())==v["timezone"].as_str()){p.zone=zone;}
            }else{eprintln!("Invalid Thingy preferences; using defaults and legacy clock setting");}
        }
        p
    }
    pub fn save(self)->io::Result<()>{
        match Self::config_dir(){Some(dir)=>self.save_to(&dir),None=>Err(io::Error::new(io::ErrorKind::NotFound,"No config directory"))}
    }
    fn save_to(self,dir:&Path)->io::Result<()>{
        fs::create_dir_all(dir)?;
        let tmp=dir.join(format!(".preferences-{}.tmp",std::process::id()));
        let target=dir.join("preferences.json");
        let body=json!({"version":1,"dark":self.dark,"language":self.language.id(),"timezone":self.zone.id(),"hour24":self.hour24});
        let data=serde_json::to_string_pretty(&body).map_err(io::Error::other)?;
        let result=fs::write(&tmp,format!("{data}\n")).and_then(|_|fs::rename(&tmp,target));
        if result.is_err(){let _=fs::remove_file(tmp);}
        result
    }
    pub fn now(self)->DateTime<FixedOffset>{self.zone.at(Utc::now())}
    pub fn time(self)->String{self.now().format(if self.hour24{"%H:%M"}else{"%I:%M %p"}).to_string()}
    pub fn appearance(self)->&'static str{match (self.dark,self.language){
        (true,Language::English)=>"dark-en",(false,Language::English)=>"light-en",
        (true,Language::Czech)=>"dark-cs",(false,Language::Czech)=>"light-cs",(true,Language::Dutch)=>"dark-nl",(false,Language::Dutch)=>"light-nl"}}
}
#[cfg(test)]
mod tests{
    use super::*;
    #[test]fn migrate_and_roundtrip(){
        let dir=env::temp_dir().join(format!("thingy-prefs-test-{}",std::process::id()));
        let _=fs::remove_dir_all(&dir);fs::create_dir_all(&dir).unwrap();
        fs::write(dir.join("clock24"),"0\n").unwrap();fs::write(dir.join("spotify.json"),"preserve").unwrap();
        let mut p=Preferences::load_from(&dir);assert!(!p.hour24);
        p.dark=false;p.language=Language::Czech;p.zone=Zone::Prague;p.save_to(&dir).unwrap();
        assert_eq!(Preferences::load_from(&dir),p);
        assert_eq!(fs::read_to_string(dir.join("spotify.json")).unwrap(),"preserve");
        fs::write(dir.join("preferences.json"),r#"{"dark":false,"language":"invalid","timezone":"nope"}"#).unwrap();
        let p=Preferences::load_from(&dir);assert!(!p.dark);assert_eq!(p.language,Language::English);assert_eq!(p.zone,Zone::System);
        fs::remove_dir_all(dir).unwrap();
    }
    #[test]fn timezone_has_dst(){
        let winter=DateTime::parse_from_rfc3339("2026-01-01T12:00:00Z").unwrap().with_timezone(&Utc);
        let summer=DateTime::parse_from_rfc3339("2026-07-01T12:00:00Z").unwrap().with_timezone(&Utc);
        assert_eq!(Zone::Prague.at(winter).format("%H:%M").to_string(),"13:00");
        assert_eq!(Zone::Prague.at(summer).format("%H:%M").to_string(),"14:00");
    }
}

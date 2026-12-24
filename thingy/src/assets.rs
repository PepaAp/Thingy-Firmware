//! Shared asset dependency plan used for staged loading and focus rendering.
//! Keep the first frame small, but ensure each incoming scene is complete
//! before starting a transition. All SDL texture uploads stay on the UI thread.
use crate::state::{Screen,RECENT_COUNT};

pub const RECENT_ROW_KEYS:[&str;RECENT_COUNT]=[
    "recent_row_0","recent_row_1","recent_row_2","recent_row_3",
    "recent_row_4","recent_row_5","recent_row_6","recent_row_7",
    "recent_row_8","recent_row_9","recent_row_10","recent_row_11",
];

// First-level apps before their child screens.
pub const SCREEN_ORDER:[Screen;23]=[
    Screen::Dashboard,Screen::Clock,Screen::Spotify,Screen::Deck,
    Screen::Settings,Screen::Weather,Screen::Picture,Screen::Song,
    Screen::Recent,Screen::Liked,Screen::Playlists,Screen::PlaylistTracks,Screen::AppSettings,Screen::ClockSettings,Screen::Device,Screen::LanguageSettings,Screen::TimeZoneSettings,Screen::ResetSettings,Screen::WifiSettings,Screen::WebSetup,Screen::Updates,Screen::UpdateConfirm,Screen::PowerConfirm,
];

pub fn focus_key(w:u32,h:u32)->Option<&'static str>{
    Some(match (w,h) {
        (154,154)=>"focus_154x154",(137,137)=>"focus_137x137",(165,165)=>"focus_165x165",
        (362,362)=>"focus_362x362",(383,54)=>"focus_383x54",(108,48)=>"focus_108x48",
        (189,48)=>"focus_189x48",(542,79)=>"focus_542x79",(56,48)=>"focus_56x48",
        (60,60)=>"focus_60x60",(72,72)=>"focus_72x72",
        _=>return None,
    })
}

pub fn screen_keys(screen:Screen)->Result<Vec<&'static str>,String>{
    let mut keys=vec![screen.asset()];
    // Dashboard cannot produce a toast. Every other screen gets the atlas
    // proactively, even if a particular visit never displays a toast.
    if screen!=Screen::Dashboard {keys.push("font_17");}
    match screen {
        Screen::Clock=>keys.extend(["font_128","font_64","font_32","font_20","font_16"]),
        Screen::Deck=>keys.extend(["font_15","font_24","font_20","font_32"]),
        Screen::Weather=>keys.extend(["font_64","font_40","font_32","font_24","font_20","font_16"]),
        Screen::Picture|Screen::WebSetup|Screen::Updates|Screen::UpdateConfirm|Screen::PowerConfirm=>keys.extend(["font_40","font_24","font_32","font_20"]),
        Screen::Spotify=>keys.extend(["font_20","font_15","font_24","play","pause","progress_cap","skip_previous","skip_next","player_scrim","slider_dot","heart_outline","heart_filled"]),
        Screen::Song=>keys.extend(["font_20","font_15","font_24","font_32","play","pause","progress_cap","slider_dot","heart_outline","heart_filled"]),
        Screen::Liked|Screen::Playlists|Screen::PlaylistTracks=>keys.extend(["font_15","font_20","font_24","track_thumb_placeholder","playlist_thumb_placeholder"]),
        Screen::Recent=>{keys.extend(["font_20","font_24","track_thumb_placeholder"]);keys.extend(RECENT_ROW_KEYS);},
        Screen::ClockSettings=>keys.extend(["toggle_on","toggle_off"]),
        Screen::Settings=>keys.extend(["toggle_on","toggle_off","font_15"]),
        Screen::LanguageSettings|Screen::TimeZoneSettings=>keys.extend(["radio_on","radio_off"]),
        _=>{},
    }
    let slots=screen.slots();
    if slots.len()>1 {
        for slot in slots {
            let key=focus_key(slot.w,slot.h).ok_or("Unknown focus size")?;
            if !keys.contains(&key){keys.push(key);}
        }
    }
    Ok(keys)
}

#[cfg(test)]
mod tests{
    use super::*;
    use std::{collections::BTreeSet,path::Path};
    #[test]
    fn dashboard_only_two(){
        assert_eq!(screen_keys(Screen::Dashboard).unwrap(),vec!["dashboard","focus_154x154"]);
    }
    #[test]
    fn all_screen_dependencies_exist(){
        let root=Path::new(env!("CARGO_MANIFEST_DIR")).join("assets/runtime");
        let mut keys=BTreeSet::new();
        for screen in SCREEN_ORDER {
            for key in screen_keys(screen).unwrap(){
                assert!(root.join(format!("{key}.png")).is_file(),"{screen:?}: {key}");
                if key.starts_with("font_"){assert!(root.join(format!("{key}.tsv")).is_file());}
                keys.insert(key);
            }
        }
        // Every rendered key is covered, including the 12 scrollable rows.
        assert!(keys.len()>=57);
        for key in RECENT_ROW_KEYS{assert!(keys.contains(&key));}
    }
}

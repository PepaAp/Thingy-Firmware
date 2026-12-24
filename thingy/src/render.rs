use crate::spotify::{Visuals,Thumbnail,THUMB_SIZE};
use crate::assets::{self,SCREEN_ORDER,RECENT_ROW_KEYS};
use crate::state::{Screen,Slot,State,RECENT_TOP,RECENT_BOTTOM,RECENT_COUNT,RECENT_PITCH,RECENT_MAX_SCROLL};
use chrono::Datelike;
use crate::preferences::{Preferences,Language,Zone};
use sdl2::{image::LoadTexture,pixels::{Color,PixelFormatEnum},rect::Rect,render::{BlendMode,Texture,TextureCreator,WindowCanvas},video::WindowContext};
use std::{collections::{BTreeSet,HashMap,VecDeque},fs,path::{Path,PathBuf}};

#[derive(Clone,Copy)] struct Glyph {x:i32,y:i32,w:u32,h:u32,advance:f32,pad:i32}
struct Atlas<'a> {tex:Texture<'a>,glyphs:HashMap<char,Glyph>}
#[derive(Clone,Copy)] enum Align {Left,Center,Right}

pub struct Renderer<'a> {
    textures:HashMap<String,Texture<'a>>,
    fonts:HashMap<u16,Atlas<'a>>,
    tc:&'a TextureCreator<WindowContext>,
    root:PathBuf,
    pending:VecDeque<String>,
    total:usize,
    appearance:&'static str,
    offset:i32,
    spotify_key:String,
    spotify_cover:Option<Texture<'a>>,
    thumbnails:VecDeque<(String,Texture<'a>)>,
    custom_textures:VecDeque<(String,Texture<'a>)>,
}
impl<'a> Renderer<'a>{
    pub fn new(tc:&'a TextureCreator<WindowContext>,root:&Path,eager:bool,prefs:Preferences)->Result<Self,String>{
        let mut available=BTreeSet::new();
        for entry in fs::read_dir(root).map_err(|e|format!("{}: {e}",root.display()))?{
            let path=entry.map_err(|e|e.to_string())?.path();
            if path.extension().and_then(|s|s.to_str())!=Some("png"){continue;}
            let key=path.file_stem().and_then(|s|s.to_str()).ok_or("Malformed asset name")?.to_owned();
            available.insert(key);
        }
        let total=available.len();
        let mut pending=VecDeque::new();
        let mut seen=BTreeSet::new();
        // Validate the catalog before rendering, and order by screen dependency.
        for screen in SCREEN_ORDER{
            for key in assets::screen_keys(screen)?{
                if !available.contains(key){return Err(format!("Missing texture: {key}"));}
                if key.starts_with("font_")&&!root.join(format!("{key}.tsv")).is_file(){
                    return Err(format!("Missing atlas metadata: {key}"));
                }
                if seen.insert(key.to_owned()){pending.push_back(key.to_owned());}
            }
        }
        // Preserve the original eager asset set, including unused focus sprites.
        for key in available{
            if seen.insert(key.clone()){pending.push_back(key);}
        }
        let mut r=Self{textures:HashMap::new(),fonts:HashMap::new(),tc,root:root.to_path_buf(),pending,total,appearance:prefs.appearance(),offset:0,spotify_key:String::new(),spotify_cover:None,thumbnails:VecDeque::new(),custom_textures:VecDeque::new()};
        if eager {while r.prefetch_one()? {}} else {r.ensure_screen(Screen::Dashboard)?;}
        Ok(r)
    }
    pub fn total(&self)->usize{self.total}
    pub fn loaded(&self)->usize{self.total-self.pending.len()}
    pub fn all_ready(&self)->bool{self.pending.is_empty()}
    /// One PNG decode and texture upload. Always called on the SDL main thread.
    pub fn prefetch_one(&mut self)->Result<bool,String>{
        match self.pending.front().cloned(){
            Some(key)=>self.load(&key),
            None=>Ok(false),
        }
    }
    /// Resolve a complete scene before rendering or starting its animation.
    pub fn ensure_screen(&mut self,screen:Screen)->Result<usize,String>{
        if self.all_ready(){return Ok(0);}
        let mut count=0;
        for key in assets::screen_keys(screen)?{
            if self.load(key)?{count+=1;}
        }
        Ok(count)
    }
    fn themed(key:&str)->bool{
        matches!(key,"dashboard"|"deck"|"clock"|"settings"|"app_settings"|"clock_settings"|"device"|"language_settings"|"timezone_settings"|"reset_settings"|"wifi_settings")
    }
    pub fn set_appearance(&mut self,prefs:Preferences)->Result<(),String>{
        if self.appearance==prefs.appearance(){return Ok(());}
        self.appearance=prefs.appearance();
        // Keep only one set of theme backgrounds in GPU memory. Reload the
        // visible screen on demand; prefetch remaining backgrounds at idle.
        let loaded:Vec<String>=self.textures.keys().filter(|k|Self::themed(k)).cloned().collect();
        for key in loaded{
            self.textures.remove(&key);self.pending.push_back(key);
        }
        Ok(())
    }
    fn load(&mut self,key:&str)->Result<bool,String>{
        // All required assets were checked against the catalog in new().
        if !self.pending.iter().any(|k|k.as_str()==key){return Ok(false);}
        let path=if Self::themed(key){self.root.join("appearance").join(self.appearance).join(format!("{key}.png"))}else{self.root.join(format!("{key}.png"))};
        let tc=self.tc;
        let mut tex=tc.load_texture(&path).map_err(|e|format!("{}: {e}",path.display()))?;
        tex.set_blend_mode(BlendMode::Blend);
        if let Some(size)=key.strip_prefix("font_"){
            let size:u16=size.parse::<u16>().map_err(|e|e.to_string())?;
            let data=fs::read_to_string(path.with_extension("tsv")).map_err(|e|e.to_string())?;
            let mut glyphs=HashMap::new();
            for line in data.lines(){
                let v:Vec<_>=line.split('\t').collect();if v.len()!=7{return Err("Invalid atlas row".into())}
                let n=|i:usize|v[i].parse::<i32>().map_err(|e|e.to_string());
                let c=char::from_u32(n(0)? as u32).ok_or("Invalid glyph code")?;
                glyphs.insert(c,Glyph{x:n(1)?,y:n(2)?,w:n(3)? as u32,h:n(4)? as u32,advance:v[5].parse::<f32>().map_err(|e|e.to_string())?,pad:n(6)?});
            }
            self.fonts.insert(size,Atlas{tex,glyphs});
        }else{self.textures.insert(key.to_owned(),tex);}
        self.pending.retain(|k|k.as_str()!=key);
        Ok(true)
    }
    fn shifted(&self,dst:Rect)->Rect {
        Rect::new(dst.x()+self.offset,dst.y(),dst.width(),dst.height())
    }
    fn texture(&mut self,c:&mut WindowCanvas,key:&str,dst:Rect,alpha:u8)->Result<(),String>{
        let dst=self.shifted(dst);
        let t=self.textures.get_mut(key).ok_or_else(||format!("Missing texture: {key}"))?;
        if key.starts_with("focus_"){let (r,g,b)=if self.appearance.starts_with("light"){(65,111,200)}else{(255,255,255)};t.set_color_mod(r,g,b);}
        t.set_alpha_mod(alpha);c.copy(t,None,dst)
    }
    // Clip only vertically, using the original source region. No scaled row or
    // render-target texture is needed. The slide then applies its x offset.
    fn list_texture(&mut self,c:&mut WindowCanvas,key:&str,dst:Rect,alpha:u8)->Result<(),String>{
        let top=dst.y().max(RECENT_TOP);
        let bottom=(dst.y()+dst.height() as i32).min(RECENT_BOTTOM);
        if bottom<=top {return Ok(());}
        let h=(bottom-top) as u32;
        let src=Rect::new(0,top-dst.y(),dst.width(),h);
        let visible=self.shifted(Rect::new(dst.x(),top,dst.width(),h));
        let t=self.textures.get_mut(key).ok_or_else(||format!("Missing list texture: {key}"))?;
        t.set_alpha_mod(alpha);c.copy(t,src,visible)
    }
    pub fn spotify_visuals(&mut self,art:Visuals){
        let tc=self.tc;
        let key_changed=self.spotify_key!=art.key;
        if key_changed{self.spotify_cover=None;}
        self.spotify_key=art.key;
        // Incoming artwork bytes are already downloaded and decoded from
        // base64 by a worker. SDL/GPU texture creation belongs on this thread.
        if let Some(bytes)=art.cover{
            match tc.load_texture_bytes(&bytes){
                Ok(t)=>self.spotify_cover=Some(t),
                Err(_)=>eprintln!("Spotify artwork decode failed"),
            }
        }
    }
    pub fn has_thumbnail(&self,key:&str)->bool{
        self.thumbnails.iter().any(|(k,_)|k==key)
    }
    pub fn spotify_thumbnail(&mut self,thumb:Thumbnail)->bool{
        if self.has_thumbnail(&thumb.key){return true;}
        let Some(pixels)=thumb.pixels else{return false;};
        let tc=self.tc;
        let Ok(mut tex)=tc.create_texture_static(PixelFormatEnum::RGBA32,THUMB_SIZE,THUMB_SIZE) else{return false;};
        if tex.update(None,&pixels,THUMB_SIZE as usize*4).is_err(){return false;}
        // 24 x 56 x 56 x 4 = ~294 KiB of pixel payload. FIFO is bounded
        // regardless of the total size of the Spotify library.
        if self.thumbnails.len()>=24{self.thumbnails.pop_front();}
        self.thumbnails.push_back((thumb.key,tex));true
    }
    fn list_thumbnail(&mut self,c:&mut WindowCanvas,key:&str,playlist:bool,y:i32)->Result<(),String>{
        let dst=Rect::new(141,y+5,THUMB_SIZE,THUMB_SIZE);
        let top=dst.y().max(RECENT_TOP);
        let bottom=(dst.y()+THUMB_SIZE as i32).min(RECENT_BOTTOM);
        if bottom<=top{return Ok(());}
        let h=(bottom-top) as u32;
        let src=Rect::new(0,top-dst.y(),THUMB_SIZE,h);
        let target=self.shifted(Rect::new(dst.x(),top,THUMB_SIZE,h));
        if let Some((_,texture))=self.thumbnails.iter().find(|(k,_)|k==key){
            c.copy(texture,src,target)
        }else{
            let placeholder=if playlist{"playlist_thumb_placeholder"}else{"track_thumb_placeholder"};
            let tex=self.textures.get(placeholder).ok_or("Missing thumbnail placeholder")?;
            c.copy(tex,src,target)
        }
    }
    fn text(&mut self,c:&mut WindowCanvas,s:&str,size:u16,x:i32,y:i32,align:Align,color:(u8,u8,u8))->Result<(),String>{
        self.text_inner(c,s,size,x,y,align,color,None)
    }
    fn text_inner(&mut self,c:&mut WindowCanvas,s:&str,size:u16,x:i32,y:i32,align:Align,color:(u8,u8,u8),clip:Option<(i32,i32)>)->Result<(),String>{
        let a=self.fonts.get_mut(&size).ok_or_else(||format!("Missing font atlas: {size}"))?;
        a.tex.set_color_mod(color.0,color.1,color.2);
        let width:f32=s.chars().filter_map(|ch|a.glyphs.get(&ch).or_else(||a.glyphs.get(&'?'))).map(|g|g.advance).sum();
        let mut cursor=x as f32-match align{Align::Left=>0.,Align::Center=>width/2.,Align::Right=>width};
        for ch in s.chars(){
            if let Some(g)=a.glyphs.get(&ch).or_else(||a.glyphs.get(&'?')){
                let (top,bottom)=clip.map(|(t,b)|(y.max(t),(y+g.h as i32).min(b))).unwrap_or((y,y+g.h as i32));
                if bottom>top{
                    let h=(bottom-top) as u32;
                    c.copy(&a.tex,Rect::new(g.x,g.y+top-y,g.w,h),Rect::new(cursor.round() as i32-g.pad+self.offset,top,g.w,h))?;
                }
                cursor+=g.advance;
            }
        }
        Ok(())
    }
    fn fit(&self,s:&str,size:u16,max:u32)->String{
        let Some(a)=self.fonts.get(&size) else {return s.chars().take(24).collect()};
        let width=|ch|a.glyphs.get(&ch).or_else(||a.glyphs.get(&'?')).map(|g|g.advance).unwrap_or(0.);
        if s.chars().map(|ch|width(ch)).sum::<f32>()<=max as f32{return s.to_owned();}
        let reserve=3.*width('.');let mut out=String::new();let mut used=0.;
        for ch in s.chars(){let w=width(ch);if used+w+reserve>max as f32{break;}out.push(ch);used+=w;}
        out.push_str("...");out
    }
    fn label(&mut self,c:&mut WindowCanvas,s:&str,size:u16,x:i32,y:i32,max:u32,align:Align,color:(u8,u8,u8))->Result<(),String>{
        let text=self.fit(s,size,max);
        self.text(c,&text,size,x,y,align,color)
    }
    fn fill(&self,c:&mut WindowCanvas,dst:Rect,col:Color)->Result<(),String>{
        c.set_draw_color(col);c.fill_rect(self.shifted(dst))
    }
    fn visual(&self,c:&mut WindowCanvas,track_key:&str,dst:Rect)->Result<(),String>{
        let texture=&self.spotify_cover;
        if self.spotify_key!=track_key{return Ok(());}
        if let Some(t)=texture{
            let q=t.query();
            if q.width>0&&q.height>0{
                // Preserve the artwork aspect ratio; no cropping or overlays.
                let factor=(dst.width() as f64/q.width as f64).min(dst.height() as f64/q.height as f64);
                let w=(q.width as f64*factor).round().max(1.) as u32;
                let h=(q.height as f64*factor).round().max(1.) as u32;
                let r=Rect::new(dst.x()+(dst.width() as i32-w as i32)/2,dst.y()+(dst.height() as i32-h as i32)/2,w,h);
                c.copy(t,None,self.shifted(r))?;
            }
        }
        Ok(())
    }
    fn live_progress(&mut self,c:&mut WindowCanvas,s:&State,x:i32,y:i32,w:u32)->Result<(),String>{
        self.fill(c,Rect::new(x,y,w,7),Color::RGB(60,60,63))?;
        let fraction=if s.spotify.duration()>0.{(s.spotify.display_progress()/s.spotify.duration()).clamp(0.,1.)}else{0.};
        let done=(w as f64*fraction).round() as u32;
        if done>0{self.fill(c,Rect::new(x,y,done,7),Color::RGB(29,185,84))?;}
        if s.spotify.duration()>0.{self.texture(c,"slider_dot",Rect::new(x+done as i32-8,y-5,16,16),255)?;}
        Ok(())
    }
    fn spotify_live(&mut self,c:&mut WindowCanvas,s:&State)->Result<(),String>{
        use Align::*;
        let m=&s.spotify;let lang=s.prefs.language;
        let light=(243,243,243);let muted=(177,181,185);
        let dark=Color::RGB(20,20,20);let panel=Color::RGB(39,42,45);
        let time=s.prefs.time();
        self.text(c,&time,if s.prefs.hour24{20}else{15},65,25,Center,light)?;
        let key=m.track.as_ref().map(|t|t.key.as_str()).unwrap_or("");
        let title=m.track.as_ref().map(|t|t.title.as_str()).unwrap_or(lang.tr("Nothing playing","Nic nehraje","Niets wordt afgespeeld"));
        let artist=m.track.as_ref().map(|t|t.artist.as_str()).unwrap_or("");
        let device=m.device.as_str();
        let stamp=|sec:f64|{let n=sec.max(0.) as u64;format!("{}:{:02}",n/60,n%60)};
        let current=stamp(m.display_progress());let duration=stamp(m.duration());
        match s.screen{
            Screen::Spotify=>{
                // Cover the baked demo card; keep the original left-hand app
                // tiles, header logo and back arrow intact.
                self.fill(c,Rect::new(425,47,359,404),dark)?;
                let card=Rect::new(429,85,350,350);
                self.fill(c,card,panel)?;
                self.visual(c,key,card)?;
                // One pre-baked alpha texture gives the entire card rounded
                // corners and a neutral gray scrim; no runtime blur or render target.
                self.texture(c,"player_scrim",card,255)?;
                self.label(c,title,24,604,137,315,Center,light)?;
                self.label(c,artist,20,604,174,315,Center,light)?;
                self.label(c,device,17,604,204,315,Center,muted)?;
                self.texture(c,if m.liked_state==Some(true){"heart_filled"}else{"heart_outline"},Rect::new(588,235,32,32),
                    if !m.ready||m.like_busy||m.liked_state.is_none(){135}else{255})?;
                self.live_progress(c,s,449,289,310)?;
                self.text(c,&current,15,449,298,Left,light)?;
                self.text(c,&duration,15,759,298,Right,light)?;
                self.texture(c,"skip_previous",Rect::new(478,322,40,40),255)?;
                self.texture(c,if m.playing{"pause"}else{"play"},Rect::new(574,312,60,60),255)?;
                self.texture(c,"skip_next",Rect::new(690,322,40,40),255)?;
                if !m.status.is_empty(){self.label(c,lang.message(&m.status),17,604,388,315,Center,light)?;}
            }
            Screen::Song=>{
                // Remove placeholder cover/title, fixed volume and sample time.
                self.fill(c,Rect::new(60,70,264,262),dark)?;
                self.fill(c,Rect::new(61,72,260,257),panel)?;
                self.visual(c,key,Rect::new(63,73,256,256))?;
                if key.is_empty()||self.spotify_key!=key||self.spotify_cover.is_none(){self.text(c,lang.tr("No album artwork","Bez obrázku alba","Geen albumhoes"),20,191,185,Center,muted)?;}
                self.fill(c,Rect::new(331,74,388,260),dark)?;
                self.fill(c,Rect::new(720,75,60,340),dark)?;
                self.fill(c,Rect::new(34,436,742,44),dark)?;
                self.label(c,title,32,520,79,375,Center,light)?;
                self.label(c,artist,24,520,127,375,Center,muted)?;
                self.label(c,device,17,520,163,375,Center,muted)?;
                self.texture(c,if m.liked_state==Some(true){"heart_filled"}else{"heart_outline"},Rect::new(504,201,32,32),
                    if !m.ready||m.like_busy||m.liked_state.is_none(){135}else{255})?;
                self.texture(c,if m.playing{"pause"}else{"play"},Rect::new(361,341,60,60),255)?;
                self.fill(c,Rect::new(737,77,14,262),Color::RGB(47,47,47))?;
                if let Some(n)=m.display_volume(){
                    let h=(262.*n as f64/100.).round() as u32;
                    if h>0{self.fill(c,Rect::new(737,339-h as i32,14,h),Color::RGB(29,185,84))?;}
                    self.text(c,&format!("{n}%"),15,744,356,Center,light)?;
                    self.texture(c,"slider_dot",Rect::new(733,339-h as i32-11,22,22),255)?;
                }else{self.text(c,"N/A",15,744,349,Center,muted)?;}
                if !m.status.is_empty(){self.label(c,lang.message(&m.status),17,400,407,680,Center,muted)?;}
                self.live_progress(c,s,56,438,688)?;
                self.text(c,&current,15,55,450,Center,light)?;
                self.text(c,&duration,15,744,450,Center,light)?;
            }
            screen if screen.is_list()=>{
                let page=m.page(screen);
                let heading=match screen{Screen::Liked=>lang.tr("Liked Songs","Oblíbené skladby","Favoriete nummers"),Screen::Playlists=>lang.tr("Playlists","Playlisty","Afspeellijsten"),
                    Screen::PlaylistTracks=>m.playlist_title.as_str(),_=>lang.tr("Recently played","Nedávno přehrané","Recent afgespeeld")};
                self.label(c,heading,24,400,65,530,Center,light)?;
                let rows=page.map(|p|p.items.as_slice()).unwrap_or(m.recent.as_slice());
                for (i,t) in rows.iter().enumerate(){
                    let y=104+i as i32*RECENT_PITCH-s.recent_scroll;
                    let top=y.max(RECENT_TOP);let bottom=(y+67).min(RECENT_BOTTOM);
                    if bottom<=top{continue;}
                    self.fill(c,Rect::new(135,top,530,(bottom-top) as u32),panel)?;
                    self.list_thumbnail(c,&t.thumb,screen==Screen::Playlists,y)?;
                    let title=self.fit(&t.title,20,405);let artist=self.fit(&t.artist,17,405);
                    self.text_inner(c,&title,20,212,y+3,Left,light,Some((RECENT_TOP,RECENT_BOTTOM)))?;
                    self.text_inner(c,&artist,17,212,y+33,Left,muted,Some((RECENT_TOP,RECENT_BOTTOM)))?;
                    self.text_inner(c,">",20,642,y+16,Center,light,Some((RECENT_TOP,RECENT_BOTTOM)))?;
                }
                if let Some(p)=page{
                    if rows.is_empty(){
                        let status=if !m.ready&&p.status=="Loading..."&&!m.status.is_empty(){m.status.as_str()}else{p.status.as_str()};
                        self.label(c,if status.is_empty(){lang.tr("No items","Žádné položky","Geen items")}else{lang.message(status)},20,400,216,650,Center,muted)?;
                    }
                    if p.prev.is_some(){
                        self.fill(c,Rect::new(129,425,108,48),panel)?;
                        self.text(c,lang.tr("< Prev","< Zpět","< Vorige"),17,183,436,Center,light)?;
                    }
                    if p.next.is_some(){
                        self.fill(c,Rect::new(563,425,108,48),panel)?;
                        self.text(c,lang.tr("Next >","Další >","Volgende >"),15,617,436,Center,light)?;
                    }
                    if screen==Screen::PlaylistTracks{
                        self.fill(c,Rect::new(572,12,108,48),Color::RGB(22,120,59))?;
                        self.text(c,lang.tr("Play all","Přehrát vše","Alles spelen"),15,626,23,Center,light)?;
                    }
                    if !p.status.is_empty()&&!rows.is_empty(){self.label(c,lang.message(&p.status),17,400,435,300,Center,muted)?;}
                    else if !m.status.is_empty()&&m.ready{self.label(c,lang.message(&m.status),15,400,435,300,Center,muted)?;}
                }else{
                    if rows.is_empty(){self.label(c,lang.tr("No recent tracks loaded","Žádné nedávné skladby","Geen recente nummers"),24,400,220,500,Center,muted)?;}
                    if !m.status.is_empty(){self.label(c,lang.message(&m.status),17,400,430,700,Center,muted)?;}
                }
                if rows.len()>4{
                    let height=RECENT_BOTTOM-RECENT_TOP;let thumb=height*4/rows.len() as i32;
                    let y=RECENT_TOP+(height-thumb)*s.recent_scroll/s.recent_max().max(1);
                    self.fill(c,Rect::new(680,RECENT_TOP,3,height as u32),Color::RGB(43,45,50))?;
                    self.fill(c,Rect::new(680,y,3,thumb as u32),Color::RGB(123,128,137))?;
                }
            }
            _=>{},
        }
        Ok(())
    }
    // All uploaded images are pre-sized and validated by the editor. Only
    // currently used textures are cached, with a hard memory bound.
    fn custom_sprite(&mut self,c:&mut WindowCanvas,id:&str,variant:&str,dst:Rect,tint:(u8,u8,u8),alpha:u8)->Result<bool,String>{
        let key=format!("{id}-{variant}");
        let path=if id=="builtin"{
            self.root.parent().unwrap_or(&self.root).join("custom").join(format!("{variant}.png"))
        }else if let Some(name)=crate::custom::library_icon(id){
            self.root.parent().unwrap_or(&self.root).join("custom").join("icons").join(format!("{name}.png"))
        }else if id=="figma"{
            self.root.parent().unwrap_or(&self.root).join("custom").join(format!("figma-{variant}.png"))
        }else if crate::custom::media(id){
            let Some(dir)=crate::preferences::Preferences::config_dir()else{return Ok(false);};
            dir.join("media").join(format!("{id}-{variant}.png"))
        }else{return Ok(false);};
        if let Some(i)=self.custom_textures.iter().position(|(k,_)|k==&key){
            let item=self.custom_textures.remove(i).unwrap();self.custom_textures.push_back(item);
        }else{
            let Ok(mut tex)=self.tc.load_texture(&path)else{return Ok(false);};
            tex.set_blend_mode(BlendMode::Blend);
            let q=tex.query();if q.width>1200||q.height>1200{return Ok(false);}
            let bytes=q.width as usize*q.height as usize*4;
            while self.custom_textures.len()>=16||self.custom_textures.iter().map(|(_,t)|{let q=t.query();q.width as usize*q.height as usize*4}).sum::<usize>()+bytes>8*1024*1024 {
                if self.custom_textures.pop_front().is_none(){break;}
            }
            self.custom_textures.push_back((key,tex));
        }
        let target=self.shifted(dst);let (_,tex)=self.custom_textures.back_mut().unwrap();
        tex.set_color_mod(tint.0,tint.1,tint.2);tex.set_alpha_mod(alpha);
        c.copy(tex,None,target)?;Ok(true)
    }
    fn custom_back(&mut self,c:&mut WindowCanvas,x:i32,fg:(u8,u8,u8))->Result<(),String>{
        self.custom_sprite(c,"builtin","back",Rect::new(x,16,48,48),fg,255)?;Ok(())
    }
    fn custom_bg(&self,c:&mut WindowCanvas,s:&State)->Result<(),String>{
        let bg=if s.prefs.dark{Color::RGB(32,33,37)}else{Color::RGB(241,243,247)};
        self.fill(c,Rect::new(0,0,800,480),bg)
    }
    fn date_label(s:&State,now:chrono::DateTime<chrono::FixedOffset>)->String{
        let day=now.day();let suffix=if (11..=13).contains(&(day%100)){"th"}else{match day%10{1=>"st",2=>"nd",3=>"rd",_=>"th"}};
        let months_cs=["led","úno","bře","dub","kvě","čer","čvc","srp","zář","říj","lis","pro"];
        let months_nl=["jan","feb","mrt","apr","mei","jun","jul","aug","sep","okt","nov","dec"];
        match s.prefs.language{Language::English=>format!("{day}{suffix} {}",now.format("%b")),Language::Czech=>format!("{day}. {}",months_cs[now.month0() as usize]),Language::Dutch=>format!("{day} {}",months_nl[now.month0() as usize])}
    }
    fn draw_custom(&mut self,c:&mut WindowCanvas,s:&State,white:(u8,u8,u8),muted:(u8,u8,u8))->Result<(),String>{
        use Align::*;
        let cfg=&s.custom.config;let lang=s.prefs.language;
        self.custom_bg(c,s)?;
        match s.screen{
            Screen::Dashboard=>{
                if !cfg.dashboard.enabled{return Ok(());}
                for font in ["font_17","font_20","font_24","font_32"]{self.load(font)?;}
                let bg=cfg.dashboard.color;self.fill(c,Rect::new(0,0,800,480),Color::RGB(bg.0,bg.1,bg.2))?;
                if !cfg.dashboard.photo.is_empty(){self.custom_sprite(c,&cfg.dashboard.photo,"screen",Rect::new(0,0,800,480),(255,255,255),255)?;self.fill(c,Rect::new(0,0,800,480),Color::RGBA(0,0,0,55))?;}
                for i in 0..6{
                    let tile=cfg.dashboard.tile(s.custom.dashboard_page,i);if tile=="empty"{continue;}
                    let x=89+(i as i32%3)*234;let y=53+(i as i32/3)*202;
                    self.custom_sprite(c,"builtin","tile",Rect::new(x,y,154,154),(43,49,60),240)?;
                    let (icon,title)=match tile{"deck"=>("deck","Console Deck"),"spotify"=>("music","Spotify"),"weather"|"weather_widget"=>("weather","Weather"),"clock"|"clock_widget"=>("clock","Clock"),"picture"=>("picture","Picture Frame"),"pc_widget"=>("pc","Windows PC"),_=>("settings","Settings")};
                    let fg=(255,255,255);
                    if tile=="clock_widget"{
                        self.label(c,&s.prefs.time(),32,x+77,y+31,146,Center,fg)?;
                        self.label(c,&Self::date_label(s,s.prefs.now()),20,x+77,y+91,146,Center,fg)?;
                    }else if tile=="weather_widget"{
                        let text=s.custom.weather.as_ref().map(|w|w.temperature(&cfg.weather.unit,w.temp)).unwrap_or_else(||"--".into());
                        self.label(c,&text,32,x+77,y+28,145,Center,fg)?;
                        self.label(c,if cfg.weather.place.is_empty(){"Weather"}else{&cfg.weather.place},17,x+77,y+91,146,Center,fg)?;
                    }else if tile=="pc_widget"{
                        self.custom_sprite(c,"icon:pc","icon",Rect::new(x+51,y+12,52,52),fg,255)?;
                        self.text(c,if s.custom.pc{"Connected"}else{"Offline"},20,x+77,y+67,Center,fg)?;
                        let text=s.custom.speaker.map(|e|if e.muted{"Muted".into()}else{format!("Volume {}%",e.volume)}).unwrap_or_else(||"PC status".into());
                        self.label(c,&text,17,x+77,y+101,146,Center,fg)?;
                    }else{
                        self.custom_sprite(c,&format!("icon:{icon}"),"icon",Rect::new(x+39,y+15,76,76),fg,255)?;
                        self.label(c,title,20,x+77,y+105,150,Center,fg)?;
                    }
                }
                let pages=cfg.dashboard.page_count();
                if pages>1{
                    self.load("focus_60x60")?;
                    for (x,arrow) in [(8,"<"),(732,">")]{
                        self.fill(c,Rect::new(x,210,60,60),Color::RGBA(43,49,60,210))?;
                        self.text(c,arrow,32,x+30,220,Center,(255,255,255))?;
                    }
                    self.fill(c,Rect::new(345,443,110,30),Color::RGBA(43,49,60,220))?;
                    self.text(c,&format!("{}/{}",s.custom.dashboard_page.min(pages-1)+1,pages),20,400,448,Center,(255,255,255))?;
                }
            },
            Screen::PowerConfirm=>{
                let target=s.power_request.as_ref().and_then(|(p,b,_)|cfg.pages.get(*p).and_then(|p|p.buttons.get(*b))).map(|b|b.target.as_str()).unwrap_or("");
                self.custom_back(c,722,white)?;
                self.label(c,crate::custom::power_title(target),40,400,93,720,Center,white)?;
                self.label(c,"Confirm this action on your Windows PC.",20,400,203,720,Center,muted)?;
                self.label(c,"Save any open work first.",20,400,243,720,Center,muted)?;
                self.custom_sprite(c,"builtin","row",Rect::new(214,346,371,42),(160,44,55),255)?;
                self.text(c,"Confirm",24,400,351,Center,(255,255,255))?;
            },
            Screen::Deck=>{
                let page=&cfg.pages[s.custom.page.min(cfg.pages.len()-1)];
                for (i,b) in page.buttons.iter().enumerate(){
                    let x=50+(i as i32%4)*173;let y=27+(i as i32/4)*150;
                    let tile=Rect::new(x,y,125,125);
                    let endpoint=if b.kind=="audio"{s.custom.audio_endpoint(&b.target)}else if b.kind=="app_audio"{s.custom.app_audio_endpoint(&b.target)}else{None};
                    let muted=endpoint.map(|e|e.muted);
                    let running=s.custom.running(&b.target);
                    let (icon,bg)=b.live_appearance(muted,running);
                    let shape=match b.shape.as_str(){"circle"=>"tile-circle","square"=>"tile-square",_=>"tile"};
                    self.custom_sprite(c,"builtin",shape,tile,bg,255)?;
                    let (ix,iy,sz)=b.icon_rect();
                    let art=!icon.is_empty()&&self.custom_sprite(c,icon,"icon",Rect::new(x+ix,y+iy,sz,sz),(255,255,255),255)?;
                    let title=b.display_label();
                    if b.show_label&&!title.is_empty(){
                        let h=u32::from(b.text_size)+8;
                        let ty=match b.text_position.as_str(){"top"=>6,"center"=>(125-h as i32)/2,"bottom"=>119-h as i32,_=>if art{88.min(125-h as i32)}else{(125-h as i32)/2}};
                        if art{self.fill(c,Rect::new(x+6,y+ty,113,h),Color::RGBA(0,0,0,175))?;}
                        let fg=if art||u32::from(bg.0)*3+u32::from(bg.1)*6+u32::from(bg.2)<1450{(255,255,255)}else{(20,25,32)};
                        self.label(c,title,b.text_size,x+62,y+ty,115,Center,fg)?;
                    }
                    if b.mute_toggle()&&muted==Some(true){
                        self.fill(c,Rect::new(x+5,y+5,112,25),Color::RGB(145,23,35))?;
                        self.label(c,lang.tr("MUTED","ZTLUMENO","GEDEMPT"),17,x+61,y+5,108,Center,(255,255,255))?;
                    }else if b.is_audio()&&!b.mute_toggle()&&endpoint.is_some(){
                        let e=endpoint.unwrap();self.fill(c,Rect::new(x+5,y+5,58,25),Color::RGBA(0,0,0,180))?;
                        self.text(c,&format!("{}%",e.volume),17,x+34,y+5,Center,(255,255,255))?;
                    }else if b.kind=="app"&&b.active_when_running&&running{
                        self.fill(c,Rect::new(x+5,y+5,73,25),Color::RGB(20,105,73))?;
                        self.text(c,"RUNNING",15,x+41,y+5,Center,(255,255,255))?;
                    }else if b.is_audio()&&endpoint.is_none(){
                        self.fill(c,Rect::new(x+5,y+5,25,25),Color::RGB(65,70,80))?;
                        self.text(c,"?",17,x+17,y+5,Center,(255,255,255))?;
                    }
                }
                self.custom_back(c,722,white)?;
                if cfg.pages.len()>1{
                    self.text(c,"<",32,746,337,Center,white)?;self.text(c,">",32,746,413,Center,white)?;
                    self.text(c,&format!("{}/{}",s.custom.page+1,cfg.pages.len()),17,746,277,Center,muted)?;
                    self.label(c,&page.name,17,746,245,80,Center,muted)?;
                }
                if !s.custom.pc{self.text(c,"PC",17,746,93,Center,muted)?;}
                else if s.custom.companion_outdated(){self.label(c,"Update PC",15,746,92,100,Center,(240,153,62))?;}
            }
            Screen::Clock=>{
                let clock=&cfg.clock;let layout=clock.layout.as_str();
                let photo=clock.photo.as_str();
                let dim=(255u32*(100-clock.dim as u32)/100) as u8;let split=layout=="split";
                let dst=if split{Rect::new(20,27,365,426)}else{Rect::new(20,10,760,460)};
                let has_photo=!photo.is_empty()&&self.custom_sprite(c,photo,if split{"split"}else{"full"},dst,(dim,dim,dim),255)?;
                let fg=if clock.color==(255,255,255)&&(!has_photo||split){white}else{clock.color};
                self.custom_back(c,714,if has_photo&&!split{(255,255,255)}else{white})?;
                let now=s.prefs.now();let hour24=match clock.hour.as_str(){"12"=>false,"24"=>true,_=>s.prefs.hour24};
                let time=now.format(if hour24{"%H:%M"}else{"%I:%M"}).to_string();
                let compact=layout=="compact"||split;
                let x=if split{600}else{400};let y=if split{62}else if compact{35}else{122};
                self.text(c,&time,if compact{64}else{128},x,y,Center,fg)?;
                let date=Self::date_label(s,now);
                let date_y=if split{143}else if compact{117}else{273};
                if clock.date{self.text(c,&date,if compact{20}else{32},x,date_y,Center,fg)?;}
                if !hour24{self.text(c,&now.format("%p").to_string(),16,x,date_y+if compact{25}else{44},Center,fg)?;}
                if clock.weather{
                    let (wy,ty,sz)=if split{(240,341,107)}else if compact{(154+if hour24{0}else{18},204+if hour24{0}else{18},50)}else{(350,403,50)};
                    if let Some(w)=&s.custom.weather{
                        if matches!(w.code,1|2){self.custom_sprite(c,"builtin","figma-weather",Rect::new(x-sz as i32/2,wy,sz,sz),(255,255,255),255)?;}else{
                            self.label(c,w.condition(lang),16,x,wy+12,if split{260}else{400},Center,fg)?;
                        }
                        self.text(c,&w.temperature(&cfg.weather.unit,w.temp),if split{32}else{16},x,ty,Center,fg)?;
                        if w.stale(){self.text(c,lang.tr("Cached","Uloženo","Opgeslagen"),16,x,ty+28,Center,fg)?;}
                    }else{self.label(c,lang.tr("Set weather location","Nastavte polohu","Stel weerlocatie in"),16,x,wy+8,if split{260}else{500},Center,fg)?;}
                }
            }
            Screen::Picture=>{
                if let Some(photo)=cfg.picture.photos.get(s.custom.photo){
                    let _=self.custom_sprite(c,photo,if cfg.picture.fit=="contain"{"contain"}else{"screen"},Rect::new(0,0,800,480),(255,255,255),255)?;
                    self.custom_back(c,714,(255,255,255))?;
                }else{self.custom_back(c,714,white)?;self.label(c,lang.tr("Add photos in browser setup","Přidejte fotky v prohlížeči","Voeg foto's toe in de browser"),24,400,210,700,Center,muted)?;}
            }
            Screen::Weather=>{
                let w=&cfg.weather;let dim=(255u32*(100-w.dim as u32)/100)as u8;
                let has=!w.photo.is_empty()&&self.custom_sprite(c,&w.photo,"full",Rect::new(20,10,760,460),(dim,dim,dim),255)?;
                let fg=if !has&&w.color==(255,255,255){white}else{w.color};
                self.custom_back(c,714,if has{(255,255,255)}else{white})?;
                self.label(c,if w.place.is_empty(){lang.tr("Weather","Počasí","Weer")}else{&w.place},32,400,39,600,Center,fg)?;
                if let Some(data)=&s.custom.weather{
                    if matches!(data.code,1|2){self.custom_sprite(c,"builtin","figma-weather",Rect::new(220,108,100,100),(255,255,255),255)?;}
                    self.text(c,&data.temperature(&w.unit,data.temp),64,if matches!(data.code,1|2){495}else{400},100,Center,fg)?;
                    self.text(c,data.condition(lang),24,400,229,Center,fg)?;
                    let temp=data.temperature(&w.unit,data.feels);
                    let details=format!("{} {}",lang.tr("Feels like","Pocitově","Gevoel"),temp);
                    self.text(c,&details,20,400,280,Center,fg)?;
                    self.text(c,&format!("{} {:.0}%      {} {:.0} km/h",lang.tr("Humidity","Vlhkost","Vochtigheid"),data.humidity,lang.tr("Wind","Vítr","Wind"),data.wind),20,400,323,Center,fg)?;
                    self.text(c,if data.stale(){"Open-Meteo (cached)"}else{"Open-Meteo"},16,400,413,Center,fg)?;
                }else{
                    self.label(c,if w.lat.is_some(){lang.tr("Waiting for weather data","Čekání na data","Wachten op weergegevens")}else{lang.tr("Set location in browser setup","Nastavte polohu v prohlížeči","Stel locatie in de browser in")},24,400,220,700,Center,fg)?;
                    self.text(c,"Open-Meteo",16,400,413,Center,fg)?;
                }
            }
            Screen::WebSetup=>{
                self.custom_back(c,714,white)?;
                self.label(c,lang.tr("Browser setup","Nastavení v prohlížeči","Browserinstellingen"),40,400,23,650,Center,white)?;
                self.text(c,lang.tr("Open this address on your PC","Otevřete tuto adresu na PC","Open dit adres op je pc"),20,400,112,Center,muted)?;
                if let Some(wired)=s.device_info.wired_ipv4.as_deref(){
                    self.label(c,&format!("USB/LAN: http://{}:{}",wired,s.custom.port),24,400,151,720,Center,white)?;
                    if let Some(wifi)=s.device_info.ipv4.as_deref(){
                        self.label(c,&format!("Wi-Fi: http://{}:{}",wifi,s.custom.port),20,400,184,720,Center,muted)?;
                    }
                }else {
                    let addr=format!("http://{}:{}",s.device_info.ipv4.as_deref().unwrap_or("thingy.local"),s.custom.port);
                    self.label(c,&addr,32,400,153,720,Center,white)?;
                }
                self.text(c,lang.tr("Login PIN","Přihlašovací PIN","Inlogpincode"),20,400,230,Center,muted)?;
                self.text(c,if s.custom.pin.is_empty(){"------"}else{&s.custom.pin},40,400,264,Center,white)?;
                if s.custom.companion_outdated(){self.text(c,"Windows companion update available",20,400,414,Center,(240,153,62))?;}
                self.text(c,if s.custom.pc{lang.tr("Windows PC connected","Windows PC připojeno","Windows-pc verbonden")}else{lang.tr("Windows companion not connected","Windows PC není připojeno","Windows-pc niet verbonden")},20,400,384,Center,muted)?;
            }
            _=>{}
        }
        Ok(())
    }

    pub fn draw(&mut self,c:&mut WindowCanvas,s:&State,slots:&[Slot],alpha:&[f32])->Result<(),String>{
        c.set_draw_color(Color::RGB(32,33,37));c.clear();
        self.draw_scene(c,s,slots,alpha,0)
    }
    /// Two ordinary GPU-composited scenes. No framebuffer copy, shader or render target.
    pub fn slide(&mut self,c:&mut WindowCanvas,from:&State,from_slots:&[Slot],from_alpha:&[f32],
        to:&State,to_slots:&[Slot],to_alpha:&[f32],shift:i32,direction:i32)->Result<(),String>{
        c.set_draw_color(Color::RGB(32,33,37));c.clear();
        self.draw_scene(c,from,from_slots,from_alpha,-shift)?;
        self.draw_scene(c,to,to_slots,to_alpha,direction*800-shift)
    }
    fn draw_scene(&mut self,c:&mut WindowCanvas,s:&State,slots:&[Slot],alpha:&[f32],offset:i32)->Result<(),String>{
        use Align::*;
        let white=if s.prefs.dark||s.screen.is_spotify(){(255,255,255)}else{(32,40,52)};
        let muted=if s.prefs.dark{(159,162,167)}else{(86,97,111)};
        let lang=s.prefs.language;
        self.offset=offset;
        self.texture(c,s.screen.asset(),Rect::new(0,0,800,480),255)?;
        match s.screen{
            Screen::Dashboard if s.custom.config.dashboard.enabled=>self.draw_custom(c,s,white,muted)?,
            Screen::Deck|Screen::Clock|Screen::Weather|Screen::Picture|Screen::WebSetup|Screen::PowerConfirm=>self.draw_custom(c,s,white,muted)?,
            Screen::Settings=>{
                self.texture(c,if s.prefs.dark{"toggle_on"}else{"toggle_off"},Rect::new(530,111,43,22),255)?;
                self.label(c,s.prefs.language.label(),15,550,230,110,Right,white)?;
                self.label(c,s.prefs.zone.label(lang),15,550,348,110,Right,white)?;
            }
            Screen::Updates|Screen::UpdateConfirm=>{
                let col=if s.prefs.dark{(64,73,87)}else{(223,229,239)};
                let button_color=|enabled:bool|if enabled{col}else{if s.prefs.dark{(48,53,61)}else{(218,220,224)}};
                self.label(c,lang.tr("Updates","Aktualizace","Updates"),40,400,23,650,Center,white)?;
                if s.screen==Screen::UpdateConfirm{
                    self.label(c,lang.tr("Install update?","Nainstalovat aktualizaci?","Update installeren?"),32,400,118,720,Center,white)?;
                    self.label(c,&s.update.available,24,400,171,700,Center,white)?;
                    self.label(c,lang.tr("Thingy will restart. Keep power connected.","Thingy se restartuje. Neodpojujte napájení.","Thingy herstart. Laat de stroom aangesloten."),20,400,234,720,Center,muted)?;
                    self.custom_sprite(c,"builtin","row",Rect::new(214,346,371,42),col,255)?;
                    self.text(c,lang.tr("Install and restart","Nainstalovat a restartovat","Installeren en herstarten"),20,400,354,Center,white)?;
                }else{
                    self.label(c,&format!("{} {}",lang.tr("Installed:","Nainstalováno:","Geïnstalleerd:"),s.update.active),20,400,95,700,Center,muted)?;
                    let phase=match s.update.phase.as_str(){
                        "ready"=>lang.tr("Update downloaded","Aktualizace stažena","Update gedownload"),
                        "checking"=>lang.tr("Checking for updates...","Hledání aktualizací...","Updates zoeken..."),
                        "downloading"=>lang.tr("Downloading update...","Stahování aktualizace...","Update downloaden..."),
                        "current"=>lang.tr("Up to date","Aktuální verze","Up-to-date"),
                        "trial"=>lang.tr("Verifying new version...","Ověřování nové verze...","Nieuwe versie controleren..."),
                        "installing"=>lang.tr("Restarting...","Restartování...","Herstarten..."),
                        "rolled_back"=>lang.tr("Previous version restored","Předchozí verze obnovena","Vorige versie hersteld"),
                        "disabled"=>lang.tr("Update signing not configured","Podpis aktualizací není nastaven","Updateondertekening niet ingesteld"),
                        "error"=>lang.tr("Update check failed. Try again.","Aktualizace selhala. Zkuste znovu.","Update mislukt. Probeer opnieuw."),
                        _=>lang.tr("Update service unavailable","Aktualizace nedostupná","Updates niet beschikbaar"),
                    };
                    self.label(c,phase,24,400,185,720,Center,white)?;
                    if !s.update.available.is_empty(){self.label(c,&s.update.available,20,400,231,700,Center,muted)?;}
                    self.custom_sprite(c,"builtin","row",Rect::new(214,316,371,42),col,255)?;
                    self.text(c,lang.tr("Check for updates","Vyhledat aktualizace","Updates zoeken"),20,400,324,Center,white)?;
                    self.custom_sprite(c,"builtin","row",Rect::new(214,386,371,42),button_color(s.update.phase=="ready"),255)?;
                    self.text(c,lang.tr("Install update","Nainstalovat aktualizaci","Update installeren"),20,400,394,Center,if s.update.phase=="ready"{white}else{muted})?;
                }
            }
            Screen::Device|Screen::WifiSettings=>{
                let info=&s.device_info;
                let unknown=if info.checked{lang.tr("Not available","Nedostupné","Niet beschikbaar")}else{lang.tr("Checking...","Načítání...","Controleren...")};
                let wifi=info.wifi.as_deref().unwrap_or(unknown);
                let ip=if s.screen==Screen::Device{info.wired_ipv4.as_deref().or(info.ipv4.as_deref())}else{info.ipv4.as_deref()}.unwrap_or(unknown);
                if s.screen==Screen::WifiSettings{
                    self.label(c,wifi,17,578,147,250,Right,white)?;
                    self.label(c,ip,17,578,199,250,Right,white)?;
                }else{
                    for (y,value) in [(147,wifi),(199,ip),(253,info.device.as_str()),(361,env!("CARGO_PKG_VERSION"))]{
                        self.label(c,value,17,578,y,250,Right,white)?;
                    }
                    let col=if s.prefs.dark{(64,73,87)}else{(223,229,239)};
                    self.custom_sprite(c,"builtin","row",Rect::new(214,415,371,42),col,255)?;
                    self.text(c,lang.tr("Updates","Aktualizace","Updates"),17,400,423,Center,white)?;
                }
            }
            Screen::ClockSettings=>{
                self.texture(c,if s.prefs.hour24{"toggle_on"}else{"toggle_off"},Rect::new(530,145,43,22),255)?;
                let col=if s.prefs.dark{(64,73,87)}else{(223,229,239)};
                self.custom_sprite(c,"builtin","row",Rect::new(214,201,371,42),col,255)?;
                self.text(c,lang.tr("Browser setup","Nastavení v prohlížeči","Browserinstellingen"),17,229,209,Left,white)?;
            }
            Screen::LanguageSettings=>{
                for (i,item) in Language::ALL.iter().enumerate(){
                    self.texture(c,if *item==s.prefs.language{"radio_on"}else{"radio_off"},Rect::new(549,145+i as i32*59,22,22),255)?;
                }
            }
            Screen::TimeZoneSettings=>{
                for (i,item) in Zone::ALL.iter().enumerate(){
                    self.texture(c,if *item==s.prefs.zone{"radio_on"}else{"radio_off"},Rect::new(549,104+i as i32*54,22,22),255)?;
                }
            }
            screen if s.spotify.live&&screen.is_spotify()=>self.spotify_live(c,s)?,
            Screen::Spotify|Screen::Song|Screen::Recent=>{
                let time=s.prefs.time(); self.text(c,&time,if s.prefs.hour24{20}else{15},65,25,Center,white)?;
                if s.screen==Screen::Recent{
                    for (i,key) in RECENT_ROW_KEYS.iter().enumerate(){
                        let y=104+i as i32*RECENT_PITCH-s.recent_scroll;
                        self.list_texture(c,key,Rect::new(135,y,530,67),255)?;
                    }
                    // Small scroll indicator, never part of a tap target.
                    let height=RECENT_BOTTOM-RECENT_TOP;
                    let thumb=height*4/RECENT_COUNT as i32;
                    let thumb_y=RECENT_TOP+(height-thumb)*s.recent_scroll/RECENT_MAX_SCROLL;
                    c.set_draw_color(Color::RGB(43,45,50));
                    c.fill_rect(self.shifted(Rect::new(680,RECENT_TOP,3,height as u32)))?;
                    c.set_draw_color(Color::RGB(123,128,137));
                    c.fill_rect(self.shifted(Rect::new(680,thumb_y,3,thumb as u32)))?;
                }
                if s.screen==Screen::Song{
                    self.texture(c,if s.playing{"pause"}else{"play"},Rect::new(361,341,60,60),255)?;
                    let width=(688.*(s.position/203.).clamp(0.,1.)).round() as u32;
                    if width>0 {
                        if width<=10 {self.texture(c,"progress_cap",Rect::new(56,438,width,10),255)?;}
                        else {
                            self.texture(c,"progress_cap",Rect::new(56,438,10,10),255)?;
                            self.texture(c,"progress_cap",Rect::new(56+width as i32-10,438,10,10),255)?;
                            c.set_draw_color(Color::WHITE);c.fill_rect(self.shifted(Rect::new(61,438,width-10,10)))?;
                        }
                    }
                    let elapsed=s.position as u32;
                    self.text(c,&format!("{}:{:02}",elapsed/60,elapsed%60),15,55,450,Center,white)?;
                }
            }
            _=>{}
        }
        if s.screen==Screen::Dashboard&&s.custom.companion_outdated(){
            self.load("font_15")?;
            self.fill(c,Rect::new(575,7,210,25),Color::RGBA(105,65,21,230))?;
            self.label(c,"Windows update available",15,680,8,207,Center,(255,255,255))?;
        }
        for (i,slot) in slots.iter().enumerate(){
            if !s.focus_visible||!s.selectable(i){continue;}
            let opacity=(alpha.get(i).copied().unwrap_or(0.).clamp(0.,1.)*255.).round() as u8;
            // Do not outline the lone back button in passive screens.
            if opacity<=2||slots.len()<=1 {continue;}
            let key=assets::focus_key(slot.w,slot.h).ok_or("Unknown focus size")?;
            let dst=Rect::new(slot.x,slot.y,slot.w,slot.h);
            if s.screen.is_list()&&i<s.screen.row_capacity() {
                if slot.is_visible(RECENT_TOP,RECENT_BOTTOM){self.list_texture(c,key,dst,opacity)?;}
            } else {self.texture(c,key,dst,opacity)?;}
        }
        if let Some((msg,_))=s.toast{
            c.set_draw_color(Color::RGBA(15,18,23,242));c.fill_rect(self.shifted(Rect::new(120,446,560,31)))?;
            self.label(c,msg,17,400,450,545,Center,(255,255,255))?;
        }
        Ok(())
    }
}


#[cfg(test)]
mod settings_render_tests{
    use super::*;
    #[test]fn deck_audio_states_render_with_real_sdl(){
        if std::env::var("SDL_VIDEODRIVER").ok().as_deref()!=Some("dummy"){return;}
        let sdl=sdl2::init().unwrap();let video=sdl.video().unwrap();
        let _image=sdl2::image::init(sdl2::image::InitFlag::PNG).unwrap();
        let window=video.window("Thingy audio test",800,480).hidden().build().unwrap();
        let mut canvas=window.into_canvas().software().build().unwrap();
        canvas.set_blend_mode(BlendMode::Blend);
        let tc=canvas.texture_creator();let root=Path::new(env!("CARGO_MANIFEST_DIR")).join("assets/runtime");
        let mut s=State::new(true);s.screen=Screen::Deck;
        s.custom.config=std::sync::Arc::new(crate::custom::Config::parse(&serde_json::json!({"pages":[{"buttons":[
            {"kind":"audio","target":"speaker_mute"},{"kind":"audio","target":"volume_up"},
            {"kind":"audio","target":"mic_mute"},{"kind":"audio","target":"mic_down"},
            {"kind":"thingy_app","target":"spotify","icon":"icon:music","shape":"circle","text_size":24,"icon_x":0},
            {"kind":"app_audio","target":"mute:spotify","icon":"icon:speaker","muted_icon":"icon:mute","shape":"square","text_size":15,"text_position":"top"},
            {"kind":"app","target":"notepad","active_when_running":true,"active_icon":"icon:folder","text_size":20,"text_position":"center"},
            {"kind":"power","target":"shutdown","icon":"icon:power"}
        ]}]})));
        let mut r=Renderer::new(&tc,&root,false,s.prefs).unwrap();
        for language in Language::ALL{
            s.prefs.language=language;r.set_appearance(s.prefs).unwrap();
            for (pc,supported,muted) in [(false,false,None),(true,false,None),(true,true,None),(true,true,Some(false)),(true,true,Some(true))]{
                s.custom.pc=pc;s.custom.audio_supported=supported;
                s.custom.speaker=muted.map(|muted|crate::custom::AudioEndpoint{muted,volume:100});
                s.custom.microphone=muted.map(|muted|crate::custom::AudioEndpoint{muted,volume:0});
                s.custom.advanced=serde_json::json!({"version":"0.11.5","power":true,"running":["notepad"],"app_audio":{"spotify":muted.map(|v|serde_json::json!({"muted":v,"volume":50}))}});
                r.ensure_screen(Screen::Deck).unwrap();let slots=s.slots();
                r.draw(&mut canvas,&s,&slots,&vec![0.;slots.len()]).unwrap();
            }
        }
        let mut cfg=(*s.custom.config).clone();cfg.dashboard=crate::custom::Config::parse(&serde_json::json!({"dashboard":{"enabled":true,"tiles":["clock_widget","weather_widget","pc_widget","deck","spotify","settings"],"extra_pages":[["weather","clock","empty","picture","deck","settings"]]}})).dashboard;
        s.custom.config=std::sync::Arc::new(cfg);s.screen=Screen::Dashboard;
        r.ensure_screen(s.screen).unwrap();let slots=s.slots();r.draw(&mut canvas,&s,&slots,&vec![0.;slots.len()]).unwrap();
        s.custom.dashboard_page=1;s.selected=7;s.focus_visible=true;
        let slots=s.slots();let mut alpha=vec![0.;slots.len()];alpha[7]=1.;
        r.draw(&mut canvas,&s,&slots,&alpha).unwrap();
        s.screen=Screen::PowerConfirm;s.selected=0;s.focus_visible=false;s.power_request=Some((0,7,s.custom.config.revision.clone()));
        r.ensure_screen(s.screen).unwrap();let slots=s.slots();r.draw(&mut canvas,&s,&slots,&vec![0.;slots.len()]).unwrap();
    }
    #[test]fn spotify_like_renders_with_real_sdl(){
        if std::env::var("SDL_VIDEODRIVER").ok().as_deref()!=Some("dummy"){return;}
        let sdl=sdl2::init().unwrap();let video=sdl.video().unwrap();
        let _image=sdl2::image::init(sdl2::image::InitFlag::PNG).unwrap();
        let mut canvas=video.window("Thingy like test",800,480).hidden().build().unwrap().into_canvas().software().build().unwrap();
        canvas.set_blend_mode(BlendMode::Blend);
        let tc=canvas.texture_creator();let root=Path::new(env!("CARGO_MANIFEST_DIR")).join("assets/runtime");
        let mut s=State::new(true);s.spotify.live=true;s.spotify.ready=true;s.spotify.device="Phone".into();
        s.spotify.track=crate::spotify::Track::parse(&serde_json::json!({"key":"abc","uri":"spotify:track:abc","title":"Example song title","artist":"Example artist","duration_ms":180000}));
        let mut r=Renderer::new(&tc,&root,false,s.prefs).unwrap();
        for screen in [Screen::Spotify,Screen::Song]{
            s.screen=screen;r.ensure_screen(screen).unwrap();let slots=s.slots();
            let rect=if screen==Screen::Spotify{Rect::new(588,235,32,32)}else{Rect::new(504,201,32,32)};
            let mut captures=Vec::new();
            for state in [None,Some(false),Some(true)]{
                s.spotify.liked_state=state;s.spotify.like_checked=state.is_some();
                r.draw(&mut canvas,&s,&slots,&vec![0.;slots.len()]).unwrap();
                captures.push(canvas.read_pixels(rect,PixelFormatEnum::RGBA32).unwrap());
            }
            assert_ne!(captures[0],captures[1]);assert_ne!(captures[1],captures[2]);
            assert!(captures[2].chunks_exact(4).any(|p|p[1]>160&&p[0]<50&&p[2]<110));
        }
    }
    #[test]fn all_appearances_render_with_real_sdl(){
        // Run only under an explicitly selected dummy/software test backend.
        if std::env::var("SDL_VIDEODRIVER").ok().as_deref()!=Some("dummy"){return;}
        let sdl=sdl2::init().unwrap();let video=sdl.video().unwrap();
        let _image=sdl2::image::init(sdl2::image::InitFlag::PNG).unwrap();
        let window=video.window("Thingy settings test",800,480).hidden().build().unwrap();
        let mut canvas=window.into_canvas().software().build().unwrap();
        canvas.set_blend_mode(BlendMode::Blend);
        let tc=canvas.texture_creator();let root=Path::new(env!("CARGO_MANIFEST_DIR")).join("assets/runtime");
        let mut s=State::new(true);let mut r=Renderer::new(&tc,&root,false,s.prefs).unwrap();
        s.device_info.wifi=Some("Example Wi-Fi".into());s.device_info.ipv4=Some("192.0.2.42".into());
        s.device_info.device="Raspberry Pi Zero 2 W".into();s.device_info.checked=true;
        for dark in [true,false]{for language in Language::ALL{
            s.prefs=Preferences{dark,language,zone:Zone::Prague,hour24:false};
            r.set_appearance(s.prefs).unwrap();
            for screen in SCREEN_ORDER {
                s.screen=screen;s.selected=0;s.focus_visible=false;
                s.spotify.live=screen.is_spotify();
                r.ensure_screen(screen).unwrap();let slots=s.slots();
                r.draw(&mut canvas,&s,&slots,&vec![0.;slots.len()]).unwrap();
                if let Ok(dir)=std::env::var("THINGY_RENDER_TEST_DIR"){
                    if matches!(screen,Screen::Dashboard|Screen::Settings|Screen::LanguageSettings|Screen::TimeZoneSettings|Screen::ResetSettings|Screen::WifiSettings|Screen::Device|Screen::ClockSettings|Screen::Clock|Screen::AppSettings){
                        let pixels=canvas.read_pixels(None,PixelFormatEnum::RGBA32).unwrap();
                        let name=format!("{}-{}.rgba",s.prefs.appearance(),screen.asset());
                        fs::write(Path::new(&dir).join(name),pixels).unwrap();
                    }
                }
            }
        }}
        s.prefs=Preferences{dark:true,language:Language::English,zone:Zone::Prague,hour24:true};
        r.set_appearance(s.prefs).unwrap();
        s.custom.weather=Some(crate::custom::Weather{temp:18.,feels:16.,humidity:64.,wind:12.,code:2,fetched:crate::custom::epoch()});
        s.custom.pin="123456".into();s.custom.pc=true;
        for (screen,layout,photo) in [
            (Screen::Deck,"plain",""),(Screen::Clock,"plain",""),(Screen::Clock,"center","figma"),
            (Screen::Clock,"compact",""),(Screen::Clock,"split","figma"),(Screen::Weather,"plain","figma"),
            (Screen::Picture,"plain","figma"),(Screen::WebSetup,"plain","")] {
            s.custom.config=std::sync::Arc::new(crate::custom::Config::parse(&serde_json::json!({
                "pages":[{"name":"Main","buttons":[{"kind":"url","label":"Browser","color":"#315f92"},
                    {"kind":"app","label":"Notepad","color":"#4d7365"},{"kind":"hotkey","label":"Copy","color":"#76518e"},
                    {"kind":"page","label":"Work","target":"1","color":"#aa633c"}]},
                    {"name":"Work"}],
                "clock":{"layout":layout,"photo":photo,"weather":layout=="compact"||layout=="split","hour":"12"},
                "picture":{"photos":["figma"]},
                "weather":{"place":"Prague","photo":"figma","lat":50.08,"lon":14.42}
            })));
            s.screen=screen;s.selected=0;s.focus_visible=false;
            r.ensure_screen(screen).unwrap();let slots=s.slots();
            r.draw(&mut canvas,&s,&slots,&vec![0.;slots.len()]).unwrap();
            if let Ok(dir)=std::env::var("THINGY_RENDER_TEST_DIR"){
                let pixels=canvas.read_pixels(None,PixelFormatEnum::RGBA32).unwrap();
                fs::write(Path::new(&dir).join(format!("custom-{screen:?}-{layout}.rgba").to_lowercase()),pixels).unwrap();
            }
        }
    }
}

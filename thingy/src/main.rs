mod input;
mod render;
mod state;
mod touch;
mod pace;
mod metrics;
mod assets;
mod spotify;
mod preferences;
mod device_info;
mod custom;
mod display_sleep;
mod updates;

use sdl2::{event::{Event,WindowEvent},keyboard::Keycode,mouse::{MouseButton,MouseWheelDirection},render::BlendMode,image::{InitFlag,LoadTexture}};
use state::{Action,Screen,Slot,State};
use touch::{Gestures,Pointer};
use std::{env,path::PathBuf,fs,sync::mpsc,time::{Duration,Instant,SystemTime,UNIX_EPOCH},thread};

const W:u32=800;const H:u32=480;

#[derive(Default)]
struct Args{fullscreen:bool,software:bool,gpio:Option<bool>,reverse:bool,nav_benchmark:bool,idle_benchmark:bool,continuous:bool,eager_assets:bool,startup_check:bool,idle_fps:u32,no_transitions:bool,benchmark:Option<u64>,csv:Option<PathBuf>,assets:Option<PathBuf>,pin_a:u8,pin_b:u8,pin_sw:u8,edges:u8}
fn parse()->Result<Args,String>{
    let mut a=Args{pin_a:17,pin_b:27,pin_sw:22,edges:4,idle_fps:pace::DEFAULT_IDLE_FPS,..Default::default()};
    let mut it=env::args().skip(1);
    while let Some(arg)=it.next(){
        let mut val=||it.next().ok_or_else(||format!("{arg}: missing value"));
        match arg.as_str(){
            "--fullscreen"=>a.fullscreen=true,"--software"=>a.software=true,"--gpio"=>a.gpio=Some(true),"--no-gpio"=>a.gpio=Some(false),"--reverse"=>a.reverse=true,
            "--nav-benchmark"=>a.nav_benchmark=true,"--idle-benchmark"=>a.idle_benchmark=true,
            "--eager-assets"=>a.eager_assets=true,"--startup-check"=>a.startup_check=true,
            "--continuous"=>a.continuous=true,"--idle-fps"=>a.idle_fps=val()?.parse().map_err(|_|"Invalid idle FPS")?,
            "--no-transitions"=>a.no_transitions=true,
            "--benchmark"=>a.benchmark=Some(val()?.parse().map_err(|_|"Invalid benchmark duration")?),
            "--csv"=>a.csv=Some(val()?.into()),"--assets"=>a.assets=Some(val()?.into()),
            "--pin-a"=>a.pin_a=val()?.parse().map_err(|_|"Invalid BCM pin A")?,
            "--pin-b"=>a.pin_b=val()?.parse().map_err(|_|"Invalid BCM pin B")?,
            "--pin-sw"=>a.pin_sw=val()?.parse().map_err(|_|"Invalid BCM pin SW")?,
            "--edges"=>a.edges=val()?.parse().map_err(|_|"Invalid edges")?,
            "--help"|"-h"=>{println!("Thingy: --fullscreen [--gpio | --no-gpio] --pin-a 17 --pin-b 27 --pin-sw 22 --edges 4 --reverse\n--benchmark SECONDS [--nav-benchmark | --idle-benchmark] [--csv PATH]\n--startup-check (measure first frame and fully loaded; exit) --eager-assets (preload all)\n--idle-fps 5 (1..30) --continuous (disable adaptive pacing) --no-transitions --software --assets PATH\nKeyboard: arrows, Enter, Escape; F12 quit. Mouse/touch: tap, scroll the recent list, swipe from left edge to go back.");std::process::exit(0);}
            _=>return Err(format!("Unknown option: {arg}")),
        }
    }
    if ![1,2,4].contains(&a.edges){return Err("--edges must be 1, 2 or 4".into())}
    if a.benchmark.is_some_and(|s|s==0||s>3600){return Err("--benchmark: 1..3600 seconds".into())}
    if (a.nav_benchmark||a.idle_benchmark)&&a.benchmark.is_none(){return Err("--nav-benchmark and --idle-benchmark require --benchmark SECONDS".into())}
    if a.startup_check&&a.benchmark.is_some(){return Err("--startup-check cannot be combined with --benchmark".into())}
    if a.nav_benchmark&&a.idle_benchmark{return Err("Choose one benchmark workload".into())}
    if a.idle_benchmark&&!a.fullscreen{return Err("--idle-benchmark requires --fullscreen".into())}
    if !(1..=30).contains(&a.idle_fps){return Err("--idle-fps must be 1..30; use --continuous for full speed".into())}
    Ok(a)
}
// The immutable Thingy OS launcher already exports THINGY_ACTIVE_RELEASE.
// Do not claim GPIO automatically on legacy desktop installs or in benchmarks.
fn encoder_requested(explicit:Option<bool>,thingy_os:bool,offline_test:bool,disabled:bool)->bool{
    !offline_test&&explicit.unwrap_or(thingy_os&&!disabled)
}
#[cfg(test)]
mod encoder_startup_tests{
    use super::*;
    #[test]fn encoder_auto_only_on_thingy_os(){
        assert!(encoder_requested(None,true,false,false));
        assert!(!encoder_requested(None,false,false,false));
        assert!(!encoder_requested(Some(false),true,false,false));
        assert!(encoder_requested(Some(true),false,false,false));
        assert!(!encoder_requested(None,true,false,true));
        assert!(!encoder_requested(Some(true),true,true,false));
    }
}
fn action_from_event(event:Event,g:&mut Gestures,screen:Screen,debug:bool)->Option<Action>{
    if debug {eprintln!("{event:?}");}
    match event{
        Event::Quit{..}=>Some(Action::Quit),
        Event::Window{win_event:WindowEvent::FocusLost|WindowEvent::Hidden,..}=>{g.cancel();None},
        Event::KeyDown{keycode:Some(k),repeat,..}=>match k{
            Keycode::Right=>Some(Action::Rotate(1)),Keycode::Left=>Some(Action::Rotate(-1)),
            Keycode::Down=>Some(Action::Vertical(1)),Keycode::Up=>Some(Action::Vertical(-1)),
            Keycode::Return|Keycode::Space if !repeat=>Some(Action::Select),
            Keycode::Escape|Keycode::Backspace if !repeat=>Some(Action::Back),
            Keycode::F12=>Some(Action::Quit),_=>None,
        },
        Event::MouseWheel{y,direction,which,..} if which!=u32::MAX=>{
            let delta=if direction==MouseWheelDirection::Flipped{y}else{-y};
            if screen.is_list() {Some(Action::Scroll(delta.saturating_mul(77)))}
            else {Some(Action::Rotate(delta))}
        }
        // Ignore synthetic mouse events even if a platform overrides the SDL hint.
        Event::MouseButtonDown{x,y,mouse_btn:MouseButton::Left,which,..} if which!=u32::MAX=>
            g.down(Pointer::Mouse,screen,x,y),
        Event::MouseButtonUp{x,y,mouse_btn:MouseButton::Left,which,..} if which!=u32::MAX=>
            g.up(Pointer::Mouse,screen,x,y),
        Event::MouseMotion{x,y,which,..} if which!=u32::MAX=>g.motion(Pointer::Mouse,screen,x,y),
        Event::FingerDown{touch_id,finger_id,x,y,..} if touch_id != -1=>{
            let (x,y)=touch::pixel(x,y);g.down(Pointer::Finger(touch_id,finger_id),screen,x,y)
        }
        Event::FingerMotion{touch_id,finger_id,x,y,..} if touch_id != -1=>{
            let (x,y)=touch::pixel(x,y);g.motion(Pointer::Finger(touch_id,finger_id),screen,x,y)
        }
        Event::FingerUp{touch_id,finger_id,x,y,..} if touch_id != -1=>{
            let (x,y)=touch::pixel(x,y);g.up(Pointer::Finger(touch_id,finger_id),screen,x,y)
        }
        _=>None,
    }
}

const SLIDE_DURATION:Duration=Duration::from_millis(160);
struct Transition { from:State,slots:Vec<Slot>,alpha:Vec<f32>,start:Instant,direction:i32 }
impl Transition {
    fn shift(&self,now:Instant)->i32{
        let p=(now.saturating_duration_since(self.start).as_secs_f32()/SLIDE_DURATION.as_secs_f32()).clamp(0.,1.);
        let eased=p*p*(3.-2.*p);
        (800.*eased).round() as i32*self.direction
    }
}
fn apply_action(s:&mut State,slots:&mut Vec<Slot>,alpha:&mut Vec<f32>,slide:&mut Option<Transition>,
    gestures:&mut Gestures,action:Action,now:Instant,transitions:bool){
    // New input snaps a previous transition to its destination. No queued animations.
    // Preview begins a touch contact, but scrolling preserves it.
    if !matches!(action,Action::Scroll(_)){*slide=None;}
    if matches!(action,Action::Rotate(_)|Action::Vertical(_)|Action::Select|Action::Back|Action::Quit){
        gestures.cancel();
    }
    let old_screen=s.screen;let old_scroll=s.recent_scroll;
    let before=if transitions&&matches!(action,Action::Select|Action::Back|Action::Touch(_,_)|Action::Tap{..}){Some(s.clone())}else{None};
    s.act(action,now);
    if s.screen!=old_screen {
        if let Some(from)=before{
            let direction=if s.depth()>from.depth(){1}else{-1};
            *slide=Some(Transition{from,slots:slots.clone(),alpha:alpha.clone(),start:now,direction});
        }
        gestures.cancel();
        *slots=s.slots();*alpha=vec![0.;slots.len()];alpha[s.selected]=if s.focus_visible{1.}else{0.};
    } else if s.recent_scroll!=old_scroll {
        *slots=s.slots();
    }
}

// Reproducible benchmark workload: open clock, Spotify, scroll recent, and
// navigate Settings. Every cycle returns to Dashboard. No GPIO is required.
const NAV_ACTIONS:[Action;14]=[
    Action::Touch(165,332),Action::Back,
    Action::Touch(400,130),Action::Touch(315,350),Action::Scroll(195),Action::Scroll(195),Action::Back,Action::Back,
    Action::Touch(634,332),Action::Touch(400,181),Action::Touch(309,240),Action::Back,Action::Back,Action::Back,
];

fn update_focus(values:&mut [f32],selected:usize,visible:bool,dt:Duration)->bool{
    let factor=1.-(-dt.as_secs_f32()/0.040).exp();let mut active=false;
    for (i,v) in values.iter_mut().enumerate(){let target=if visible&&i==selected{1.}else{0.};let diff=target-*v;if diff.abs()<0.008{*v=target;}else{*v+=diff*factor;active=true;}}
    active
}
fn rss()->String{fs::read_to_string("/proc/self/status").ok().and_then(|s|s.lines().find(|l|l.starts_with("VmRSS:")).map(str::to_owned)).unwrap_or_else(||"VmRSS: unavailable".into())}
fn pct(sorted:&[f64],p:f64)->f64{if sorted.is_empty(){0.}else{sorted[((sorted.len()-1) as f64*p).round() as usize]}}
fn wall_second()->u64{
    SystemTime::now().duration_since(UNIX_EPOCH).unwrap_or_default().as_secs()
}
fn write_bench_csv(intervals:&[f64],work:&[f64],csv:Option<&PathBuf>)->Result<(),String>{
    if let Some(p)=csv{let mut out=String::from("frame,interval_ms,draw_to_present_ms\n");for (i,d) in work.iter().enumerate(){let v=if i==0{String::new()}else{format!("{:.3}",intervals[i-1])};out.push_str(&format!("{i},{v},{d:.3}\n"));}fs::write(p,out).map_err(|e|e.to_string())?;}
    Ok(())
}
fn bench_report(intervals:&[f64],work:&[f64],duration:f64,csv:Option<&PathBuf>)->Result<(),String>{
    let mut sorted=intervals.to_vec();sorted.sort_by(f64::total_cmp);
    let mut w=work.to_vec();w.sort_by(f64::total_cmp);
    let fps=if duration>0.{work.len() as f64/duration}else{0.};
    let late=intervals.iter().filter(|x|**x>20.).count();
    println!("frames={}, duration={duration:.2}s, fps={fps:.2}, frame_p50={:.2}ms, p95={:.2}ms, p99={:.2}ms, >20ms={late}, draw_to_present_p95={:.2}ms, {}",work.len(),pct(&sorted,0.5),pct(&sorted,0.95),pct(&sorted,0.99),pct(&w,0.95),rss());
    write_bench_csv(intervals,work,csv)
}
fn idle_report(args:&Args,intervals:&[f64],work:&[f64],duration:f64,before:Option<u64>,hz:Option<f64>)->Result<(),String>{
    let cpu=metrics::cpu_percent(before,metrics::cpu_ticks(),hz,duration)
        .map(|n|format!("{n:.2}%")).unwrap_or_else(||"unavailable".into());
    let mode=if args.continuous{"continuous"}else{"adaptive"};
    let mut sorted=intervals.to_vec();sorted.sort_by(f64::total_cmp);
    println!("idle mode={mode}, frames={}, duration={duration:.2}s, render_fps={:.2}, frame_p50={:.2}ms, p95={:.2}ms, cpu_one_core={cpu}, {}",
        work.len(),work.len() as f64/duration,pct(&sorted,0.5),pct(&sorted,0.95),rss());
    // Idle frame spacing is intentional, not dropped frames.
    write_bench_csv(intervals,work,args.csv.as_ref())
}
// Durations are monotonic, and first_frame_ms measures present() returning,
// not photons on the display. Coarse stages include adjacent setup work.
struct StartupTrace {
    last:Instant,
    stages:Vec<(&'static str,Duration)>,
}
impl StartupTrace {
    fn new(start:Instant)->Self{Self{last:start,stages:Vec::new()}}
    fn mark(&mut self,label:&'static str){
        let now=Instant::now();
        self.stages.push((label,now.saturating_duration_since(self.last)));
        self.last=now;
    }
    fn report(&self){
        let fields=self.stages.iter().map(|(label,t)|format!("{label}_ms={:.1}",ms(*t))).collect::<Vec<_>>().join(" ");
        println!("startup phases: {fields}");
    }
}
fn ms(t:Duration)->f64{t.as_secs_f64()*1000.}

fn run()->Result<(),String>{
    let args=parse()?;
    let root=args.assets.clone().or_else(||env::var_os("THINGY_ASSETS").map(PathBuf::from)).unwrap_or_else(||PathBuf::from("assets/runtime"));
    let startup=Instant::now();
    let mut trace=StartupTrace::new(startup);
    // Keep steady-state benchmark workloads identical to earlier versions.
    // The dedicated startup check uses the chosen staged/eager policy.
    let eager=args.eager_assets||args.benchmark.is_some();
    let startup_mode=if eager{"eager"}else{"staged"};
    let cpu_hz=if args.idle_benchmark{metrics::ticks_per_second()}else{None};
    let continuous=args.continuous||args.startup_check||(args.benchmark.is_some()&&!args.idle_benchmark);
    // Native finger events are handled explicitly; avoid double activation.
    sdl2::hint::set("SDL_TOUCH_MOUSE_EVENTS","0");
    sdl2::hint::set("SDL_MOUSE_TOUCH_EVENTS","0");
    let sdl=sdl2::init()?;trace.mark("sdl");
    let video=sdl.video()?;trace.mark("video");
    let _image=sdl2::image::init(InitFlag::PNG|InitFlag::JPG).or_else(|_|sdl2::image::init(InitFlag::PNG))?;trace.mark("image");
    sdl2::hint::set("SDL_RENDER_SCALE_QUALITY","1");
    let mut builder=video.window("Thingy",W,H);
    if args.fullscreen{builder.fullscreen_desktop().borderless();}else{builder.position_centered();}
    let window=builder.build().map_err(|e|e.to_string())?;trace.mark("window");
    let canvas_builder=window.into_canvas();
    let mut canvas=if args.software{canvas_builder.software().build()}else{canvas_builder.accelerated().present_vsync().build()}.map_err(|e|format!("SDL renderer: {e}. Check DRM permissions/driver; use --software ONLY for desktop diagnostics."))?;
    canvas.set_logical_size(W,H).map_err(|e|e.to_string())?;canvas.set_blend_mode(BlendMode::Blend);
    let output=canvas.output_size()?;trace.mark("renderer");
    println!("SDL video={}, renderer={}, output={}x{}, logical={}x{}, {}",video.current_video_driver(),canvas.info().name,output.0,output.1,W,H,rss());
    if args.fullscreen{
        sdl.mouse().show_cursor(false);
        if continuous{println!("Render pacing: continuous (VSync)");}
        else {println!("Render pacing: adaptive, idle target {} FPS, active VSync",args.idle_fps);}
    }
    trace.mark("diagnostics");
    let prefs=if args.benchmark.is_some()||args.startup_check{preferences::Preferences::default()}else{preferences::Preferences::load()};
    let creator=canvas.texture_creator();
    if args.benchmark.is_none()&&!args.startup_check{
        let loading=root.parent().unwrap_or(&root).join("custom/loading.png");
        if let Ok(texture)=creator.load_texture(loading){canvas.copy(&texture,None,None)?;canvas.present();}
    }
    let mut renderer=render::Renderer::new(&creator,&root,eager,prefs)?;
    trace.mark("initial_assets");
    let initial_assets=renderer.loaded();
    let mut assets_ready_at=if renderer.all_ready(){Some(Instant::now())}else{None};
    println!("Asset startup: mode={startup_mode}, initial={initial_assets}/{}",renderer.total());
    let mut event_pump=sdl.event_pump()?;
    let mut display_sleep=display_sleep::DisplaySleep::new();
    let mut sleeping=false;
    let (tx,rx)=mpsc::channel::<Action>();
    if encoder_requested(args.gpio,env::var_os("THINGY_ACTIVE_RELEASE").is_some(),
        args.benchmark.is_some()||args.startup_check,env::var_os("THINGY_DISABLE_GPIO").is_some()){
        #[cfg(all(feature="gpio",target_os="linux"))]
        {
            match input::spawn_gpio(tx.clone(),args.pin_a,args.pin_b,args.pin_sw,args.edges,args.reverse){
                Ok(_)=>println!("Encoder ready: BCM A={} B={} SW={}",args.pin_a,args.pin_b,args.pin_sw),
                Err(e)=>eprintln!("Encoder unavailable; touchscreen still enabled: {e}"),
            }
        }
        #[cfg(not(all(feature="gpio",target_os="linux")))]
        eprintln!("Encoder unavailable: build on Pi with --features gpio. Touchscreen still enabled.");
    }
    // Keep sender alive; keyboard/mouse are read on the SDL main thread.
    let _keep_tx=tx;
    let mut s=State::new(prefs.hour24);s.prefs=prefs;
    let (info_tx,info_rx)=mpsc::channel::<device_info::DeviceInfo>();
    let mut info_pending=false;let mut next_info=Instant::now();
    let mut editor=None::<custom::Service>;let mut next_custom=Instant::now();
    let mut next_update=Instant::now();let mut next_update_health=Instant::now();
    s.spotify.live=args.benchmark.is_none()&&!args.startup_check;
    let mut spotify_bridge=None::<spotify::Bridge>;
    let mut next_thumb_tick=Instant::now();
    let mut slots=s.slots();let mut alpha=vec![0.;slots.len()];alpha[0]=if s.focus_visible{1.}else{0.};
    let mut gestures=Gestures::default();let mut slide=None::<Transition>;
    let debug=env::var_os("THINGY_DEBUG_INPUT").is_some();
    let mut last_tick=Instant::now();let mut last_second=wall_second();let mut last_frame=None::<Instant>;
    let mut dirty=true;let mut intervals=Vec::<f64>::new();let mut work=Vec::<f64>::new();
    let mut bench_start=None::<Instant>;let mut next_rotate=Instant::now();let mut first=true;
    let mut nav_index=0usize;
    let mut pace=pace::Pace::new(Instant::now(),args.idle_fps);
    let mut idle_warm_until=None::<Instant>;
    let mut cpu_before=None::<u64>;
    let mut first_present=None::<Instant>;
    let mut present_count=0u32;
    let mut startup_reported=false;
    let mut next_prefetch=Instant::now();
    let mut prefetch_after=Instant::now();
    let mut max_prefetch=Duration::ZERO;
    let mut max_cold_load=Duration::ZERO;
    trace.mark("input_state");
    loop{
        let now=Instant::now();let dt=now.saturating_duration_since(last_tick);last_tick=now;
        if sleeping {
            // Consume the wake gesture instead of activating the item beneath it.
            // No render, GPU uploads, clock or Spotify polling while asleep.
            let mut wake=false;let mut quit=false;
            for event in event_pump.poll_iter() {
                if debug{eprintln!("{event:?}");}
                match event{
                    Event::Quit{..}|Event::KeyDown{keycode:Some(Keycode::F12),..}=>quit=true,
                    Event::FingerDown{touch_id,..}|Event::FingerUp{touch_id,..} if touch_id != -1=>wake=true,
                    Event::MouseButtonDown{mouse_btn:MouseButton::Left,which,..} if which!=u32::MAX=>wake=true,
                    Event::KeyDown{repeat:false,..}=>wake=true,
                    _=>{}
                }
            }
            for action in rx.try_iter().take(128){if action==Action::Quit{quit=true;}else{wake=true;}}
            if quit{let _=display_sleep.wake();break}
            if wake{
                if display_sleep.wake(){
                    sleeping=false;gestures.cancel();dirty=true;pace.wake(Instant::now());
                    println!("Display sleep: awake");
                }else{eprintln!("Display sleep: HDMI wake failed; tap again or restart Thingy.");}
            }
            if sleeping {thread::sleep(Duration::from_millis(25));}
            continue;
        }
        if args.idle_benchmark && bench_start.is_none() && idle_warm_until.is_some_and(|t|now>=t){
            cpu_before=metrics::cpu_ticks();
            bench_start=Some(Instant::now());
            last_frame=None;
        }
        if let (Some(sec),Some(start))=(args.benchmark,bench_start){
            let elapsed=now.saturating_duration_since(start);
            if elapsed>=Duration::from_secs(sec){
                if args.idle_benchmark {
                    idle_report(&args,&intervals,&work,elapsed.as_secs_f64(),cpu_before,cpu_hz)?;
                } else {
                    bench_report(&intervals,&work,elapsed.as_secs_f64(),args.csv.as_ref())?;
                }
                break;
            }
        }
        if let Some(service)=editor.as_mut(){
            if now>=next_custom {next_custom=now+Duration::from_secs(1);
                let revision=s.custom.config.revision.clone();
                if s.custom.load(service.dir()){dirty=true;slide=None;if s.custom.config.revision!=revision{
                    gestures.cancel();slots=s.slots();
                    if s.selected>=slots.len(){s.selected=0;}
                    alpha=vec![0.;slots.len()];alpha[s.selected]=if s.focus_visible{1.}else{0.};
                }}
            }
            if s.screen==Screen::Deck&&!gestures.is_active()&&slide.is_none()&&s.custom.apply_profile(){dirty=true;}
            if s.custom.picture_tick(now,s.screen==Screen::Picture){dirty=true;}
            if s.resume_pc_setup(){slots=s.slots();alpha=vec![0.;slots.len()];slide=None;gestures.cancel();dirty=true;pace.wake(now);}
        }
        if now>=next_update&&args.benchmark.is_none()&&!args.startup_check{
            next_update=now+Duration::from_secs(1);
            let status=updates::Model::read();if status!=s.update{s.update=status;dirty=true;}
            if now>=next_update_health&&s.update.phase=="trial"&&s.update.sequence>0&&env::var("THINGY_ACTIVE_RELEASE").ok().and_then(|v|v.parse::<u64>().ok())==Some(s.update.sequence)&&first_present.is_some_and(|start|now.saturating_duration_since(start)>=Duration::from_secs(30)){
                updates::request("healthy");next_update_health=now+Duration::from_secs(5);
            }
        }
        let old_prefs=s.prefs;
        let transitions=!args.no_transitions;
        for event in event_pump.poll_iter(){
            if matches!(&event,Event::Window{win_event:WindowEvent::Exposed|WindowEvent::Shown|WindowEvent::FocusGained|WindowEvent::SizeChanged(_, _),..}){
                dirty=true;
                // Do not repeatedly extend the activity window during an
                // idle measurement. Still redraw on actual expose/resize.
                if !args.idle_benchmark{pace.wake(now);}
            }
            if let Some(action)=action_from_event(event,&mut gestures,s.screen,debug){
                if (args.benchmark.is_none()&&!args.startup_check)||action==Action::Quit {
                    apply_action(&mut s,&mut slots,&mut alpha,&mut slide,&mut gestures,action,now,transitions);dirty=true;pace.wake(now);
                    prefetch_after=now+pace::ACTIVE_TAIL;
                }
                if args.startup_check{gestures.cancel();}
            }
        }
        for action in rx.try_iter().take(128){
            if args.benchmark.is_none()&&!args.startup_check{
                apply_action(&mut s,&mut slots,&mut alpha,&mut slide,&mut gestures,action,now,transitions);dirty=true;pace.wake(now);
                prefetch_after=now+pace::ACTIVE_TAIL;
            }
        }
        if args.benchmark.is_some() && !args.idle_benchmark && now>=next_rotate {
            let action=if args.nav_benchmark {
                let action=NAV_ACTIONS[nav_index];nav_index=(nav_index+1)%NAV_ACTIONS.len();action
            } else {Action::Rotate(1)};
            apply_action(&mut s,&mut slots,&mut alpha,&mut slide,&mut gestures,action,now,transitions);
            next_rotate=now+Duration::from_millis(if args.nav_benchmark{450}else{180});
            dirty=true;
        }
        if let Some(op)=s.update_request.take(){updates::request(op);}
        if s.quit {break;}
        if let Some(service)=editor.as_mut(){if !s.custom.pending.is_empty(){service.flush(&mut s.custom);}}
        if s.sleep_requested {
            s.sleep_requested=false;
            gestures.cancel();slide=None;
            canvas.set_draw_color(sdl2::pixels::Color::BLACK);canvas.clear();canvas.present();
            let off=display_sleep.sleep(video.current_video_driver());
            println!("Display sleep: {}",if off{"HDMI DPMS off"}else{"black screen fallback (HDMI power-off unavailable)"});
            sleeping=true;
            continue;
        }
        if !gestures.is_active(){dirty|=s.spotify.clear_preview();}
        if s.spotify.live {
            if spotify_bridge.is_none()&&s.screen.is_spotify(){
                let helper=env::var_os("THINGY_SPOTIFY_HELPER").map(PathBuf::from).unwrap_or_else(||PathBuf::from("tools/spotify_api.py"));
                spotify_bridge=Some(spotify::Bridge::new(helper,now));
            }
            if let Some(bridge)=spotify_bridge.as_mut(){
                let (changed,art)=bridge.tick(&mut s,now);
                if changed {
                    if s.screen.is_list() {
                        s.recent_scroll=s.recent_scroll.clamp(0,s.recent_max());slots=s.slots();
                    }
                    dirty=true;
                }
                if let Some(art)=art{renderer.spotify_visuals(art);dirty=true;}
                // At most 20 scheduler checks per second, with no socket I/O or
                // image processing on the UI thread.
                if now>=next_thumb_tick{
                    next_thumb_tick=now+Duration::from_millis(50);
                    let mut wanted=spotify::visible_thumbnails(&s);
                    wanted.retain(|key|!renderer.has_thumbnail(key));
                    if let Some(thumb)=bridge.thumbnail_tick(&wanted,now){
                        let key=thumb.key.clone();
                        if renderer.spotify_thumbnail(thumb){dirty|=s.screen.is_list();}
                        else{bridge.thumbnail_failed(key,now);}
                    }
                }
            }
        }
        if old_prefs!=s.prefs {
            // Appearance changes reload only background textures, not art, glyphs or other GPU assets.
            if old_prefs.appearance()!=s.prefs.appearance(){
                slide=None;renderer.set_appearance(s.prefs)?;
            }
            if args.benchmark.is_none()&&!args.startup_check{
                if let Err(e)=s.prefs.save(){eprintln!("Preferences not saved: {e}");s.toast=Some((s.prefs.language.tr("Could not save settings","Nastavení nelze uložit","Instellingen niet opgeslagen"),now+Duration::from_secs(3)));}
            }
            dirty=true;
        }
        if let Ok(info)=info_rx.try_recv(){s.device_info=info;info_pending=false;dirty|=matches!(s.screen,Screen::Device|Screen::WifiSettings|Screen::WebSetup);}
        if matches!(s.screen,Screen::Device|Screen::WifiSettings|Screen::WebSetup)&&!info_pending&&now>=next_info{
            let tx=info_tx.clone();info_pending=true;next_info=now+Duration::from_secs(10);
            thread::spawn(move||{let _=tx.send(device_info::read());});
        }
        dirty|=s.tick(dt,now);
        let sec=wall_second();
        if sec!=last_second{last_second=sec;if s.screen==Screen::Clock||s.screen.is_spotify()||(s.screen==Screen::Dashboard&&s.custom.config.dashboard.enabled){dirty=true;}}
        let animating=update_focus(&mut alpha,s.selected,s.focus_visible,dt);
        if slide.as_ref().is_some_and(|t|now.saturating_duration_since(t.start)>=SLIDE_DURATION){slide=None;dirty=true;}
        // Never stop presenting altogether in fullscreen. Changed content,
        // animations and recent input bypass the low-rate idle heartbeat.
        if pace.should_draw(now,dirty||animating||slide.is_some(),args.fullscreen,continuous){
            // A fast tap before speculative loading completes must never
            // render a partially loaded scene. Resolve both sides first.
            if !renderer.all_ready(){
                let load_start=Instant::now();
                let mut count=renderer.ensure_screen(s.screen)?;
                if let Some(t)=&slide {count+=renderer.ensure_screen(t.from.screen)?;}
                if count>0{
                    let loaded_at=Instant::now();
                    let elapsed=loaded_at.duration_since(load_start);
                    max_cold_load=max_cold_load.max(elapsed);
                    // Cold loading is allowed to delay the start of a slide;
                    // it must not consume any of the animation's 160 ms.
                    if let Some(t)=slide.as_mut(){t.start=loaded_at;}
                    pace.wake(loaded_at);
                    prefetch_after=loaded_at+pace::ACTIVE_TAIL;
                    if renderer.all_ready(){assets_ready_at=Some(loaded_at);}
                    println!("Cold screen load: {:?}, textures={count}, ms={:.1}",s.screen,ms(elapsed));
                }
            }
            let draw_start=Instant::now();
            if let Some(t)=&slide {
                renderer.slide(&mut canvas,&t.from,&t.slots,&t.alpha,&s,&slots,&alpha,t.shift(now.max(t.start)),t.direction)?;
            } else {
                renderer.draw(&mut canvas,&s,&slots,&alpha)?;
            }
            canvas.present();
            let end=Instant::now();
            pace.recorded_frame(draw_start,end);
            present_count=present_count.saturating_add(1);
            if first {
                first_present=Some(end);
                trace.mark("first_draw_present");
                trace.report();
                println!("First frame: {:.0}ms, {}",ms(end.duration_since(startup)),rss());first=false;
                if args.benchmark.is_none()&&!args.startup_check&&env::var_os("THINGY_NO_EDITOR").is_none(){editor=custom::Service::start();}
                if args.idle_benchmark{
                    idle_warm_until=Some(end+pace::IDLE_WARMUP);
                    println!("Idle benchmark: {}s warm-up; leave the dashboard untouched",pace::IDLE_WARMUP.as_secs());
                }else if args.benchmark.is_some(){bench_start=Some(end);last_frame=None;}
            } else if bench_start.is_some() {
                if let Some(last)=last_frame{intervals.push(end.duration_since(last).as_secs_f64()*1000.);}
                work.push(end.duration_since(draw_start).as_secs_f64()*1000.);last_frame=Some(end);
            }
            dirty=animating;
            let elapsed=draw_start.elapsed();
            if (args.software||elapsed<Duration::from_millis(2)) && elapsed<Duration::from_millis(16){thread::sleep(Duration::from_millis(16)-elapsed);}
        } else {thread::sleep(pace::INPUT_POLL);}

        // Stage at most one texture after a presented frame or an idle
        // iteration, with a minimum gap between uploads. Input is polled
        // again before the next upload. Never preload during a gesture,
        // active focus animation or slide. No worker calls SDL rendering.
        let now=Instant::now();
        if !first&&!renderer.all_ready()&&now>=next_prefetch&&now>=prefetch_after
            &&!gestures.is_active()&&!animating&&slide.is_none(){
            let started=Instant::now();
            if renderer.prefetch_one()?{
                let end=Instant::now();
                max_prefetch=max_prefetch.max(end.duration_since(started));
                next_prefetch=started+Duration::from_millis(16);
                if renderer.all_ready(){assets_ready_at=Some(end);}
            }
        }
        if !startup_reported {
            if let (Some(first_at),Some(ready_at))=(first_present,assets_ready_at){
                println!("startup result: mode={startup_mode} first_frame_ms={:.1} all_assets_ms={:.1} initial_assets={initial_assets}/{} max_prefetch_ms={:.1} max_cold_load_ms={:.1} {}",
                    ms(first_at.duration_since(startup)),ms(ready_at.duration_since(startup)),renderer.total(),ms(max_prefetch),ms(max_cold_load),rss());
                startup_reported=true;
            }
        }
        // A startup check is an unattended, short run, not a frame-rate
        // benchmark. Present at least twice even with eager loading.
        if args.startup_check&&startup_reported&&present_count>=2 {break;}
    }
    Ok(())
}
fn main(){if let Err(e)=run(){eprintln!("Thingy: {e}");std::process::exit(1);}}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn benchmark_returns_to_dashboard() {
        let now=Instant::now();
        let mut s=State::new(true);
        for _ in 0..3 {
            for a in NAV_ACTIONS { s.act(a,now); }
            assert_eq!(s.screen,Screen::Dashboard);
            assert_eq!(s.depth(),0);
        }
    }
    #[test]
    fn slide_geometry() {
        let now=Instant::now();
        for direction in [-1,1] {
            let from=State::new(true);
            let t=Transition{slots:from.slots(),from,alpha:vec![],start:now,direction};
            assert_eq!(t.shift(now),0);
            assert_eq!(t.shift(now+SLIDE_DURATION/2),400*direction);
            assert_eq!(t.shift(now+SLIDE_DURATION),800*direction);
        }
    }
}

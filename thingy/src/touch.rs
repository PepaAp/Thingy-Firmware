//! Single-pointer touch gestures. Native SDL fingers and mouse share this path.
use crate::state::{Action,Screen,Slot,Slider};

#[derive(Clone,Copy,Debug,PartialEq,Eq)]
pub enum Pointer { Finger(i64,i64), Mouse }

#[derive(Clone,Copy)]
struct Contact {
    pointer: Pointer, screen: Screen, start:(i32,i32), last:(i32,i32),
    moved:bool, scrolling:bool, slider:Option<Slider>,
}
#[derive(Default)]
pub struct Gestures { active:Option<Contact> }

impl Gestures {
    pub fn cancel(&mut self) { self.active=None; }
    pub fn is_active(&self)->bool { self.active.is_some() }
    pub fn down(&mut self,pointer:Pointer,screen:Screen,x:i32,y:i32)->Option<Action>{
        if self.active.is_some(){return None;}
        let slider=if (screen==Screen::Song&&Slot::new(40,422,728,38).contains(x,y))||(screen==Screen::Spotify&&Slot::new(437,275,333,36).contains(x,y)){Some(Slider::Seek)}
            else if screen==Screen::Song&&Slot::new(718,73,76,274).contains(x,y){Some(Slider::Volume)}else{None};
        self.active=Some(Contact{pointer,screen,start:(x,y),last:(x,y),moved:false,scrolling:false,slider});
        if let Some(slider)=slider{Some(Action::Adjust{slider,x,y,commit:false})}else{Some(Action::Preview(x,y))}
    }
    pub fn motion(&mut self,pointer:Pointer,screen:Screen,x:i32,y:i32)->Option<Action>{
        let c=self.active.as_mut()?;
        if c.pointer!=pointer||c.screen!=screen{return None;}
        if let Some(slider)=c.slider{return Some(Action::Adjust{slider,x,y,commit:false});}
        let dx=x-c.start.0;let dy=y-c.start.1;
        if dx.abs()>16||dy.abs()>16{c.moved=true;}
        let mut scroll=0;
        if c.scrolling {
            scroll=c.last.1-y;
        } else if screen.is_list() && dy.abs()>=12 && dy.abs()>dx.abs() {
            c.scrolling=true; c.moved=true; scroll=c.start.1-y;
        }
        c.last=(x,y);
        if scroll!=0 {Some(Action::Scroll(scroll))}else{None}
    }
    pub fn up(&mut self,pointer:Pointer,screen:Screen,x:i32,y:i32)->Option<Action>{
        let c=self.active?;
        if c.pointer!=pointer{return None;}
        self.active=None;
        if c.screen!=screen{return None;}
        if let Some(slider)=c.slider{return Some(Action::Adjust{slider,x,y,commit:true});}
        let dx=x-c.start.0; let dy=y-c.start.1;
        if c.scrolling {
            let remaining=c.last.1-y;
            return (remaining!=0).then_some(Action::Scroll(remaining));
        }
        // A deliberate horizontal swipe on the dashboard turns pages. The
        // state ignores it on the stock or single-page dashboard.
        if screen==Screen::Dashboard&&dx.abs()>=85&&dx.abs()>dy.abs()+24{
            return Some(Action::DashboardPage(if dx<0{1}else{-1}));
        }
        // Edge-back has priority over a tap; ordinary horizontal drags never activate an item.
        if screen!=Screen::Dashboard && c.start.0<=72 && dx>=70 && dx>dy.abs()+24 {
            return Some(Action::Back);
        }
        if screen.is_list() && dy.abs()>=12 && dy.abs()>dx.abs() {
            return Some(Action::Scroll(-dy));
        }
        if !c.moved && dx.abs()<=16 && dy.abs()<=16 {
            Some(Action::Tap{start:c.start,end:(x,y)})
        } else {None}
    }
}

pub fn pixel(x:f32,y:f32)->(i32,i32){
    ((x*800.).round().clamp(0.,799.) as i32,(y*480.).round().clamp(0.,479.) as i32)
}

#[cfg(test)]
mod tests {
    use super::*;
    const P:Pointer=Pointer::Finger(1,2);
    #[test]fn converts_native_resolution(){assert_eq!(pixel(0.1625,0.6791667),(130,326));assert_eq!(pixel(1.,1.),(799,479));}
    #[test]fn tap_activates_only_on_release(){let mut g=Gestures::default();assert_eq!(g.down(P,Screen::Dashboard,100,100),Some(Action::Preview(100,100)));assert_eq!(g.up(P,Screen::Dashboard,102,102),Some(Action::Tap{start:(100,100),end:(102,102)}));}
    #[test]fn gesture_does_not_tap(){let mut g=Gestures::default();g.down(P,Screen::Dashboard,100,100);g.motion(P,Screen::Dashboard,400,100);assert_eq!(g.up(P,Screen::Dashboard,400,100),Some(Action::DashboardPage(-1)));}
    #[test]fn dashboard_swipe_left_and_short_drag(){
        let mut g=Gestures::default();g.down(P,Screen::Dashboard,600,200);
        assert_eq!(g.up(P,Screen::Dashboard,300,210),Some(Action::DashboardPage(1)));
        g.down(P,Screen::Dashboard,600,200);assert_eq!(g.up(P,Screen::Dashboard,550,200),None);
        g.down(P,Screen::Dashboard,600,200);assert_eq!(g.up(P,Screen::Dashboard,590,350),None);
    }
    #[test]fn swipe_from_edge_goes_back(){let mut g=Gestures::default();g.down(P,Screen::Spotify,20,200);g.motion(P,Screen::Spotify,105,202);assert_eq!(g.up(P,Screen::Spotify,130,203),Some(Action::Back));}
    #[test]fn drag_recent_list(){let mut g=Gestures::default();g.down(P,Screen::Recent,200,300);assert_eq!(g.motion(P,Screen::Recent,200,250),Some(Action::Scroll(50)));assert_eq!(g.motion(P,Screen::Recent,200,200),Some(Action::Scroll(50)));assert_eq!(g.up(P,Screen::Recent,200,190),Some(Action::Scroll(10)));}
    #[test]fn second_finger_does_not_activate(){let mut g=Gestures::default();g.down(P,Screen::Clock,740,35);let other=Pointer::Finger(1,3);assert_eq!(g.down(other,Screen::Clock,200,200),None);assert_eq!(g.up(other,Screen::Clock,200,200),None);assert!(g.up(P,Screen::Clock,740,35).is_some());}
    #[test]fn slider_drag_commits_once_even_from_edge(){
        let mut g=Gestures::default();
        assert_eq!(g.down(P,Screen::Song,56,440),Some(Action::Adjust{slider:Slider::Seek,x:56,y:440,commit:false}));
        assert_eq!(g.motion(P,Screen::Song,600,440),Some(Action::Adjust{slider:Slider::Seek,x:600,y:440,commit:false}));
        assert_eq!(g.up(P,Screen::Song,600,440),Some(Action::Adjust{slider:Slider::Seek,x:600,y:440,commit:true}));
        assert_eq!(g.up(P,Screen::Song,600,440),None);
    }
    #[test]fn volume_drag_outside_bar_still_commits(){
        let mut g=Gestures::default();g.down(P,Screen::Song,744,200);
        assert_eq!(g.up(P,Screen::Song,701,80),Some(Action::Adjust{slider:Slider::Volume,x:701,y:80,commit:true}));
    }
    #[test]fn cancel_clears_contact(){let mut g=Gestures::default();g.down(P,Screen::Dashboard,100,100);g.cancel();assert_eq!(g.up(P,Screen::Dashboard,100,100),None);}
}

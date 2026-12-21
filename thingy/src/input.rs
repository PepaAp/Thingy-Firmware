//! Hardware-independent quadrature decoder; tests can run without Raspberry Pi.
#[derive(Debug)]
pub struct Quadrature { previous:u8,accum:i8,edges:i8,reverse:bool }
impl Quadrature {
    pub fn new(a:bool,b:bool,edges:u8,reverse:bool)->Self{Self{previous:((a as u8)<<1)|b as u8,accum:0,edges:edges.clamp(1,4) as i8,reverse}}
    pub fn update(&mut self,a:bool,b:bool)->i32{
        const T:[i8;16]=[0,-1,1,0,1,0,0,-1,-1,0,0,1,0,1,-1,0];
        let n=((a as u8)<<1)|b as u8;
        if self.previous ^ n == 3{self.accum=0;}
        self.accum+=T[((self.previous<<2)|n) as usize];self.previous=n;
        if self.accum.abs()>=self.edges{let dir=self.accum.signum() as i32;self.accum=0;if self.reverse{-dir}else{dir}}
        else{0}
    }
}
#[cfg(all(feature="gpio",target_os="linux"))]
pub fn spawn_gpio(tx:std::sync::mpsc::Sender<crate::state::Action>,a_pin:u8,b_pin:u8,sw_pin:u8,edges:u8,reverse:bool)->Result<std::thread::JoinHandle<()>,String>{
    use rppal::gpio::{Gpio,Trigger};
    use crate::state::Action;
    use std::time::{Instant,Duration};
    if a_pin==b_pin||a_pin==sw_pin||b_pin==sw_pin{return Err("GPIO pins must be distinct".into())}
    let gpio=Gpio::new().map_err(|e|e.to_string())?;
    let mut a=gpio.get(a_pin).map_err(|e|e.to_string())?.into_input_pullup();
    let mut b=gpio.get(b_pin).map_err(|e|e.to_string())?.into_input_pullup();
    let mut button=gpio.get(sw_pin).map_err(|e|e.to_string())?.into_input_pullup();
    a.set_interrupt(Trigger::Both,None).map_err(|e|e.to_string())?;
    b.set_interrupt(Trigger::Both,None).map_err(|e|e.to_string())?;
    button.set_interrupt(Trigger::Both,None).map_err(|e|e.to_string())?;
    Ok(std::thread::spawn(move||{
        let mut a_level=a.is_high();let mut b_level=b.is_high();
        let mut decoder=Quadrature::new(a_level,b_level,edges,reverse);
        let mut a_seq=None::<u32>;let mut b_seq=None::<u32>;
        let mut raw=button.is_low();let mut stable=raw;let mut changed=Instant::now();
        let mut down=None;let mut long_sent=false;
        loop {
            match gpio.poll_interrupts(&[&a,&b,&button],false,Some(Duration::from_millis(8))){
                Err(e)=>{eprintln!("GPIO input stopped: {e}");break;}
                Ok(Some((pin,event))) if pin.pin()==a_pin||pin.pin()==b_pin=>{
                    let (level,seq)=if pin.pin()==a_pin{(&mut a_level,&mut a_seq)}else{(&mut b_level,&mut b_seq)};
                    let gap=seq.is_some_and(|prev|prev.wrapping_add(1)!=event.seqno);
                    *seq=Some(event.seqno);*level=matches!(event.trigger,Trigger::RisingEdge);
                    if gap{
                        a_level=a.is_high();b_level=b.is_high();
                        decoder=Quadrature::new(a_level,b_level,edges,reverse);
                    }else{
                        let delta=decoder.update(a_level,b_level);
                        if delta!=0&&tx.send(Action::Rotate(delta)).is_err(){break;}
                    }
                }
                _=>{}
            }
            let now=Instant::now();let sample=button.is_low();
            if sample!=raw{raw=sample;changed=now;}
            if raw!=stable&&now.duration_since(changed)>=Duration::from_millis(24){
                stable=raw;
                if stable{down=Some(now);long_sent=false;}
                else if down.take().is_some()&&!long_sent&&tx.send(Action::Select).is_err(){break;}
            }
            if stable&&!long_sent&&down.is_some_and(|start|now.duration_since(start)>=Duration::from_millis(650)){
                long_sent=true;if tx.send(Action::Back).is_err(){break;}
            }
        }
    }))
}
#[cfg(test)]
mod tests{
    use super::*;
    #[test]fn full_step(){let mut q=Quadrature::new(true,true,4,false);assert_eq!(q.update(true,false),0);assert_eq!(q.update(false,false),0);assert_eq!(q.update(false,true),0);assert_eq!(q.update(true,true).abs(),1);}
    #[test]fn bounce_cancels(){let mut q=Quadrature::new(true,true,4,false);for &(a,b) in &[(true,false),(true,true),(true,false),(true,true)]{assert_eq!(q.update(a,b),0)}}
    #[test]fn opposite_direction(){let mut a=Quadrature::new(true,true,4,false);let mut b=Quadrature::new(true,true,4,true);for (x,y) in [(true,false),(false,false),(false,true),(true,true)]{assert_eq!(a.update(x,y),-b.update(x,y));}}
}

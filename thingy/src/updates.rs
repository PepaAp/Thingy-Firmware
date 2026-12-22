//! Read-only status and fixed requests to the local OS update service.
//! Socket I/O takes place on a worker; no root operations in the dashboard.
use serde_json::Value;
use std::{fs,thread};
#[derive(Clone,Debug,PartialEq,Eq)]
pub struct Model {pub phase:String,pub active:String,pub available:String,pub sequence:u64}
impl Default for Model{
    fn default()->Self{Self{phase:"unavailable".into(),active:env!("CARGO_PKG_VERSION").into(),available:String::new(),sequence:0}}
}
impl Model{
    pub fn read()->Self{
        let Ok(raw)=fs::read("/run/thingy-update/status.json")else{return Self::default()};
        if raw.len()>4096{return Self::default()}
        let Ok(v)=serde_json::from_slice::<Value>(&raw)else{return Self::default()};
        let bounded=|k:&str,default:&str|v[k].as_str().unwrap_or(default).chars().take(48).collect::<String>();
        Self{phase:bounded("phase","unavailable"),active:bounded("active",env!("CARGO_PKG_VERSION")),available:bounded("available",""),sequence:v["active_seq"].as_u64().unwrap_or(0)}
    }
}
pub fn request(op:&'static str){
    #[cfg(target_os="linux")]
    {
        if !matches!(op,"check"|"install"|"healthy"){return}
        thread::spawn(move||{
            use std::{io::Write,os::unix::net::UnixStream,time::Duration};
            if let Ok(mut s)=UnixStream::connect("/run/thingy-update/control.sock"){
                let _=s.set_write_timeout(Some(Duration::from_secs(2)));
                let _=writeln!(s,"{op}");
            }
        });
    }
}

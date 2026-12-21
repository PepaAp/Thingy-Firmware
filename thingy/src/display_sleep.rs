// Display-only sleep. Keep the operating system and the input device awake.
// Use SDL's already-open DRM master, never open a competing DRM session.
#[cfg(target_os="linux")]
mod platform {
    use std::{ffi::{CStr, c_char,c_int,c_void},fs,ptr,path::Path};
    #[repr(C)] struct Properties { count:u32, ids:*mut u32, values:*mut u64 }
    #[repr(C)] struct Property { id:u32, flags:u32, name:[c_char;32] }
    #[link(name="dl")]
    extern "C" {
        fn dlopen(name:*const c_char,flags:c_int)->*mut c_void;
        fn dlsym(lib:*mut c_void,name:*const c_char)->*mut c_void;
        fn dlclose(lib:*mut c_void)->c_int;
    }
    type Set=unsafe extern "C" fn(c_int,u32,u32,u64)->c_int;
    pub struct DisplaySleep { lib:*mut c_void, fd:c_int, connector:u32, prop:u32, original:u64, set:Option<Set>, off:bool }
    impl DisplaySleep {
        pub fn new()->Self{Self{lib:ptr::null_mut(),fd:-1,connector:0,prop:0,original:0,set:None,off:false}}
        pub fn sleep(&mut self,driver:&str)->bool {
            if self.off{return true}
            if !driver.eq_ignore_ascii_case("kmsdrm") || std::env::var("THINGY_SLEEP_DPMS").ok().as_deref()==Some("0"){return false}
            if self.lib.is_null(){
                unsafe{self.lib=dlopen(b"libdrm.so.2\0".as_ptr().cast(),2);}
                if self.lib.is_null(){return false}
            }
            // Only a connected, enabled HDMI connector belonging to a card
            // already opened by SDL. Do not disturb unrelated display outputs.
            let Ok(fds)=fs::read_dir("/proc/self/fd") else{return false};
            for entry in fds.flatten(){
                let Ok(fd)=entry.file_name().to_string_lossy().parse::<c_int>() else{continue};
                let Ok(path)=fs::read_link(entry.path()) else{continue};
                if path.parent()!=Some(Path::new("/dev/dri")){continue}
                let Some(card)=path.file_name().and_then(|n|n.to_str()) else{continue};
                if !card.strip_prefix("card").is_some_and(|s|!s.is_empty()&&s.bytes().all(|b|b.is_ascii_digit())){continue}
                let Ok(connectors)=fs::read_dir("/sys/class/drm") else{continue};
                for conn in connectors.flatten(){
                    if !conn.file_name().to_string_lossy().starts_with(&format!("{card}-HDMI-A-")){continue}
                    let p=conn.path();
                    if fs::read_to_string(p.join("status")).ok().as_deref().map(str::trim)!=Some("connected"){continue}
                    if fs::read_to_string(p.join("enabled")).ok().as_deref().map(str::trim)!=Some("enabled"){continue}
                    let Some(id)=fs::read_to_string(p.join("connector_id")).ok().and_then(|s|s.trim().parse::<u32>().ok()) else{continue};
                    if unsafe{self.try_off(fd,id)}{return true}
                }
            }
            false
        }
        unsafe fn try_off(&mut self,fd:c_int,connector:u32)->bool{
            macro_rules! symbol { ($name:literal,$ty:ty) => {{
                let p=dlsym(self.lib,concat!($name,"\0").as_ptr().cast());
                if p.is_null(){return false}
                std::mem::transmute::<*mut c_void,$ty>(p)
            }}; }
            let get=symbol!("drmModeObjectGetProperties",unsafe extern "C" fn(c_int,u32,u32)->*mut Properties);
            let free=symbol!("drmModeFreeObjectProperties",unsafe extern "C" fn(*mut Properties));
            let get_prop=symbol!("drmModeGetProperty",unsafe extern "C" fn(c_int,u32)->*mut Property);
            let free_prop=symbol!("drmModeFreeProperty",unsafe extern "C" fn(*mut Property));
            let set=symbol!("drmModeConnectorSetProperty",Set);
            let list=get(fd,connector,0xc0c0c0c0); // DRM_MODE_OBJECT_CONNECTOR
            if list.is_null(){return false}
            let mut found=None;
            for i in 0..(*list).count.min(1024) as usize {
                let id=*(*list).ids.add(i);
                let prop=get_prop(fd,id);
                if prop.is_null(){continue}
                let same=CStr::from_ptr((*prop).name.as_ptr()).to_bytes()==b"DPMS";
                free_prop(prop);
                if same{found=Some((id,*(*list).values.add(i)));break}
            }
            free(list);
            if let Some((id,old))=found{
                // DRM_MODE_DPMS_OFF=3. Restore ON on wake.
                if set(fd,connector,id,3)==0 {
                    self.fd=fd;self.connector=connector;self.prop=id;self.original=if old==3{0}else{old};self.set=Some(set);self.off=true;
                    return true
                }
            }
            false
        }
        pub fn wake(&mut self)->bool{
            if !self.off{return true}
            if let Some(set)=self.set{
                if unsafe{set(self.fd,self.connector,self.prop,self.original)}==0{self.off=false;return true}
            }
            false
        }
    }
    impl Drop for DisplaySleep{fn drop(&mut self){let _=self.wake();if !self.lib.is_null(){unsafe{dlclose(self.lib);}}}}
}
#[cfg(not(target_os="linux"))]
mod platform{
    pub struct DisplaySleep;
    impl DisplaySleep {
        pub fn new()->Self{Self}
        pub fn sleep(&mut self,_:&str)->bool{false}
        pub fn wake(&mut self)->bool{true}
    }
}
pub use platform::DisplaySleep;

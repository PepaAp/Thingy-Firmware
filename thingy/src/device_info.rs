//! Read-only NetworkManager diagnostics; all subprocesses are run off the SDL thread.
use std::{fs,process::Command};

#[derive(Clone,Debug)]
pub struct DeviceInfo{pub wifi:Option<String>,pub ipv4:Option<String>,pub wired_ipv4:Option<String>,pub device:String,pub checked:bool}
impl Default for DeviceInfo{fn default()->Self{
    let device=fs::read_to_string("/proc/device-tree/model").unwrap_or_default();
    let device=device.trim_matches(char::from(0)).trim();
    Self{wifi:None,ipv4:None,wired_ipv4:None,device:if device.is_empty(){"Desktop preview".into()}else if device.contains("Raspberry Pi Zero 2"){"Raspberry Pi Zero 2 W".into()}else{device.into()},checked:false}
}}
fn nmcli(args:&[&str])->Option<String>{
    // --wait bounds NM operations; no scanning, reconnecting or privilege changes.
    let output=Command::new("nmcli").env("LC_ALL","C").args(["--wait","3"]).args(args).output().ok()?;
    if !output.status.success(){return None;}
    Some(String::from_utf8_lossy(&output.stdout).trim_end().to_owned())
}
fn address(interface:&str)->Option<String>{
    nmcli(&["-g","IP4.ADDRESS","device","show",interface]).as_deref().and_then(|out|
        out.lines().find_map(|l|l.split('/').next().filter(|s|s.parse::<std::net::Ipv4Addr>().is_ok()))).map(str::to_owned)
}
pub fn read()->DeviceInfo{
    let mut info=DeviceInfo::default();
    let wifi=nmcli(&["-t","--escape","no","-f","ACTIVE,SSID","device","wifi","list","--rescan","no","ifname","wlan0"]);
    info.wifi=wifi.as_deref().and_then(|out|out.lines().find_map(|line|line.strip_prefix("yes:"))).filter(|s|!s.is_empty()).map(str::to_owned);
    info.ipv4=address("wlan0");
    // Only read current network status: do not switch the OTG controller away
    // from host mode (the display's USB touch interface may depend on it).
    let interfaces=fs::read_dir("/sys/class/net").into_iter().flatten().filter_map(Result::ok)
        .filter_map(|e|e.file_name().into_string().ok()).filter(|n|n.starts_with("usb")||n.starts_with("eth")||n.starts_with("enx")).collect::<Vec<_>>();
    for n in interfaces { if let Some(ip)=address(&n){info.wired_ipv4=Some(ip);break;} }
    info.checked=true;info
}

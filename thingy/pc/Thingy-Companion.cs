// Thingy 0.11.7. Windows Forms / .NET Framework 4.x; no PowerShell or admin.
using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Drawing;
using System.IO;
using System.Linq;
using System.Net;
using System.Runtime.InteropServices;
using System.Security.Cryptography;
using System.Text;
using System.Text.RegularExpressions;
using System.Threading;
using System.Web.Script.Serialization;
using System.Windows.Forms;
using Microsoft.Win32;

namespace Thingy {
    static class Data {
        public static string Home=Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),"ThingyCompanion");
        public static string Apps=Path.Combine(Home,"apps.json"), Connection=Path.Combine(Home,"connection.json");
        public static JavaScriptSerializer Json(){return new JavaScriptSerializer{MaxJsonLength=1024*1024};}
        public static Dictionary<string,object> Obj(object v){return v as Dictionary<string,object>;}
        public static object Get(Dictionary<string,object> d,string key){object v;return d!=null&&d.TryGetValue(key,out v)?v:null;}
        public static string Str(Dictionary<string,object> d,string key){return Get(d,key) as string??"";}
        public static object[] Array(object v){return v as object[]??new object[0];}
        public static object Read(string path){string s=File.ReadAllText(path,Encoding.UTF8);return String.IsNullOrWhiteSpace(s)?null:Json().DeserializeObject(s);}
        public static void Save(string path,object value){
            Directory.CreateDirectory(Home);
            string tmp=path+"."+Guid.NewGuid().ToString("N")+".tmp";
            try {
                File.WriteAllText(tmp,Json().Serialize(value),new UTF8Encoding(false));
                if(File.Exists(path))File.Replace(tmp,path,path+".bak");else File.Move(tmp,path);
            }finally{if(File.Exists(tmp))File.Delete(tmp);}
        }
        public static bool Id(string s){return Regex.IsMatch(s,@"^[A-Za-z0-9_-]{1,48}$");}
        public static bool LocalExe(string s){return Regex.IsMatch(s,@"^[A-Za-z]:[\\/].*\.exe$",RegexOptions.IgnoreCase)&&File.Exists(s);}
        public static string Name(string path){string n=Path.GetFileNameWithoutExtension(path);
            try {string desc=FileVersionInfo.GetVersionInfo(path).FileDescription;if(!String.IsNullOrWhiteSpace(desc))n=desc.Trim();}catch{}
            return n.Length>70?n.Substring(0,70):n;
        }
        public static Dictionary<string,object> Entry(string id,string name,string path){return new Dictionary<string,object>{{"id",id},{"name",name},{"path",path}};}
        static void Defaults(){
            if(File.Exists(Apps))return;
            string win=Environment.GetFolderPath(Environment.SpecialFolder.Windows);
            var list=new List<Dictionary<string,object>>();
            foreach(var e in new[]{Entry("notepad","Notepad",Path.Combine(win,"System32","notepad.exe")),Entry("calculator","Calculator",Path.Combine(win,"System32","calc.exe")),Entry("explorer","File Explorer",Path.Combine(win,"explorer.exe")),Entry("edge","Microsoft Edge",Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.ProgramFilesX86),"Microsoft","Edge","Application","msedge.exe")),Entry("chrome","Google Chrome",Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.ProgramFiles),"Google","Chrome","Application","chrome.exe"))}){
                if(LocalExe(Str(e,"path")))list.Add(e);
            }
            Save(Apps,list);
        }
        // Blank, null, singleton and arrays are accepted. Invalid JSON is never overwritten.
        public static List<Dictionary<string,object>> Entries(){
            Defaults();object raw=Read(Apps);var root=Obj(raw);
            if(root!=null&&root.ContainsKey("apps"))raw=root["apps"];
            if(raw==null)return new List<Dictionary<string,object>>();
            var arr=raw as object[];
            if(arr==null){if(Obj(raw)==null)throw new FormatException("apps.json must contain an array of applications.");arr=new[]{raw};}
            var result=new List<Dictionary<string,object>>();
            foreach(object x in arr){if(x==null)continue;var item=Obj(x);if(item==null)throw new FormatException("Invalid entry in apps.json.");result.Add(item);}
            return result;
        }
        public static Dictionary<string,Dictionary<string,object>> Approved(List<Dictionary<string,object>> entries){
            var result=new Dictionary<string,Dictionary<string,object>>(StringComparer.OrdinalIgnoreCase);
            foreach(var e in entries){
                string id=Str(e,"id"),path=Str(e,"path"),name=Str(e,"name");
                if(!Id(id)||!LocalExe(path)||result.ContainsKey(id)||result.Count>=100)continue;
                if(String.IsNullOrWhiteSpace(name))name=Name(path);
                result[id]=Entry(id,name.Length>70?name.Substring(0,70):name,path);
            }return result;
        }
        public static string Base(string s){
            s=s.Trim().TrimEnd('/');if(!s.Contains("://"))s="http://"+s;
            Uri u;if(!Uri.TryCreate(s,UriKind.Absolute,out u)||u.Scheme!="http"||u.UserInfo!=""||u.AbsolutePath!="/"||u.Query!=""||u.Fragment!="")throw new FormatException("Enter Thingy's local HTTP address.");
            IPAddress a;
            if(IPAddress.TryParse(u.Host,out a)){byte[] p=a.GetAddressBytes();if(p.Length!=4||!(p[0]==10||p[0]==127||p[0]==172&&p[1]>=16&&p[1]<=31||p[0]==192&&p[1]==168))throw new FormatException("Use a private IPv4 address.");}
            else if(!Regex.IsMatch(u.Host,@"^[A-Za-z0-9-]+(?:\.local)?$"))throw new FormatException("Use a local hostname or private address.");
            return u.GetLeftPart(UriPartial.Authority);
        }
        public static string Token(string v){if(!Regex.IsMatch(v,@"^[A-Za-z0-9_-]{40,60}$"))throw new FormatException("Enter the pairing token from Thingy.");return v;}
        public static string[] ParseSetup(string value){
            if(String.IsNullOrWhiteSpace(value)||value.Length>1024)throw new FormatException("Copy the full setup code from Thingy Studio.");
            string[] lines=value.Trim().Replace("\r\n","\n").Split('\n');
            if(lines.Length!=3||lines[0].Trim()!="THINGY-PAIR-V1")throw new FormatException("Copy the three-line setup code from Thingy Studio.");
            return new[]{Base(lines[1]),Token(lines[2].Trim())};
        }
        public static void SavePair(string b,string t){
            byte[] encrypted=ProtectedData.Protect(Encoding.Unicode.GetBytes(t),null,DataProtectionScope.CurrentUser);
            Save(Connection,new { @base=b,token=BitConverter.ToString(encrypted).Replace("-","").ToLowerInvariant() });
        }
        public static string[] LoadPair(){
            if(!File.Exists(Connection))return null;
            var d=Obj(Read(Connection));string hex=Str(d,"token");
            if(hex.Length%2!=0||hex.Length==0)throw new FormatException("Invalid saved token.");
            byte[] enc=new byte[hex.Length/2];for(int i=0;i<enc.Length;i++)enc[i]=Convert.ToByte(hex.Substring(i*2,2),16);
            return new[]{Base(Str(d,"base")),Token(Encoding.Unicode.GetString(ProtectedData.Unprotect(enc,null,DataProtectionScope.CurrentUser)))};
        }
    }

    static class KeysNative {
        [StructLayout(LayoutKind.Sequential)] struct INPUT{public uint type;public UNION u;}
        [StructLayout(LayoutKind.Explicit)] struct UNION{[FieldOffset(0)]public KEYBOARD ki;[FieldOffset(0)]public MOUSE mi;[FieldOffset(0)]public HARDWARE hi;}
        [StructLayout(LayoutKind.Sequential)] struct KEYBOARD{public ushort wVk,wScan;public uint flags,time;public UIntPtr extra;}
        [StructLayout(LayoutKind.Sequential)] struct MOUSE{public int dx,dy;public uint data,flags,time;public UIntPtr extra;}
        [StructLayout(LayoutKind.Sequential)] struct HARDWARE{public uint msg;public ushort low,high;}
        [DllImport("user32.dll",SetLastError=true)] static extern uint SendInput(uint count,INPUT[] input,int size);
        static INPUT Entry(ushort key,bool up){INPUT i=new INPUT();i.type=1;i.u.ki.wVk=key;
            bool ext=(key>=0x21&&key<=0x2e)||key==0x5b||(key>=0xad&&key<=0xb3);
            i.u.ki.flags=(up?2u:0u)|(ext?1u:0u);return i;}
        static Dictionary<string,ushort> Codes(){
            var d=new Dictionary<string,ushort>{{"CTRL",0x11},{"ALT",0x12},{"SHIFT",0x10},{"WIN",0x5b},{"ENTER",0x0d},{"TAB",9},{"ESC",0x1b},{"SPACE",32},{"BACKSPACE",8},{"DELETE",0x2e},{"UP",0x26},{"DOWN",0x28},{"LEFT",0x25},{"RIGHT",0x27},{"HOME",0x24},{"END",0x23},{"PAGEUP",0x21},{"PAGEDOWN",0x22},{"VOLUMEUP",0xaf},{"VOLUMEDOWN",0xae},{"MUTE",0xad},{"PLAYPAUSE",0xb3},{"NEXTTRACK",0xb0},{"PREVTRACK",0xb1}};
            foreach(char c in "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789")d[c.ToString()]=(ushort)c;
            for(int i=1;i<=12;i++)d["F"+i]=(ushort)(0x6f+i);return d;
        }
        public static ushort[] Validate(string target){
            string[] keys=target.ToUpperInvariant().Split('+');var codes=Codes();
            var mods=new HashSet<string>{"CTRL","ALT","SHIFT","WIN"};
            if(keys.Length<1||keys.Length>5||keys.Distinct().Count()!=keys.Length||mods.Contains(keys[keys.Length-1])||keys.Any(k=>!codes.ContainsKey(k)))throw new FormatException("Invalid shortcut.");
            for(int i=0;i<keys.Length-1;i++)if(!mods.Contains(keys[i]))throw new FormatException("Invalid shortcut.");
            return keys.Select(k=>codes[k]).ToArray();
        }
        public static void Press(ushort[] codes){
            var inputs=codes.Select(k=>Entry(k,false)).Concat(codes.Reverse().Select(k=>Entry(k,true))).ToArray();
            if(SendInput((uint)inputs.Length,inputs,Marshal.SizeOf(typeof(INPUT)))!=(uint)inputs.Length){
                var ups=codes.Reverse().Select(k=>Entry(k,true)).ToArray();SendInput((uint)ups.Length,ups,Marshal.SizeOf(typeof(INPUT)));
                throw new InvalidOperationException("Windows rejected the shortcut (locked/elevated window).");
            }
        }
    }

    // The Windows Core Audio endpoint API. Query the actual default playback
    // and capture devices on each poll so changes made outside Thingy also
    // appear on the deck; never predict or persist a false mute state.
    static class AudioNative {
        [ComImport,Guid("BCDE0395-E52F-467C-8E3D-C4579291692E")]
        class DeviceEnumerator {}
        [ComImport,Guid("A95664D2-9614-4F35-A746-DE8DB63617E6"),InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
        interface IDeviceEnumerator {
            [PreserveSig] int EnumAudioEndpoints(int flow,uint mask,out IntPtr collection);
            [PreserveSig] int GetDefaultAudioEndpoint(int flow,int role,out IDevice device);
            [PreserveSig] int GetDevice([MarshalAs(UnmanagedType.LPWStr)] string id,out IDevice device);
            [PreserveSig] int RegisterEndpointNotificationCallback(IntPtr callback);
            [PreserveSig] int UnregisterEndpointNotificationCallback(IntPtr callback);
        }
        [ComImport,Guid("D666063F-1587-4E43-81F1-B948E807363F"),InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
        interface IDevice {
            [PreserveSig] int Activate(ref Guid iid,uint clsctx,IntPtr parameters,[MarshalAs(UnmanagedType.IUnknown)] out object instance);
            [PreserveSig] int OpenPropertyStore(uint mode,out IntPtr properties);
            [PreserveSig] int GetId(out IntPtr id);
            [PreserveSig] int GetState(out uint state);
        }
        // Keep the native vtable order, including methods we do not call.
        [ComImport,Guid("5CDF2C82-841E-4546-9722-0CF74078229A"),InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
        interface IEndpointVolume {
            [PreserveSig] int RegisterControlChangeNotify(IntPtr callback);
            [PreserveSig] int UnregisterControlChangeNotify(IntPtr callback);
            [PreserveSig] int GetChannelCount(out uint count);
            [PreserveSig] int SetMasterVolumeLevel(float level,ref Guid context);
            [PreserveSig] int SetMasterVolumeLevelScalar(float level,ref Guid context);
            [PreserveSig] int GetMasterVolumeLevel(out float level);
            [PreserveSig] int GetMasterVolumeLevelScalar(out float level);
            [PreserveSig] int SetChannelVolumeLevel(uint channel,float level,ref Guid context);
            [PreserveSig] int SetChannelVolumeLevelScalar(uint channel,float level,ref Guid context);
            [PreserveSig] int GetChannelVolumeLevel(uint channel,out float level);
            [PreserveSig] int GetChannelVolumeLevelScalar(uint channel,out float level);
            [PreserveSig] int SetMute([MarshalAs(UnmanagedType.Bool)] bool muted,ref Guid context);
            [PreserveSig] int GetMute([MarshalAs(UnmanagedType.Bool)] out bool muted);
            [PreserveSig] int GetVolumeStepInfo(out uint step,out uint steps);
            [PreserveSig] int VolumeStepUp(ref Guid context);
            [PreserveSig] int VolumeStepDown(ref Guid context);
            [PreserveSig] int QueryHardwareSupport(out uint mask);
            [PreserveSig] int GetVolumeRange(out float min,out float max,out float increment);
        }
        public sealed class EndpointState {
            public bool muted {get;set;}
            public int volume {get;set;}
        }
        static void Check(int hr){if(hr<0)Marshal.ThrowExceptionForHR(hr);}
        static void Release(object value){if(value!=null&&Marshal.IsComObject(value))Marshal.ReleaseComObject(value);}
        static T WithEndpoint<T>(bool capture,Func<IEndpointVolume,T> action){
            object enumerator=null,volume=null;IDevice device=null;
            try {
                enumerator=new DeviceEnumerator();
                // eRender=0, eCapture=1, eConsole=0: the Windows default endpoint.
                Check(((IDeviceEnumerator)enumerator).GetDefaultAudioEndpoint(capture?1:0,0,out device));
                Guid iid=typeof(IEndpointVolume).GUID;
                Check(device.Activate(ref iid,23,IntPtr.Zero,out volume)); // CLSCTX_ALL
                return action((IEndpointVolume)volume);
            }finally{Release(volume);Release(device);Release(enumerator);}
        }
        public static bool Capture(string target){
            switch(target){
                case "speaker_mute":case "volume_up":case "volume_down":return false;
                case "mic_mute":case "mic_up":case "mic_down":return true;
                default:throw new FormatException("Invalid audio action.");
            }
        }
        public static float Step(float scalar,bool up){
            if(Single.IsNaN(scalar)||Single.IsInfinity(scalar))throw new FormatException("Invalid volume.");
            return Math.Max(0f,Math.Min(1f,scalar+(up?0.05f:-0.05f)));
        }
        static EndpointState Read(bool capture){
            try{
                return WithEndpoint<EndpointState>(capture,endpoint=>{
                    bool muted;float level;Check(endpoint.GetMute(out muted));Check(endpoint.GetMasterVolumeLevelScalar(out level));
                    if(Single.IsNaN(level)||Single.IsInfinity(level))return null;
                    return new EndpointState{muted=muted,volume=(int)Math.Round(Math.Max(0f,Math.Min(1f,level))*100)};
                });
            }catch(Exception){return null;} // missing/disabled endpoint is unknown, not unmuted
        }
        // Per-application audio on the default Windows playback endpoint.
        [ComImport,Guid("77AA99A0-1BD6-484F-8BC7-2C654C9A9B6F"),InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
        interface ISessionManager {
            [PreserveSig] int GetAudioSessionControl(ref Guid id,uint flags,out IntPtr control);
            [PreserveSig] int GetSimpleAudioVolume(ref Guid id,uint flags,out IntPtr volume);
            [PreserveSig] int GetSessionEnumerator(out ISessionEnumerator enumerator);
        }
        [ComImport,Guid("E2F5BB11-0570-40CA-ACDD-3AA01277DEE8"),InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
        interface ISessionEnumerator {
            [PreserveSig] int GetCount(out int count);
            [PreserveSig] int GetSession(int index,[MarshalAs(UnmanagedType.IUnknown)] out object session);
        }
        [ComImport,Guid("BFB7FF88-7239-4FC9-8FA2-07C950BE9C6D"),InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
        interface ISessionControl2 {
            [PreserveSig] int GetState(out int state);
            [PreserveSig] int GetDisplayName(out IntPtr name);
            [PreserveSig] int SetDisplayName([MarshalAs(UnmanagedType.LPWStr)] string name,ref Guid context);
            [PreserveSig] int GetIconPath(out IntPtr path);
            [PreserveSig] int SetIconPath([MarshalAs(UnmanagedType.LPWStr)] string path,ref Guid context);
            [PreserveSig] int GetGroupingParam(out Guid id);
            [PreserveSig] int SetGroupingParam(ref Guid id,ref Guid context);
            [PreserveSig] int RegisterAudioSessionNotification(IntPtr callback);
            [PreserveSig] int UnregisterAudioSessionNotification(IntPtr callback);
            [PreserveSig] int GetSessionIdentifier(out IntPtr id);
            [PreserveSig] int GetSessionInstanceIdentifier(out IntPtr id);
            [PreserveSig] int GetProcessId(out uint pid);
            [PreserveSig] int IsSystemSoundsSession();
            [PreserveSig] int SetDuckingPreference([MarshalAs(UnmanagedType.Bool)] bool optOut);
        }
        [ComImport,Guid("87CE5498-68D6-44E5-9215-6DA47EF883D8"),InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
        interface ISessionVolume {
            [PreserveSig] int SetMasterVolume(float level,ref Guid context);
            [PreserveSig] int GetMasterVolume(out float level);
            [PreserveSig] int SetMute([MarshalAs(UnmanagedType.Bool)] bool mute,ref Guid context);
            [PreserveSig] int GetMute([MarshalAs(UnmanagedType.Bool)] out bool mute);
        }
        public static string ProcessKey(string name){
            name=(name??"").ToLowerInvariant();
            return Regex.IsMatch(name,@"^[a-z0-9._-]{1,48}$")?name:"";
        }
        static T WithSessions<T>(Func<List<Tuple<string,ISessionVolume,bool,float>>,T> action){
            object enumerator=null,manager=null;IDevice device=null;ISessionEnumerator sessions=null;
            var objects=new List<object>();var values=new List<Tuple<string,ISessionVolume,bool,float>>();
            try{
                enumerator=new DeviceEnumerator();
                Check(((IDeviceEnumerator)enumerator).GetDefaultAudioEndpoint(0,0,out device));
                Guid iid=typeof(ISessionManager).GUID;
                Check(device.Activate(ref iid,23,IntPtr.Zero,out manager));
                Check(((ISessionManager)manager).GetSessionEnumerator(out sessions));
                int count;Check(sessions.GetCount(out count));
                for(int i=0;i<Math.Min(count,128);i++){
                    object raw=null;
                    try{
                        Check(sessions.GetSession(i,out raw));objects.Add(raw);
                        var control=(ISessionControl2)raw;int state;Check(control.GetState(out state));if(state==2||control.IsSystemSoundsSession()==0)continue;
                        uint pid;Check(control.GetProcessId(out pid));if(pid==0||pid>Int32.MaxValue)continue;
                        string name;using(var process=Process.GetProcessById((int)pid)){name=ProcessKey(process.ProcessName);}
                        if(name=="")continue;
                        var volume=(ISessionVolume)raw;bool muted;float level;
                        Check(volume.GetMute(out muted));Check(volume.GetMasterVolume(out level));
                        if(Single.IsNaN(level)||Single.IsInfinity(level))continue;
                        values.Add(Tuple.Create(name,volume,muted,level));
                    }catch(Exception){}
                }
                return action(values);
            }finally{foreach(var raw in objects)Release(raw);Release(sessions);Release(manager);Release(device);Release(enumerator);}
        }
        public static Dictionary<string,EndpointState> AppSnapshot(){
            try{return WithSessions(values=>values.GroupBy(x=>x.Item1).Take(100).ToDictionary(g=>g.Key,g=>new EndpointState{
                muted=g.All(x=>x.Item3),volume=(int)Math.Round(Math.Max(0,Math.Min(1,g.Average(x=>x.Item4)))*100)
            }));}catch(Exception){return new Dictionary<string,EndpointState>();}
        }
        public static void ExecuteApp(string target,bool validate){
            var parts=target.Split(':');
            if(parts.Length!=2||ProcessKey(parts[1])!=parts[1]||parts[1]==""||!new[]{"mute","up","down"}.Contains(parts[0]))throw new FormatException("Invalid app audio action.");
            if(validate)return;
            WithSessions(values=>{
                var group=values.Where(x=>x.Item1==parts[1]).ToArray();
                if(group.Length==0)throw new InvalidOperationException("Application has no playback session.");
                Guid context=Guid.Empty;bool mute=!group.All(x=>x.Item3);
                foreach(var item in group){
                    if(parts[0]=="mute")Check(item.Item2.SetMute(mute,ref context));
                    else Check(item.Item2.SetMasterVolume(Step(item.Item4,parts[0]=="up"),ref context));
                }
                return true;
            });
        }
        public static object Snapshot(){
            return new {speaker=Read(false),microphone=Read(true)};
        }
        public static void Execute(string target,bool validate){
            bool capture=Capture(target);
            if(validate)return;
            WithEndpoint<bool>(capture,endpoint=>{
                Guid context=Guid.Empty;
                if(target.EndsWith("_mute",StringComparison.Ordinal)){
                    bool muted;Check(endpoint.GetMute(out muted));Check(endpoint.SetMute(!muted,ref context));
                }else{
                    float scalar;Check(endpoint.GetMasterVolumeLevelScalar(out scalar));
                    Check(endpoint.SetMasterVolumeLevelScalar(Step(scalar,target.EndsWith("_up",StringComparison.Ordinal)),ref context));
                }
                return true;
            });
        }
    }

    static class DesktopState {
        [DllImport("user32.dll")] static extern IntPtr GetForegroundWindow();
        [DllImport("user32.dll")] static extern uint GetWindowThreadProcessId(IntPtr window,out uint process);
        [DllImport("user32.dll",SetLastError=true)] [return:MarshalAs(UnmanagedType.Bool)] static extern bool LockWorkStation();
        public static object Snapshot(Dictionary<string,Dictionary<string,object>> apps){
            var names=new Dictionary<string,string>(StringComparer.OrdinalIgnoreCase);
            foreach(var pair in apps){try{var name=Path.GetFileNameWithoutExtension(Data.Str(pair.Value,"path"));if(name!=""&&!names.ContainsKey(name))names.Add(name,pair.Key);}catch{}}
            var running=new HashSet<string>();
            foreach(var p in Process.GetProcesses()){using(p){try{string id;if(names.TryGetValue(p.ProcessName,out id))running.Add(id);}catch{}}}
            string active="";try{uint pid;GetWindowThreadProcessId(GetForegroundWindow(),out pid);using(var p=Process.GetProcessById((int)pid)){string id;if(names.TryGetValue(p.ProcessName,out id))active=id;}}catch{}
            return new {version=CompanionUpdate.Current,foreground=active,running=running.OrderBy(x=>x).ToArray(),app_audio=AudioNative.AppSnapshot(),power=true};
        }
        public static void Power(string target){
            switch(target){
                case "lock":if(!LockWorkStation())throw new InvalidOperationException("Windows could not lock.");break;
                case "sleep":if(!Application.SetSuspendState(PowerState.Suspend,false,false))throw new InvalidOperationException("Windows could not sleep.");break;
                case "shutdown":case "restart":
                    Process.Start(new ProcessStartInfo(Path.Combine(Environment.SystemDirectory,"shutdown.exe"),target=="shutdown"?"/s /t 0":"/r /t 0"){UseShellExecute=false,CreateNoWindow=true});break;
                default:throw new FormatException("Invalid power action.");
            }
        }
    }

    sealed class Companion : Form {
        readonly object gate=new object();
        volatile SteamCatalog steam=SteamCatalog.Empty();
        readonly TextBox address=new TextBox(),token=new TextBox();
        readonly Label status=new Label(),detail=new Label(),deviceLabel=new Label(),appCount=new Label();
        readonly ListBox list=new ListBox();
        readonly TextBox search=new TextBox();
        readonly Button openStudio=new Button(),removeApp=new Button();
        readonly CheckBox manual=new CheckBox();
        readonly Panel manualPanel=new Panel();
        readonly List<int> visibleIndices=new List<int>();
        static readonly Color Ink=Color.FromArgb(27,36,52),Muted=Color.FromArgb(91,104,121),Blue=Color.FromArgb(47,111,225),Paper=Color.White;
        readonly CheckBox startup=new CheckBox();
        readonly NotifyIcon tray=new NotifyIcon();
        readonly System.Windows.Forms.Timer signalTimer=new System.Windows.Forms.Timer(),updateTimer=new System.Windows.Forms.Timer();
        readonly Label updateNote=new Label();
        Button updateButton;
        CompanionRelease availableUpdate;
        bool updateBusy=false;
        readonly EventWaitHandle showSignal;
        List<Dictionary<string,object>> entries=new List<Dictionary<string,object>>();
        Dictionary<string,Dictionary<string,object>> approved=new Dictionary<string,Dictionary<string,object>>();
        Dictionary<string,object> pickerResult;
        string baseUrl="", secret="",pickerId="",lastPicker="";
        volatile bool pickerOpen=false;
        bool closing=false,ready=false,appsValid=true;
        int generation=0; volatile bool stop=false;
        readonly string runKey=@"Software\Microsoft\Windows\CurrentVersion\Run";
        static Label LabelText(string text,Font font,Color color){
            return new Label{Text=text,AutoSize=true,Font=font,ForeColor=color,Margin=new Padding(0,5,0,4)};
        }
        Button ButtonStyle(string text,bool primary,EventHandler click){
            var b=new Button{Text=text,AutoSize=true,MinimumSize=new Size(90,36),Padding=new Padding(12,3,12,3),FlatStyle=FlatStyle.Flat,BackColor=primary?Blue:Paper,ForeColor=primary?Paper:Ink,Margin=new Padding(0,4,8,4)};
            b.FlatAppearance.BorderColor=primary?Blue:Color.FromArgb(203,213,225);b.Click+=click;return b;
        }
        static FlowLayoutPanel Flow(){return new FlowLayoutPanel{AutoSize=true,AutoSizeMode=AutoSizeMode.GrowAndShrink,Dock=DockStyle.Fill,WrapContents=true,Margin=new Padding(0)};}
        public Companion(EventWaitHandle signal,bool minimized){
            showSignal=signal;Text="Thingy Companion "+CompanionUpdate.Current;ClientSize=new Size(650,710);MinimumSize=new Size(620,640);StartPosition=FormStartPosition.CenterScreen;
            AutoScaleMode=AutoScaleMode.Font;Font=new Font("Segoe UI",10);Icon=SystemIcons.Application;BackColor=Color.FromArgb(243,246,250);ForeColor=Ink;
            var bold=new Font(Font,FontStyle.Bold);
            var panel=new TableLayoutPanel{Dock=DockStyle.Fill,Padding=new Padding(20),ColumnCount=1,RowCount=9};
            panel.ColumnStyles.Add(new ColumnStyle(SizeType.Percent,100));
            for(int i=0;i<9;i++)panel.RowStyles.Add(new RowStyle(i==4?SizeType.Percent:SizeType.AutoSize,i==4?100:0));
            Controls.Add(panel);
            var title=LabelText("Thingy Companion",new Font("Segoe UI",21,FontStyle.Bold),Ink);
            title.Margin=new Padding(0,0,0,10);panel.Controls.Add(title,0,0);
            var card=new TableLayoutPanel{AutoSize=true,AutoSizeMode=AutoSizeMode.GrowAndShrink,Dock=DockStyle.Top,BackColor=Paper,Padding=new Padding(14),ColumnCount=1,RowCount=5,Margin=new Padding(0,0,0,14)};
            card.ColumnStyles.Add(new ColumnStyle(SizeType.Percent,100));
            status.AutoSize=true;status.Font=new Font("Segoe UI",13,FontStyle.Bold);status.ForeColor=Muted;status.Text="Connect your Thingy";status.Margin=new Padding(0,0,0,5);
            deviceLabel.AutoSize=true;deviceLabel.ForeColor=Muted;deviceLabel.Text="Generate a setup code in Thingy Studio and paste it here.";deviceLabel.MaximumSize=new Size(530,0);
            card.Controls.Add(status,0,0);card.Controls.Add(deviceLabel,0,1);
            var buttons=Flow();var paste=ButtonStyle("Paste setup code",true,(s,e)=>PasteSetup());
            openStudio.Text="Open Thingy Studio";openStudio.AutoSize=true;openStudio.MinimumSize=new Size(150,36);openStudio.FlatStyle=FlatStyle.Flat;openStudio.FlatAppearance.BorderColor=Color.FromArgb(203,213,225);openStudio.BackColor=Paper;openStudio.ForeColor=Ink;openStudio.Enabled=false;openStudio.Click+=(s,e)=>OpenStudio();
            buttons.Controls.Add(paste);buttons.Controls.Add(openStudio);card.Controls.Add(buttons,0,2);
            manual.Text="Enter address and token manually";manual.AutoSize=true;manual.ForeColor=Muted;manual.Margin=new Padding(0,8,0,4);card.Controls.Add(manual,0,3);
            var form=new TableLayoutPanel{Dock=DockStyle.Top,AutoSize=true,AutoSizeMode=AutoSizeMode.GrowAndShrink,ColumnCount=1,RowCount=5,Margin=new Padding(0)};
            form.ColumnStyles.Add(new ColumnStyle(SizeType.Percent,100));
            form.Controls.Add(LabelText("Thingy address (e.g. http://192.168.0.42:8080)",bold,Muted),0,0);
            address.Dock=DockStyle.Top;address.AccessibleName="Thingy address";form.Controls.Add(address,0,1);
            form.Controls.Add(LabelText("Pairing token",bold,Muted),0,2);token.UseSystemPasswordChar=true;token.Dock=DockStyle.Top;token.AccessibleName="Pairing token";form.Controls.Add(token,0,3);
            var manualButtons=Flow();manualButtons.Controls.Add(ButtonStyle("Connect",true,(s,e)=>Pair()));manualButtons.Controls.Add(ButtonStyle("Open entered address",false,(s,e)=>OpenStudio(true)));form.Controls.Add(manualButtons,0,4);
            manualPanel.AutoSize=true;manualPanel.AutoSizeMode=AutoSizeMode.GrowAndShrink;manualPanel.Dock=DockStyle.Top;manualPanel.Controls.Add(form);card.Controls.Add(manualPanel,0,4);manualPanel.Visible=false;manual.CheckedChanged+=(s,e)=>{manualPanel.Visible=manual.Checked;};
            panel.Controls.Add(card,0,1);
            var appHeading=new TableLayoutPanel{AutoSize=true,Dock=DockStyle.Top,ColumnCount=2,Margin=new Padding(0)};
            appHeading.ColumnStyles.Add(new ColumnStyle(SizeType.Percent,100));appHeading.ColumnStyles.Add(new ColumnStyle(SizeType.AutoSize));
            appHeading.Controls.Add(LabelText("Approved applications",new Font("Segoe UI",13,FontStyle.Bold),Ink),0,0);appCount.AutoSize=true;appCount.ForeColor=Muted;appHeading.Controls.Add(appCount,1,0);panel.Controls.Add(appHeading,0,2);
            var filter=Flow();filter.Controls.Add(LabelText("Search",Font,Muted));search.Width=280;search.AccessibleName="Search approved applications";search.Margin=new Padding(8,3,0,6);search.TextChanged+=(s,e)=>FilterApps();filter.Controls.Add(search);panel.Controls.Add(filter,0,3);
            list.Dock=DockStyle.Fill;list.IntegralHeight=false;list.BackColor=Paper;list.ForeColor=Ink;list.BorderStyle=BorderStyle.FixedSingle;list.AccessibleName="Approved applications";list.SelectedIndexChanged+=(s,e)=>removeApp.Enabled=list.SelectedIndex>=0&&appsValid&&!pickerOpen;
            panel.Controls.Add(list,0,4);
            var row=Flow();row.Controls.Add(ButtonStyle("Add application…",true,(s,e)=>Choose("")));
            removeApp.Text="Remove selected";removeApp.AutoSize=true;removeApp.MinimumSize=new Size(135,36);removeApp.FlatStyle=FlatStyle.Flat;removeApp.FlatAppearance.BorderColor=Color.FromArgb(203,213,225);removeApp.BackColor=Paper;removeApp.Enabled=false;removeApp.Click+=(s,e)=>Remove();row.Controls.Add(removeApp);
            row.Controls.Add(ButtonStyle("Refresh",false,(s,e)=>Reload()));panel.Controls.Add(row,0,5);
            detail.AutoSize=true;detail.ForeColor=Muted;detail.MaximumSize=new Size(570,0);detail.Margin=new Padding(0,6,0,10);panel.Controls.Add(detail,0,6);
            var footer=Flow();startup.Text="Start with Windows";startup.AutoSize=true;startup.Margin=new Padding(0,10,12,5);footer.Controls.Add(startup);footer.Controls.Add(ButtonStyle("Minimize to tray",false,(s,e)=>Hide()));panel.Controls.Add(footer,0,7);
            var updateRow=Flow();
            updateButton=ButtonStyle("Check for updates",false,(s,e)=>UpdateClick());updateRow.Controls.Add(updateButton);
            updateNote.AutoSize=true;updateNote.MaximumSize=new Size(365,0);updateNote.ForeColor=Muted;updateNote.Margin=new Padding(5,10,0,5);
            updateNote.Text="Version "+CompanionUpdate.Current;updateRow.Controls.Add(updateNote);panel.Controls.Add(updateRow,0,8);
            tray.Icon=Icon;tray.Visible=true;tray.Text="Thingy Companion";var menu=new ContextMenuStrip();
            menu.Items.Add("Open Thingy Companion",null,(s,e)=>ShowWindow());menu.Items.Add("Open Thingy Studio",null,(s,e)=>OpenStudio());menu.Items.Add("Updates",null,(s,e)=>{ShowWindow();if(availableUpdate==null)CheckUpdate(true);});menu.Items.Add("Exit",null,(s,e)=>{closing=true;Close();});tray.ContextMenuStrip=menu;tray.DoubleClick+=(s,e)=>ShowWindow();tray.BalloonTipClicked+=(s,e)=>ShowWindow();
            FormClosing+=(s,e)=>{if(!closing&&e.CloseReason==CloseReason.UserClosing){e.Cancel=true;Hide();}else{stop=true;updateTimer.Stop();signalTimer.Stop();tray.Visible=false;tray.Dispose();}};
            try{using(var key=Registry.CurrentUser.OpenSubKey(runKey)){startup.Checked=key!=null&&key.GetValue("ThingyCompanion")!=null;}}catch{}
            if(startup.Checked)SetStartup();
            startup.CheckedChanged+=(s,e)=>SetStartup();
            Reload();
            try{var pair=Data.LoadPair();if(pair!=null){address.Text=pair[0];baseUrl=pair[0];secret=pair[1];ready=true;SetDeviceLabel();status.Text="Connecting…";}}
            catch(Exception e){detail.Text="Saved pairing could not be read. Paste a new setup code. "+e.Message;}
            signalTimer.Interval=250;signalTimer.Tick+=(s,e)=>{if(showSignal.WaitOne(0))ShowWindow();};signalTimer.Start();
            updateTimer.Interval=6*60*60*1000;updateTimer.Tick+=(s,e)=>CheckUpdate(false);
            Shown+=(s,e)=>{var worker=new Thread(Worker){IsBackground=true};worker.Start();var scanner=new Thread(ScanSteam){IsBackground=true};scanner.Start();CheckUpdate(false);updateTimer.Start();if(minimized&&ready)Hide();};
        }
        void UpdateUI(Action action){
            if(stop||IsDisposed)return;
            try{BeginInvoke((Action)(()=>{if(!stop&&!IsDisposed)action();}));}catch(InvalidOperationException){}
        }
        void UpdateClick(){
            if(updateBusy)return;
            if(availableUpdate==null){CheckUpdate(true);return;}
            var release=availableUpdate;
            if(MessageBox.Show(this,"Install Thingy Companion "+release.Version+"? The app will close and restart. Your pairing and approved apps will stay saved.",
                "Install update",MessageBoxButtons.OKCancel,MessageBoxIcon.Question)!=DialogResult.OK)return;
            updateBusy=true;updateButton.Enabled=false;updateNote.Text="Downloading and verifying…";
            ThreadPool.QueueUserWorkItem(_=>{
                try{
                    CompanionUpdate.DownloadAndStart(release);
                    UpdateUI(()=>{closing=true;Close();});
                }catch(Exception error){UpdateUI(()=>{
                    updateBusy=false;availableUpdate=null;updateButton.Enabled=true;updateButton.Text="Check for updates";updateNote.Text="Installation failed. Try again.";
                    MessageBox.Show(this,error.Message,"Thingy Companion update",MessageBoxButtons.OK,MessageBoxIcon.Warning);
                });}
            });
        }
        void CheckUpdate(bool interactive){
            if(updateBusy||stop)return;
            updateBusy=true;updateButton.Enabled=false;updateNote.Text="Checking GitHub…";
            ThreadPool.QueueUserWorkItem(_=>{
                try{
                    var release=CompanionUpdate.Check();
                    UpdateUI(()=>{
                        bool notify=release!=null&&(availableUpdate==null||!availableUpdate.Version.Equals(release.Version));
                        availableUpdate=release;updateBusy=false;updateButton.Enabled=true;
                        updateButton.Text=release==null?"Check for updates":"Install update";
                        updateNote.Text=release==null?"Up to date ("+CompanionUpdate.Current+")":"Version "+release.Version+" available";
                        if(notify&&!interactive)tray.ShowBalloonTip(5000,"Thingy Companion update","Version "+release.Version+" is available. Open the companion to install it.",ToolTipIcon.Info);
                    });
                }catch(Exception error){UpdateUI(()=>{
                    updateBusy=false;availableUpdate=null;updateButton.Enabled=true;updateButton.Text="Check for updates";updateNote.Text="Update check failed. Try again.";
                    if(interactive)MessageBox.Show(this,error.Message,"Thingy Companion update",MessageBoxButtons.OK,MessageBoxIcon.Warning);
                });}
            });
        }
        void SetDeviceLabel(){deviceLabel.Text=baseUrl+"  •  Closing the window keeps the companion running.";openStudio.Enabled=true;}
        void OpenStudio(bool entered=false){
            try{
                string b=entered?Data.Base(address.Text):baseUrl;
                if(String.IsNullOrEmpty(b)){manual.Checked=true;address.Focus();return;}
                Process.Start(new ProcessStartInfo(b+"/#pc"){UseShellExecute=true});
            }catch(Exception e){MessageBox.Show(this,e.Message,"Thingy Studio");}
        }
        void UsePair(string b,string t){
            Data.SavePair(b,t);lock(gate){baseUrl=b;secret=t;generation++;ready=true;pickerResult=null;pickerId="";lastPicker="";}
            address.Text=b;token.Clear();manual.Checked=false;SetDeviceLabel();status.ForeColor=Muted;status.Text="Connecting…";lastStatus="";
        }
        void PasteSetup(){
            try{
                string text=Clipboard.GetText();var pair=Data.ParseSetup(text);
                if(MessageBox.Show(this,"Connect to "+pair[0]+"?","Connect Thingy",MessageBoxButtons.OKCancel,MessageBoxIcon.Question)!=DialogResult.OK)return;
                UsePair(pair[0],pair[1]);
                try{if(Clipboard.GetText()==text)Clipboard.Clear();}catch{}
            }catch(Exception e){MessageBox.Show(this,e.Message,"Paste Thingy setup code");}
        }
        void ShowWindow(){if(!Visible)Show();WindowState=FormWindowState.Normal;Activate();BringToFront();}
        void SetStartup(){try{using(var k=Registry.CurrentUser.CreateSubKey(runKey)){if(startup.Checked)k.SetValue("ThingyCompanion","\""+Application.ExecutablePath+"\" --minimized");else k.DeleteValue("ThingyCompanion",false);}}catch(Exception e){detail.Text=e.Message;}}
        void Pair(){try{UsePair(Data.Base(address.Text),Data.Token(token.Text.Trim()));}catch(Exception e){MessageBox.Show(this,e.Message,"Thingy");}}
        void FilterApps(){
            string q=search.Text.Trim();int selected=list.SelectedIndex>=0&&list.SelectedIndex<visibleIndices.Count?visibleIndices[list.SelectedIndex]:-1;
            list.BeginUpdate();list.Items.Clear();visibleIndices.Clear();
            for(int i=0;i<entries.Count;i++){
                var item=entries[i];string id=Data.Str(item,"id"),n=Data.Str(item,"name");
                string title=String.IsNullOrWhiteSpace(n)?id:n;
                if(q.Length>0&&title.IndexOf(q,StringComparison.OrdinalIgnoreCase)<0)continue;
                visibleIndices.Add(i);list.Items.Add(title+(approved.ContainsKey(id)?"":" (unavailable)"));
            }
            int next=visibleIndices.IndexOf(selected);if(next>=0)list.SelectedIndex=next;list.EndUpdate();
            removeApp.Enabled=appsValid&&!pickerOpen&&list.SelectedIndex>=0;
        }
        void Reload(){
            try{
                var e=Data.Entries();var a=Data.Approved(e);
                lock(gate){entries=e;approved=a;appsValid=true;}
                FilterApps();appCount.Text=a.Count+" approved";
                detail.Text=(e.Count>a.Count?(e.Count-a.Count)+" unavailable. ":"")+"Only approved applications can be launched by Thingy.";
            }catch(Exception e){lock(gate){appsValid=false;entries=new List<Dictionary<string,object>>();approved=new Dictionary<string,Dictionary<string,object>>();}FilterApps();appCount.Text="Unavailable";detail.Text="Cannot read apps.json. Restore its backup, then Refresh. "+e.Message;}
        }
        void Remove(){int row=list.SelectedIndex;if(row<0||row>=visibleIndices.Count||!appsValid||pickerOpen)return;int i=visibleIndices[row];
            if(MessageBox.Show(this,"Remove access to "+list.Items[row]+"?","Thingy",MessageBoxButtons.YesNo)!=DialogResult.Yes)return;
            try{var current=Data.Entries();if(i>=current.Count||Data.Str(current[i],"id")!=Data.Str(entries[i],"id"))throw new InvalidOperationException("List changed. Refresh first.");current.RemoveAt(i);Data.Save(Data.Apps,current);Reload();}
            catch(Exception e){detail.Text=e.Message;}
        }
        void Choose(string request){
            if(pickerOpen){if(request!="")FinishPicker(request,"failed",null);return;}
            pickerOpen=true;bool priorTop=TopMost;string selected=null,state="cancelled";
            try {
                ShowWindow();TopMost=true;
                using(var dialog=new OpenFileDialog{Title="Thingy — choose a Windows application",Filter="Windows applications (*.exe)|*.exe",CheckFileExists=true,CheckPathExists=true,Multiselect=false,RestoreDirectory=true,InitialDirectory=Environment.GetFolderPath(Environment.SpecialFolder.ProgramFiles)}){
                    if(dialog.ShowDialog(this)!=DialogResult.OK)return;
                    string path=Path.GetFullPath(dialog.FileName);if(!Data.LocalExe(path))throw new FormatException("Choose an existing .exe on a local drive.");
                    var e=Data.Entries();
                    var old=e.FirstOrDefault(x=>String.Equals(Data.Str(x,"path"),path,StringComparison.OrdinalIgnoreCase)&&Data.Id(Data.Str(x,"id")));
                    if(old!=null)selected=Data.Str(old,"id");
                    else{
                        if(e.Count>=100)throw new InvalidOperationException("The allowlist is full. Remove an entry first.");
                        using(var hash=SHA256.Create()){selected="app_"+BitConverter.ToString(hash.ComputeHash(Encoding.UTF8.GetBytes(path.ToLowerInvariant()))).Replace("-","").ToLowerInvariant().Substring(0,24);}
                        if(e.Any(x=>String.Equals(Data.Str(x,"id"),selected,StringComparison.OrdinalIgnoreCase)))throw new InvalidOperationException("Conflicting app ID.");
                        e.Add(Data.Entry(selected,Data.Name(path),path));Data.Save(Data.Apps,e);
                    }
                    Reload();lock(gate){if(!approved.ContainsKey(selected))throw new InvalidOperationException("The selected app could not be published.");}state="selected";
                }
            }catch(Exception e){state="failed";detail.Text="File picker failed: "+e.Message;MessageBox.Show(this,detail.Text,"Thingy");}
            finally{TopMost=priorTop;pickerOpen=false;if(request!="")FinishPicker(request,state,selected);}
        }
        void FinishPicker(string id,string state,string selected){
            lock(gate){if(pickerId!=id)return;pickerResult=new Dictionary<string,object>{{"id",id},{"state",state},{"app_id",selected}};pickerId="";lastPicker=id;}
        }
        string lastStatus="";
        void DisplayStatus(string value){if(lastStatus==value)return;lastStatus=value;try{BeginInvoke((Action)(()=>{status.Text=value;status.ForeColor=value.StartsWith("Connected")?Color.FromArgb(16,123,80):value.StartsWith("Pairing rejected")||value.StartsWith("Action failed")?Color.FromArgb(165,52,55):Muted;tray.Text=value.Length>62?value.Substring(0,62):value;}));}catch(InvalidOperationException){}}
        static Dictionary<string,object> Poll(string b,string t,object body){
            var req=(HttpWebRequest)WebRequest.Create(b+"/api/pc");req.Method="POST";req.Proxy=null;req.AllowAutoRedirect=false;req.Timeout=8000;req.ReadWriteTimeout=8000;
            req.Headers[HttpRequestHeader.Authorization]="Bearer "+t;req.ContentType="application/json; charset=utf-8";
            byte[] data=Encoding.UTF8.GetBytes(Data.Json().Serialize(body));req.ContentLength=data.Length;
            using(var stream=req.GetRequestStream())stream.Write(data,0,data.Length);
            using(var response=(HttpWebResponse)req.GetResponse())using(var stream=new StreamReader(response.GetResponseStream(),Encoding.UTF8)){
                var result=Data.Obj(Data.Json().DeserializeObject(stream.ReadToEnd()));if(result==null)throw new FormatException("Invalid Thingy response.");return result;
            }
        }
        void ScanSteam(){
            while(!stop){try{steam=SteamLibrary.Scan();}catch{}for(int i=0;i<30&&!stop;i++)Thread.Sleep(1000);}
        }
        static void Run(Dictionary<string,object> a,Dictionary<string,Dictionary<string,object>> apps,SteamCatalog catalog,bool validate){
            string kind=Data.Str(a,"kind"),target=Data.Str(a,"target");
            if(kind=="app"){Dictionary<string,object> app;if(!apps.TryGetValue(target,out app)||!Data.LocalExe(Data.Str(app,"path")))throw new InvalidOperationException("App is not locally approved.");if(!validate)Process.Start(new ProcessStartInfo(Data.Str(app,"path")){UseShellExecute=true});}
            else if(kind=="steam"){catalog.Launch(target,validate);}
            else if(kind=="url"){Uri u;if(!Uri.TryCreate(target,UriKind.Absolute,out u)||(u.Scheme!="http"&&u.Scheme!="https")||u.UserInfo!=""||u.Host=="")throw new FormatException("Invalid website.");if(!validate)Process.Start(new ProcessStartInfo(u.AbsoluteUri){UseShellExecute=true});}
            else if(kind=="hotkey"){var codes=KeysNative.Validate(target);if(!validate)KeysNative.Press(codes);}
            else if(kind=="audio"){AudioNative.Execute(target,validate);}
            else if(kind=="app_audio"){AudioNative.ExecuteApp(target,validate);}
            else if(kind=="power"){if(validate||!Object.Equals(Data.Get(a,"confirmed"),true))throw new FormatException("Power action needs confirmation and cannot be a macro.");DesktopState.Power(target);}
            else throw new FormatException("Unsupported action.");
        }
        static int Delay(Dictionary<string,object> a){int n;if(!Int32.TryParse(Convert.ToString(Data.Get(a,"ms")),out n)||n<100||n>10000)throw new FormatException("Invalid macro wait.");return n;}
        static Dictionary<string,object>[] Macro(Dictionary<string,object> a,Dictionary<string,Dictionary<string,object>> apps,SteamCatalog catalog){
            var steps=Data.Array(Data.Get(a,"steps")).Select(Data.Obj).ToArray();if(steps.Length<1||steps.Length>12)throw new FormatException("Invalid macro size.");
            int total=0,actions=0;foreach(var step in steps){if(Data.Str(step,"kind")=="delay")total+=Delay(step);else{Run(step,apps,catalog,true);actions++;}}
            if(total>30000||actions==0)throw new FormatException("Invalid macro.");return steps;
        }
        void Worker(){
            Dictionary<string,object>[] steps=null;int idx=0,lastGeneration=-1;long due=0;var clock=Stopwatch.StartNew();
            while(!stop){
                string b,t;int gen;bool connected;Dictionary<string,Dictionary<string,object>> apps;Dictionary<string,object> result;
                lock(gate){b=baseUrl;t=secret;gen=generation;connected=ready;apps=approved;result=pickerResult;}
                if(!connected){Thread.Sleep(300);continue;}
                if(gen!=lastGeneration){lastGeneration=gen;steps=null;}
                try{
                    int wait=steps==null?1000:(int)Math.Max(0,Math.Min(250,due-clock.ElapsedMilliseconds));
                    if(result!=null)wait=0;
                    var catalog=steam;
                    var body=new {advanced=DesktopState.Snapshot(apps),audio_supported=true,audio=AudioNative.Snapshot(),steam_supported=true,steam_games=catalog.Games.Values.OrderBy(x=>x.Name,StringComparer.OrdinalIgnoreCase).Select(x=>new {id=x.Id,name=x.Name}).ToArray(),apps=apps.Select(x=>new{id=x.Key,name=Data.Str(x.Value,"name")}).ToArray(),picker_supported=true,picker_protocol=2,picker_result=result,macro_supported=true,macro_busy=steps!=null,wait_ms=wait};
                    var reply=Poll(b,t,body);
                    if(stop)break;
                    lock(gate){if(gen!=generation){steps=null;continue;}if(Object.ReferenceEquals(pickerResult,result))pickerResult=null;}
                    DisplayStatus("Connected · "+apps.Count+" apps · "+catalog.Games.Count+" Steam games"+(steps!=null?" · macro running":""));
                    string id=Data.Str(Data.Obj(Data.Get(reply,"picker")),"id");bool open=false;
                    lock(gate){if(Regex.IsMatch(id,@"^[a-f0-9]{32}$")&&pickerId==""&&id!=lastPicker&&steps==null){pickerId=id;open=true;}}
                    if(open){string request=id;BeginInvoke((Action)(()=>Choose(request)));}
                    if(steps!=null&&pickerOpen){steps=null;DisplayStatus("Macro cancelled while app chooser is open.");}
                    if(steps!=null){
                        while(idx<steps.Length&&clock.ElapsedMilliseconds>=due){var step=steps[idx++];if(Data.Str(step,"kind")=="delay"){due=clock.ElapsedMilliseconds+Delay(step);break;}Run(step,apps,steam,false);}
                        if(idx>=steps.Length&&clock.ElapsedMilliseconds>=due)steps=null;
                    }else{
                        bool picking;lock(gate){picking=pickerId!=""||pickerOpen;}
                        if(!picking)foreach(object raw in Data.Array(Data.Get(reply,"actions"))){
                            var action=Data.Obj(raw);
                            if(Data.Str(action,"kind")=="macro"){steps=Macro(action,apps,steam);idx=0;due=clock.ElapsedMilliseconds;break;}
                            Run(action,apps,steam,false);
                        }
                    }
                    Thread.Sleep(steps!=null?25:pickerOpen?400:75);
                }catch(WebException e){
                    steps=null;var response=e.Response as HttpWebResponse;bool forbidden=response!=null&&response.StatusCode==HttpStatusCode.Forbidden;if(response!=null)response.Close();
                    DisplayStatus(forbidden?"Pairing rejected — paste a new setup code.":"Disconnected — reconnecting…");Thread.Sleep(2000);
                }catch(Exception e){steps=null;DisplayStatus("Action failed: "+e.Message);Thread.Sleep(1000);}
            }
        }
    }
    static class Program {
        [STAThread] static void Main(string[] args){
            if(args.Length>0&&args[0]=="--apply-update"){CompanionUpdate.Apply(args);return;}
            bool first;
            using(var mutex=new Mutex(true,CompanionUpdate.MutexName,out first))
            using(var signal=new EventWaitHandle(false,EventResetMode.AutoReset,@"Local\ThingyCompanion-Show-0.11")){
                if(!first){signal.Set();return;}
                Application.EnableVisualStyles();Application.SetCompatibleTextRenderingDefault(false);
                try{Application.Run(new Companion(signal,args.Contains("--minimized")));}
                catch(Exception e){MessageBox.Show("Thingy could not start: "+e.Message,"Thingy");}
            }
        }
    }
}

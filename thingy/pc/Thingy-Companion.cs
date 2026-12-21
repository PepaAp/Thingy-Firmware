// Thingy 0.11.0. Windows Forms / .NET Framework 4.x; no PowerShell or admin.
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

    sealed class Companion : Form {
        readonly object gate=new object();
        volatile SteamCatalog steam=SteamCatalog.Empty();
        readonly TextBox address=new TextBox(),token=new TextBox();
        readonly Label status=new Label(),detail=new Label();
        readonly ListBox list=new ListBox();
        readonly CheckBox startup=new CheckBox();
        readonly NotifyIcon tray=new NotifyIcon();
        readonly System.Windows.Forms.Timer signalTimer=new System.Windows.Forms.Timer();
        readonly EventWaitHandle showSignal;
        List<Dictionary<string,object>> entries=new List<Dictionary<string,object>>();
        Dictionary<string,Dictionary<string,object>> approved=new Dictionary<string,Dictionary<string,object>>();
        Dictionary<string,object> pickerResult;
        string baseUrl="", secret="",pickerId="",lastPicker="";
        volatile bool pickerOpen=false;
        bool closing=false,ready=false,appsValid=true;
        int generation=0; volatile bool stop=false;
        readonly string runKey=@"Software\Microsoft\Windows\CurrentVersion\Run";
        public Companion(EventWaitHandle signal,bool minimized){
            showSignal=signal;Text="Thingy Companion 0.11.0";ClientSize=new Size(500,490);MinimumSize=new Size(516,530);StartPosition=FormStartPosition.CenterScreen;
            Font=new Font("Segoe UI",10);Icon=SystemIcons.Application;
            var panel=new TableLayoutPanel{Dock=DockStyle.Fill,Padding=new Padding(16),ColumnCount=1,RowCount=11};
            for(int i=0;i<11;i++)panel.RowStyles.Add(new RowStyle(i==8?SizeType.Percent:SizeType.AutoSize,i==8?100:0));
            Controls.Add(panel);panel.Controls.Add(new Label{Text="Thingy connection",AutoSize=true,Font=new Font(Font,FontStyle.Bold)},0,0);
            panel.Controls.Add(new Label{Text="Thingy address (e.g. http://192.168.0.42:8080)",AutoSize=true},0,1);
            address.Dock=DockStyle.Top;panel.Controls.Add(address,0,2);
            panel.Controls.Add(new Label{Text="Pairing token (from browser editor)",AutoSize=true},0,3);
            token.UseSystemPasswordChar=true;token.Dock=DockStyle.Top;panel.Controls.Add(token,0,4);
            var connect=new Button{Text="Connect / update pairing",AutoSize=true};connect.Click+=(s,e)=>Pair();
            var connectionRow=new FlowLayoutPanel{AutoSize=true,Dock=DockStyle.Top};connectionRow.Controls.Add(connect);
            startup.Text="Start with Windows";startup.AutoSize=true;connectionRow.Controls.Add(startup);panel.Controls.Add(connectionRow,0,5);
            status.AutoSize=true;status.Text="Not connected";panel.Controls.Add(status,0,6);
            panel.Controls.Add(new Label{Text="Approved applications",AutoSize=true,Font=new Font(Font,FontStyle.Bold)},0,7);
            list.Dock=DockStyle.Fill;panel.Controls.Add(list,0,8);
            var row=new FlowLayoutPanel{AutoSize=true,Dock=DockStyle.Top};var add=new Button{Text="Add app…",AutoSize=true};var remove=new Button{Text="Remove selected",AutoSize=true};var refresh=new Button{Text="Reload list",AutoSize=true};
            add.Click+=(s,e)=>Choose("");remove.Click+=(s,e)=>Remove();refresh.Click+=(s,e)=>Reload();row.Controls.AddRange(new Control[]{add,remove,refresh});panel.Controls.Add(row,0,9);
            detail.AutoSize=true;detail.MaximumSize=new Size(455,0);detail.Text="Close this window to keep Thingy in the system tray.";panel.Controls.Add(detail,0,10);
            tray.Icon=Icon;tray.Visible=true;tray.Text="Thingy Companion";var menu=new ContextMenuStrip();
            menu.Items.Add("Open Thingy Companion",null,(s,e)=>ShowWindow());menu.Items.Add("Exit",null,(s,e)=>{closing=true;Close();});tray.ContextMenuStrip=menu;tray.DoubleClick+=(s,e)=>ShowWindow();
            FormClosing+=(s,e)=>{if(!closing&&e.CloseReason==CloseReason.UserClosing){e.Cancel=true;Hide();}else{stop=true;tray.Visible=false;tray.Dispose();}};
            try{using(var key=Registry.CurrentUser.OpenSubKey(runKey)){startup.Checked=key!=null&&key.GetValue("ThingyCompanion")!=null;}}catch{}
            if(startup.Checked)SetStartup();
            startup.CheckedChanged+=(s,e)=>SetStartup();
            Reload();
            try{var pair=Data.LoadPair();if(pair!=null){address.Text=pair[0];token.Text=pair[1];baseUrl=pair[0];secret=pair[1];ready=true;}}
            catch(Exception e){detail.Text="Saved pairing could not be read. Enter a new token. "+e.Message;}
            signalTimer.Interval=250;signalTimer.Tick+=(s,e)=>{if(showSignal.WaitOne(0))ShowWindow();};signalTimer.Start();
            Shown+=(s,e)=>{var worker=new Thread(Worker){IsBackground=true};worker.Start();var scanner=new Thread(ScanSteam){IsBackground=true};scanner.Start();if(minimized&&ready)Hide();};
        }
        void ShowWindow(){if(!Visible)Show();WindowState=FormWindowState.Normal;Activate();BringToFront();}
        void SetStartup(){try{using(var k=Registry.CurrentUser.CreateSubKey(runKey)){if(startup.Checked)k.SetValue("ThingyCompanion","\""+Application.ExecutablePath+"\" --minimized");else k.DeleteValue("ThingyCompanion",false);}}catch(Exception e){detail.Text=e.Message;}}
        void Pair(){try{string b=Data.Base(address.Text),t=Data.Token(token.Text.Trim());Data.SavePair(b,t);lock(gate){baseUrl=b;secret=t;generation++;ready=true;pickerResult=null;pickerId="";lastPicker="";}status.Text="Connecting…";}catch(Exception e){MessageBox.Show(this,e.Message,"Thingy");}}
        void Reload(){
            try{
                var e=Data.Entries();var a=Data.Approved(e);
                lock(gate){entries=e;approved=a;appsValid=true;}
                list.Items.Clear();
                foreach(var item in e){string id=Data.Str(item,"id"),n=Data.Str(item,"name");list.Items.Add((String.IsNullOrWhiteSpace(n)?id:n)+(a.ContainsKey(id)?"":" (unavailable)"));}
                detail.Text=a.Count+" approved, "+(e.Count-a.Count)+" unavailable. Changes publish automatically.";
            }catch(Exception e){lock(gate){appsValid=false;approved=new Dictionary<string,Dictionary<string,object>>();}list.Items.Clear();detail.Text="Cannot read apps.json. Repair it or restore its backup, then Reload list. "+e.Message;}
        }
        void Remove(){int i=list.SelectedIndex;if(i<0||!appsValid||pickerOpen)return;
            if(MessageBox.Show(this,"Remove the selected approval?","Thingy",MessageBoxButtons.YesNo)!=DialogResult.Yes)return;
            try{var current=Data.Entries();if(i>=current.Count||Data.Str(current[i],"id")!=Data.Str(entries[i],"id"))throw new InvalidOperationException("List changed. Reload first.");current.RemoveAt(i);Data.Save(Data.Apps,current);Reload();}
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
        void DisplayStatus(string value){if(lastStatus==value)return;lastStatus=value;try{BeginInvoke((Action)(()=>{status.Text=value;tray.Text=value.Length>62?value.Substring(0,62):value;}));}catch(InvalidOperationException){}}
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
                    int wait=steps==null?2000:(int)Math.Max(0,Math.Min(250,due-clock.ElapsedMilliseconds));
                    if(result!=null)wait=0;
                    var catalog=steam;
                    var body=new {steam_supported=true,steam_games=catalog.Games.Values.OrderBy(x=>x.Name,StringComparer.OrdinalIgnoreCase).Select(x=>new {id=x.Id,name=x.Name}).ToArray(),apps=apps.Select(x=>new{id=x.Key,name=Data.Str(x.Value,"name")}).ToArray(),picker_supported=true,picker_protocol=2,picker_result=result,macro_supported=true,macro_busy=steps!=null,wait_ms=wait};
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
                    DisplayStatus(forbidden?"Pairing rejected. Generate a new token.":"Disconnected — reconnecting…");Thread.Sleep(2000);
                }catch(Exception e){steps=null;DisplayStatus("Action failed: "+e.Message);Thread.Sleep(1000);}
            }
        }
    }
    static class Program {
        [STAThread] static void Main(string[] args){
            bool first;
            using(var mutex=new Mutex(true,@"Local\ThingyCompanion-0.11",out first))
            using(var signal=new EventWaitHandle(false,EventResetMode.AutoReset,@"Local\ThingyCompanion-Show-0.11")){
                if(!first){signal.Set();return;}
                Application.EnableVisualStyles();Application.SetCompatibleTextRenderingDefault(false);
                try{Application.Run(new Companion(signal,args.Contains("--minimized")));}
                catch(Exception e){MessageBox.Show("Thingy could not start: "+e.Message,"Thingy");}
            }
        }
    }
}

// Updates are sourced only from the owner's public GitHub release, not the LAN.
using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Globalization;
using System.IO;
using System.Net;
using System.Security.Cryptography;
using System.Text;
using System.Text.RegularExpressions;
using System.Threading;
using System.Windows.Forms;

[assembly: System.Reflection.AssemblyVersion(Thingy.CompanionUpdate.Current+".0")]
[assembly: System.Reflection.AssemblyFileVersion(Thingy.CompanionUpdate.Current+".0")]

namespace Thingy {
    internal sealed class CompanionRelease {
        public readonly Version Version;
        public readonly string Name, Hash;
        public readonly int Size;
        public CompanionRelease(Version version,string name,string hash,int size){Version=version;Name=name;Hash=hash;Size=size;}
    }

    internal static class CompanionUpdate {
        public const string Current="0.11.6";
        internal const string MutexName=@"Local\ThingyCompanion-0.11";
        const string Repo="PepaAp/Thingy-Firmware",Tag="thingy-app-updates";
        const string Api="https://api.github.com/repos/"+Repo+"/releases";
        const string Download="https://github.com/"+Repo+"/releases/download/"+Tag+"/";
        const int MaxExe=16*1024*1024;
        static readonly Regex AssetName=new Regex(@"\AThingy-Companion-v([0-9]+\.[0-9]+\.[0-9]+)\.exe\z",RegexOptions.CultureInvariant);
        static readonly Regex Sha=new Regex(@"\A[a-fA-F0-9]{64}\z",RegexOptions.CultureInvariant);

        internal static bool AllowedUri(Uri uri,bool download){
            if(uri==null||!uri.IsAbsoluteUri||uri.Scheme!="https"||!uri.IsDefaultPort||uri.UserInfo!="")return false;
            string host=uri.Host;
            return download?(host=="github.com"||host=="release-assets.githubusercontent.com"||host=="objects.githubusercontent.com"):host=="api.github.com";
        }
        // Both metadata and executable downloads have hard size limits. No LAN
        // response, pairing token, redirect to an arbitrary host, or shell is used.
        static byte[] Read(Uri uri,int limit,bool download){
            ServicePointManager.SecurityProtocol=SecurityProtocolType.Tls12;
            for(int redirects=0;redirects<6;redirects++){
                if(!AllowedUri(uri,download))throw new IOException("Unexpected GitHub redirect.");
                var request=(HttpWebRequest)WebRequest.Create(uri);
                request.UserAgent="ThingyCompanion/"+Current;request.AllowAutoRedirect=false;
                request.Timeout=15000;request.ReadWriteTimeout=15000;
                request.Accept=download?"application/octet-stream":"application/vnd.github+json";
                if(!download)request.Headers["X-GitHub-Api-Version"]="2022-11-28";
                using(var response=(HttpWebResponse)request.GetResponse()){
                    int code=(int)response.StatusCode;
                    if(code==301||code==302||code==303||code==307||code==308){
                        string location=response.Headers["Location"];
                        if(String.IsNullOrEmpty(location))throw new IOException("GitHub redirect has no destination.");
                        uri=new Uri(uri,location);continue;
                    }
                    if(code!=200||response.ContentLength>limit)throw new IOException("Unexpected GitHub response or asset size.");
                    using(var stream=response.GetResponseStream())using(var bytes=new MemoryStream()){
                        var clock=Stopwatch.StartNew();byte[] buffer=new byte[32768];int count;
                        while((count=stream.Read(buffer,0,buffer.Length))>0){
                            if(bytes.Length+count>limit||clock.Elapsed.TotalSeconds>90)throw new IOException("GitHub download exceeded its limit.");
                            bytes.Write(buffer,0,count);
                        }
                        return bytes.ToArray();
                    }
                }
            }
            throw new IOException("Too many GitHub redirects.");
        }
        static object Json(string url){return Data.Json().DeserializeObject(Encoding.UTF8.GetString(Read(new Uri(url),1024*1024,false)));}
        internal static CompanionRelease Select(IEnumerable<object> assets,Version installed){
            Version newest=installed;Dictionary<string,object> selected=null;
            foreach(object item in assets){
                var asset=Data.Obj(item);string name=Data.Str(asset,"name");
                var match=AssetName.Match(name);Version version;
                if(!match.Success||!Version.TryParse(match.Groups[1].Value,out version)||version.ToString()!=match.Groups[1].Value)continue;
                if(version.CompareTo(newest)>0){newest=version;selected=asset;}
                else if(selected!=null&&version.Equals(newest))throw new FormatException("Duplicate companion update.");
            }
            if(selected==null)return null;
            string hash=Data.Str(selected,"digest");
            object raw=Data.Get(selected,"size");long size;
            if(Data.Str(selected,"state")!="uploaded"||!hash.StartsWith("sha256:",StringComparison.Ordinal)||!Sha.IsMatch(hash.Substring(7))||
                !Int64.TryParse(Convert.ToString(raw,CultureInfo.InvariantCulture),NumberStyles.None,CultureInfo.InvariantCulture,out size)||size<2||size>MaxExe)
                throw new FormatException("The newest companion release has no valid SHA-256 digest or size.");
            return new CompanionRelease(newest,Data.Str(selected,"name"),hash.Substring(7).ToLowerInvariant(),(int)size);
        }
        public static CompanionRelease Check(){
            var release=Data.Obj(Json(Api+"/tags/"+Tag));
            object draft=Data.Get(release,"draft");
            long id;
            if(Data.Str(release,"tag_name")!=Tag||!(draft is bool)||(bool)draft||
                !Int64.TryParse(Convert.ToString(Data.Get(release,"id"),CultureInfo.InvariantCulture),NumberStyles.None,CultureInfo.InvariantCulture,out id)||id<=0)
                throw new FormatException("Unexpected GitHub release.");
            var all=new List<object>();
            for(int page=1;page<=20;page++){
                var assets=Json(Api+"/"+id.ToString(CultureInfo.InvariantCulture)+"/assets?per_page=100&page="+page) as object[];
                if(assets==null||assets.Length>100)throw new FormatException("Invalid GitHub asset list.");
                all.AddRange(assets);
                if(assets.Length<100)return Select(all,new Version(Current));
            }
            throw new IOException("Too many release assets.");
        }
        internal static string Hash(byte[] bytes){
            using(var sha=SHA256.Create())return BitConverter.ToString(sha.ComputeHash(bytes)).Replace("-","").ToLowerInvariant();
        }
        internal static string HashFile(string path){
            using(var sha=SHA256.Create())using(var stream=File.OpenRead(path))return BitConverter.ToString(sha.ComputeHash(stream)).Replace("-","").ToLowerInvariant();
        }
        internal static void Verify(CompanionRelease release,byte[] bytes){
            if(release==null||release.Version.CompareTo(new Version(Current))<=0||
                bytes.Length!=release.Size||bytes.Length<2||bytes[0]!='M'||bytes[1]!='Z'||!String.Equals(Hash(bytes),release.Hash,StringComparison.OrdinalIgnoreCase))
                throw new IOException("Companion download failed integrity verification.");
        }

        // Stage in the installation directory so NTFS File.Replace is atomic.
        // The helper is a copy of the running executable, not a downloaded script.
        public static void DownloadAndStart(CompanionRelease release){
            if(release==null||release.Version.CompareTo(new Version(Current))<=0||
                release.Name!="Thingy-Companion-v"+release.Version+".exe"||!Sha.IsMatch(release.Hash)||release.Size<2||release.Size>MaxExe)
                throw new FormatException("Invalid companion update.");
            byte[] data=Read(new Uri(Download+release.Name),release.Size,true);Verify(release,data);
            string target=Path.GetFullPath(Application.ExecutablePath),parent=Path.GetDirectoryName(target);
            string stage=Path.Combine(parent,".thingy-update-"+Guid.NewGuid().ToString("N"));
            Directory.CreateDirectory(stage);
            bool started=false;
            try{
                string candidate=Path.Combine(stage,"candidate.exe"),helper=Path.Combine(stage,"updater.exe");
                File.WriteAllBytes(candidate,data);
                if(FileVersionInfo.GetVersionInfo(candidate).FileVersion!=release.Version+".0")
                    throw new IOException("The downloaded executable has the wrong version.");
                File.Copy(target,helper);
                using(var process=Process.Start(new ProcessStartInfo(helper,"--apply-update "+Process.GetCurrentProcess().Id+" "+Quote(target)+" "+release.Hash){
                    UseShellExecute=false,WorkingDirectory=parent})){
                    if(process==null)throw new IOException("Unable to start update installer.");
                    started=true;
                }
            }finally{
                if(!started)try{Directory.Delete(stage,true);}catch{}
            }
        }
        static string Quote(string path){
            // A Windows executable path cannot contain a quote or end in a slash.
            if(path.IndexOf('"')>=0||!path.EndsWith(".exe",StringComparison.OrdinalIgnoreCase))throw new IOException("Invalid executable path.");
            return "\""+path+"\"";
        }
        static bool Same(string a,string b){return String.Equals(a,b,StringComparison.OrdinalIgnoreCase);}
        static void Start(string target){
            using(var process=Process.Start(new ProcessStartInfo(target){UseShellExecute=false,WorkingDirectory=Path.GetDirectoryName(target)})){
                if(process==null)throw new IOException("Unable to restart Thingy Companion.");
            }
        }
        public static void Apply(string[] args){
            string target=null,backup=null;
            bool replaced=false,owns=false,validatedTarget=false,oldExited=false;
            try{
                int pid;
                if(args.Length!=4||!Int32.TryParse(args[1],out pid)||pid<=0||!Sha.IsMatch(args[3]))throw new FormatException("Invalid update installer arguments.");
                string helper=Path.GetFullPath(Application.ExecutablePath);
                string stage=Path.GetDirectoryName(helper);
                target=Path.GetFullPath(args[2]);
                if(!Same(Path.GetFileName(helper),"updater.exe")||
                    !Regex.IsMatch(Path.GetFileName(stage),@"\A\.thingy-update-[a-f0-9]{32}\z")||
                    !Same(Path.GetDirectoryName(stage),Path.GetDirectoryName(target))||
                    !target.EndsWith(".exe",StringComparison.OrdinalIgnoreCase))
                    throw new IOException("Invalid update staging directory.");
                string candidate=Path.Combine(stage,"candidate.exe");backup=Path.Combine(stage,"previous.exe");
                if(!File.Exists(candidate)||!File.Exists(target)||File.Exists(backup)||new FileInfo(candidate).Length>MaxExe||
                    !Same(HashFile(candidate),args[3])||!Same(HashFile(target),HashFile(helper)))
                    throw new IOException("Staged update or existing executable failed verification.");
                validatedTarget=true;
                try{using(var previous=Process.GetProcessById(pid)){
                    if(!previous.WaitForExit(30000))throw new IOException("Thingy Companion is still running. Exit it and retry.");
                }}catch(ArgumentException){} // Process has already exited.
                oldExited=true;
                using(var mutex=new Mutex(false,MutexName)){
                    try{
                        try{owns=mutex.WaitOne(10000);}catch(AbandonedMutexException){owns=true;}
                        if(!owns)throw new IOException("Another Thingy Companion is running.");
                        // Recheck after the old program has closed.
                        if(!Same(HashFile(candidate),args[3])||!Same(HashFile(target),HashFile(helper)))throw new IOException("Staged files changed.");
                        File.Replace(candidate,target,backup);
                        replaced=true;
                    }finally{if(owns){mutex.ReleaseMutex();owns=false;}}
                }
                Start(target);
                // Keep the old binary in this staging folder as a manual rollback.
            }catch(Exception error){
                string note=error.Message;
                if(replaced){
                    try{File.Replace(backup,target,null);Start(target);note+="\nThe previous version was restored.";}
                    catch(Exception recovery){note+="\nCould not automatically restore the previous executable: "+recovery.Message+"\nBackup: "+backup;}
                }
                else if(validatedTarget&&oldExited){
                    try{Start(target);note+="\nThe previous version was restarted.";}
                    catch(Exception recovery){note+="\nPlease restart your existing companion manually: "+recovery.Message;}
                }
                MessageBox.Show(note,"Thingy Companion update",MessageBoxButtons.OK,MessageBoxIcon.Warning);
            }
        }
    }
}

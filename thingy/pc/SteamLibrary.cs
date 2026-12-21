// Local Steam discovery. Only game names and numeric AppIDs leave this PC.
using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Linq;
using System.Text;
using System.Text.RegularExpressions;
using Microsoft.Win32;

namespace Thingy {
    internal sealed class SteamGame {
        public string Id, Name, Manifest, Install;
    }
    internal sealed class SteamCatalog {
        public readonly string Exe;
        public readonly Dictionary<string,SteamGame> Games;
        public SteamCatalog(string exe, Dictionary<string,SteamGame> games){Exe=exe;Games=games;}
        public static SteamCatalog Empty(){return new SteamCatalog("",new Dictionary<string,SteamGame>());}
        public static bool ValidId(string s){uint n;return s!=null&&Regex.IsMatch(s,@"^[1-9][0-9]{0,9}$")&&UInt32.TryParse(s,out n);}
        public void Launch(string id,bool validate){
            SteamGame game;
            if(!ValidId(id)||!Games.TryGetValue(id,out game)||!File.Exists(game.Manifest)||!Directory.Exists(game.Install)||!File.Exists(Exe))
                throw new InvalidOperationException("Steam game is not installed. Refresh Steam and try again.");
            // The executable comes from local Steam discovery, never from the Pi.
            // No launch arguments other than a validated, installed numeric AppID.
            if(!validate)Process.Start(new ProcessStartInfo(Exe,"-applaunch "+id){UseShellExecute=true,WorkingDirectory=Path.GetDirectoryName(Exe)});
        }
    }

    // Minimal Valve KeyValues text parser (libraryfolders.vdf and appmanifest).
    // Only string values/objects are needed. Limits and errors keep corrupt
    // manifests from breaking the other games or companion heartbeat.
    internal sealed class SteamVdf {
        readonly string src; int index;
        SteamVdf(string value){src=value;}
        void Skip(){
            while(index<src.Length){
                if(Char.IsWhiteSpace(src[index])||src[index]=='\uFEFF'){index++;continue;}
                if(index+1<src.Length&&src[index]=='/'&&src[index+1]=='/'){
                    while(index<src.Length&&src[index]!='\n')index++;
                    continue;
                }
                break;
            }
        }
        string Token(){
            Skip();if(index>=src.Length)return null;char c=src[index++];
            if(c=='{'||c=='}')return c.ToString();
            var value=new StringBuilder();
            if(c=='"'){
                while(index<src.Length){
                    c=src[index++];
                    if(c=='"')return value.ToString();
                    if(c=='\\'&&index<src.Length&&(src[index]=='\\'||src[index]=='"'))c=src[index++];
                    value.Append(c);
                }
                throw new FormatException("Unclosed VDF string.");
            }
            value.Append(c);
            while(index<src.Length&&!Char.IsWhiteSpace(src[index])&&src[index]!='{'&&src[index]!='}')value.Append(src[index++]);
            return value.ToString();
        }
        Dictionary<string,object> Node(int depth){
            if(depth>32)throw new FormatException("VDF nesting limit.");
            var d=new Dictionary<string,object>(StringComparer.OrdinalIgnoreCase);
            while(true){
                string key=Token();
                if(key==null){if(depth>0)throw new FormatException("Truncated VDF object.");return d;}
                if(key=="}"){if(depth==0)throw new FormatException("Unexpected VDF brace.");return d;}
                if(key=="{")throw new FormatException("Unexpected VDF brace.");
                string val=Token();if(val==null||val=="}")throw new FormatException("Missing VDF value.");
                d[key]=val=="{"?(object)Node(depth+1):val;
            }
        }
        public static Dictionary<string,object> Read(string path,int limit){
            using(var f=new FileStream(path,FileMode.Open,FileAccess.Read,FileShare.ReadWrite|FileShare.Delete)){
                if(f.Length>limit)throw new FormatException("VDF file too large.");
                byte[] b=new byte[(int)f.Length];int pos=0,n;
                while(pos<b.Length&&(n=f.Read(b,pos,b.Length-pos))>0)pos+=n;
                return new SteamVdf(Encoding.UTF8.GetString(b,0,pos)).Node(0);
            }
        }
        public static Dictionary<string,object> Obj(Dictionary<string,object> d,string key){
            object v;return d!=null&&d.TryGetValue(key,out v)?v as Dictionary<string,object>:null;
        }
        public static string Str(Dictionary<string,object> d,string key){
            object v;return d!=null&&d.TryGetValue(key,out v)?v as string??"": "";
        }
    }

    internal static class SteamLibrary {
        static void AddRoot(List<string> roots,string value){
            if(String.IsNullOrWhiteSpace(value))return;
            try{
                if(!Regex.IsMatch(value,@"^[A-Za-z]:[\\/]"))return;
                string path=Path.GetFullPath(value.Trim()).TrimEnd('\\','/');
                if(path.Length==2&&path[1]==':')path+="\\";
                if(Directory.Exists(path)&&!roots.Contains(path,StringComparer.OrdinalIgnoreCase))roots.Add(path);
            }catch{}
        }
        static void RegistryRoot(List<string> roots,RegistryKey hive){
            try{using(var key=hive.OpenSubKey(@"Software\Valve\Steam")){
                if(key==null)return;
                AddRoot(roots,key.GetValue("SteamPath") as string);
                AddRoot(roots,key.GetValue("InstallPath") as string);
                string exe=key.GetValue("SteamExe") as string;
                if(!String.IsNullOrWhiteSpace(exe))AddRoot(roots,Path.GetDirectoryName(exe));
            }}catch{}
        }
        public static SteamCatalog Scan(){
            var roots=new List<string>();
            RegistryRoot(roots,Registry.CurrentUser);
            foreach(var view in new[]{RegistryView.Registry32,RegistryView.Registry64}){
                try{using(var hive=RegistryKey.OpenBaseKey(RegistryHive.LocalMachine,view))RegistryRoot(roots,hive);}catch{}
            }
            AddRoot(roots,Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.ProgramFilesX86),"Steam"));
            AddRoot(roots,Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.ProgramFiles),"Steam"));
            string root=roots.FirstOrDefault(x=>File.Exists(Path.Combine(x,"steam.exe")));
            return root==null?SteamCatalog.Empty():ScanRoot(root);
        }
        internal static SteamCatalog ScanRoot(string root){
            var games=new Dictionary<string,SteamGame>();
            string exe=Path.Combine(root,"steam.exe");
            if(!File.Exists(exe))return SteamCatalog.Empty();
            var libraries=new List<string>();AddRoot(libraries,root);
            // Steam supports libraries on other drives, plus legacy VDF layouts.
            foreach(string path in new[]{Path.Combine(root,"steamapps","libraryfolders.vdf"),Path.Combine(root,"config","libraryfolders.vdf")}){
                try{
                    var folders=SteamVdf.Obj(SteamVdf.Read(path,2*1024*1024),"libraryfolders");
                    if(folders==null)continue;
                    foreach(var kv in folders){
                        if(!Regex.IsMatch(kv.Key,@"^[0-9]+$"))continue;
                        AddRoot(libraries,kv.Value as string??SteamVdf.Str(kv.Value as Dictionary<string,object>,"path"));
                        if(libraries.Count>=64)break;
                    }
                }catch{}
            }
            foreach(string library in libraries.Take(64)){
                try{
                    foreach(string path in Directory.EnumerateFiles(Path.Combine(library,"steamapps"),"appmanifest_*.acf").Take(2500)){
                        try{
                            var d=SteamVdf.Obj(SteamVdf.Read(path,256*1024),"AppState");
                            if(d==null)continue;
                            string id=SteamVdf.Str(d,"appid"),name=SteamVdf.Str(d,"name"),dir=SteamVdf.Str(d,"installdir");
                            uint flags;
                            if(!SteamCatalog.ValidId(id)||id=="228980"||games.ContainsKey(id)||!String.Equals(Path.GetFileName(path),"appmanifest_"+id+".acf",StringComparison.OrdinalIgnoreCase)||String.IsNullOrWhiteSpace(name)||String.IsNullOrWhiteSpace(dir))continue;
                            // Fully installed (4) can be combined with update flags.
                            if(!UInt32.TryParse(SteamVdf.Str(d,"StateFlags"),out flags)||(flags&4)==0)continue;
                            if(dir=="."||dir==".."||dir.IndexOfAny(Path.GetInvalidFileNameChars())>=0||dir.Contains("\\")||dir.Contains("/"))continue;
                            string install=Path.Combine(library,"steamapps","common",dir);
                            if(!Directory.Exists(install))continue;
                            name=name.Trim();if(name.Length>100)name=name.Substring(0,100);
                            games[id]=new SteamGame{Id=id,Name=name,Manifest=path,Install=install};
                            if(games.Count>=1000)return new SteamCatalog(exe,games);
                        }catch{}
                    }
                }catch{}
            }
            return new SteamCatalog(exe,games);
        }
    }
}

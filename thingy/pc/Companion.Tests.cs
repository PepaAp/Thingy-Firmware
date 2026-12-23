// Pure setup-code parser regression tests. No network or Windows actions.
using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Threading;
namespace Thingy {
    static class CompanionTests {
        static void Reject(string value){
            try{Data.ParseSetup(value);}catch(FormatException){return;}
            throw new Exception("Invalid pairing code accepted");
        }
        static Dictionary<string,object> Asset(string version,byte[] bytes){
            return new Dictionary<string,object>{{"name","Thingy-Companion-v"+version+".exe"},{"digest","sha256:"+CompanionUpdate.Hash(bytes)},{"size",bytes.Length},{"state","uploaded"}};
        }
        static void ExpectFailure(Action action){
            try{action();}catch(FormatException){return;}catch(IOException){return;}
            throw new Exception("Invalid update was accepted");
        }
        static void TestUpdates(){
            var current=new Version(CompanionUpdate.Current);
            string newest=new Version(current.Major,current.Minor,current.Build+10).ToString();
            string intermediate=new Version(current.Major,current.Minor,current.Build+1).ToString();
            byte[] binary={77,90,1,2,3};
            var latest=Asset(newest,binary);
            var assets=new object[]{Asset(intermediate,binary),new Dictionary<string,object>{{"name","manifest.json"}},latest,Asset(CompanionUpdate.Current,binary)};
            var release=CompanionUpdate.Select(assets,current);
            if(release==null||release.Version.ToString()!=newest)throw new Exception("Latest cumulative release not selected");
            if(CompanionUpdate.Select(new object[]{Asset(CompanionUpdate.Current,binary),Asset("0.0.1",binary)},current)!=null)throw new Exception("Downgrade/equal version selected");
            CompanionUpdate.Verify(release,binary);
            ExpectFailure(()=>CompanionUpdate.Verify(release,new byte[]{77,90,1,2,4}));
            ExpectFailure(()=>CompanionUpdate.Verify(release,new byte[]{77,90}));
            ExpectFailure(()=>CompanionUpdate.Select(new object[]{latest,latest},current));
            latest["digest"]="";ExpectFailure(()=>CompanionUpdate.Select(assets,current));latest["digest"]="sha256:"+CompanionUpdate.Hash(binary);
            latest["size"]=999999999;ExpectFailure(()=>CompanionUpdate.Select(assets,current));latest["size"]=binary.Length;
            latest["state"]="starter";ExpectFailure(()=>CompanionUpdate.Select(assets,current));
            if(!CompanionUpdate.AllowedUri(new Uri("https://api.github.com/repos/PepaAp/Thingy-Firmware"),false)||
               !CompanionUpdate.AllowedUri(new Uri("https://release-assets.githubusercontent.com/asset"),true)||
               CompanionUpdate.AllowedUri(new Uri("http://github.com/download"),true)||
               CompanionUpdate.AllowedUri(new Uri("https://github.com.evil.example/download"),true)||
               CompanionUpdate.AllowedUri(new Uri("https://github.com:8443/download"),true)||
               CompanionUpdate.AllowedUri(new Uri("https://other.example/download"),true))
                throw new Exception("Unexpected HTTPS update host policy");
            if(FileVersionInfo.GetVersionInfo(typeof(CompanionUpdate).Assembly.Location).FileVersion!=CompanionUpdate.Current+".0")throw new Exception("Windows file version mismatch");
            // Exercise the file replacement primitive without touching the actual executable or local settings.
            string directory=Path.Combine(Path.GetTempPath(),"thingy-update-test-"+Guid.NewGuid().ToString("N"));
            Directory.CreateDirectory(directory);
            try{
                string target=Path.Combine(directory,"thingy.exe"),candidate=Path.Combine(directory,"candidate.exe"),backup=Path.Combine(directory,"previous.exe");
                File.WriteAllText(target,"old");File.WriteAllText(candidate,"new");
                File.Replace(candidate,target,backup);
                if(File.ReadAllText(target)!="new"||File.ReadAllText(backup)!="old")throw new Exception("Windows rollback backup mismatch");
                File.Replace(backup,target,null);
                if(File.ReadAllText(target)!="old")throw new Exception("Windows rollback restore mismatch");
            }finally{Directory.Delete(directory,true);}
        }
        static void TestUpdateInstaller(){
            string directory=Path.Combine(Path.GetTempPath(),"thingy update test "+Guid.NewGuid().ToString("N"));
            string stage=Path.Combine(directory,".thingy-update-"+Guid.NewGuid().ToString("N"));
            Directory.CreateDirectory(stage);
            try{
                string self=typeof(CompanionTests).Assembly.Location;
                string target=Path.Combine(directory,"target.exe"),helper=Path.Combine(stage,"updater.exe"),candidate=Path.Combine(stage,"candidate.exe");
                File.Copy(self,target);File.Copy(self,helper);File.Copy(self,candidate);
                using(var stream=new FileStream(candidate,FileMode.Append))stream.WriteByte(0x42); // distinguish the valid PE from its old copy
                string oldHash=CompanionUpdate.HashFile(target),newHash=CompanionUpdate.HashFile(candidate);
                using(var old=Process.Start(new ProcessStartInfo(target,"--update-test-wait"){UseShellExecute=false,CreateNoWindow=true}))
                using(var installer=Process.Start(new ProcessStartInfo(helper,"--apply-update "+old.Id+" \""+target+"\" "+newHash){UseShellExecute=false,CreateNoWindow=true})){
                    if(!installer.WaitForExit(45000)){installer.Kill();throw new Exception("Staged installer did not finish");}
                    if(!old.WaitForExit(5000))throw new Exception("Old companion did not exit");
                }
                string marker=Path.Combine(directory,"restarted.txt");
                for(int i=0;i<100&&!File.Exists(marker);i++)Thread.Sleep(100);
                if(!File.Exists(marker)||CompanionUpdate.HashFile(target)!=newHash||CompanionUpdate.HashFile(Path.Combine(stage,"previous.exe"))!=oldHash)
                    throw new Exception("Installer failed to replace, back up and restart the executable");
                // Let the restarted synthetic program finish before deleting it.
                Thread.Sleep(500);
            }finally{Directory.Delete(directory,true);}
        }
        static int Main(string[] args){
            if(args.Length>0&&args[0]=="--apply-update"){CompanionUpdate.Apply(args);return 0;}
            if(args.Length>0&&args[0]=="--update-test-wait"){Thread.Sleep(1500);return 0;}
            if(Path.GetFileName(typeof(CompanionTests).Assembly.Location)=="target.exe"){
                File.WriteAllText(Path.Combine(Path.GetDirectoryName(typeof(CompanionTests).Assembly.Location),"restarted.txt"),"OK");
                return 0;
            }
            string token=new string('x',43);
            var pair=Data.ParseSetup("THINGY-PAIR-V1\r\nhttp://192.168.1.42:8080\r\n"+token);
            if(pair[0]!="http://192.168.1.42:8080"||pair[1]!=token)throw new Exception("Pairing code mismatch");
            var host=Data.ParseSetup("THINGY-PAIR-V1\nhttp://thingy.local:8080\n"+token);
            if(host[0]!="http://thingy.local:8080")throw new Exception("Local hostname mismatch");
            Reject("https://example.com");
            Reject("THINGY-PAIR-V1\nhttp://8.8.8.8\n"+token);
            Reject("THINGY-PAIR-V1\nhttp://thingy.local:8080/path\n"+token);
            Reject("THINGY-PAIR-V1\nhttp://thingy.local:8080\nwrong");
            Reject("THINGY-PAIR-V1\nhttp://thingy.local:8080\n"+token+"\nextra");
            if(!AudioNative.Capture("mic_mute")||AudioNative.Capture("speaker_mute"))throw new Exception("Audio endpoint mismatch");
            if(AudioNative.Step(0.98f,true)!=1f||AudioNative.Step(0.02f,false)!=0f||Math.Abs(AudioNative.Step(0.5f,true)-0.55f)>0.001f)throw new Exception("Volume step mismatch");
            bool rejected=false;try{AudioNative.Capture("arbitrary command");}catch(FormatException){rejected=true;}
            if(!rejected)throw new Exception("Invalid audio action accepted");
            if(AudioNative.ProcessKey("Spotify")!="spotify"||AudioNative.ProcessKey("bad/path")!="")throw new Exception("Invalid process key");
            AudioNative.ExecuteApp("mute:spotify",true);AudioNative.ExecuteApp("up:chrome",true);
            rejected=false;try{AudioNative.ExecuteApp("exec:cmd",true);}catch(FormatException){rejected=true;}
            if(!rejected)throw new Exception("Invalid per-app action accepted");
            TestUpdates();TestUpdateInstaller();
            Console.WriteLine("Pairing, audio, GitHub update selection, integrity and rollback tests passed.");
            return 0;
        }
    }
}

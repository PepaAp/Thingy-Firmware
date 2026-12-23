// Pure setup-code parser regression tests. No network or Windows actions.
using System;
namespace Thingy {
    static class CompanionTests {
        static void Reject(string value){
            try{Data.ParseSetup(value);}catch(FormatException){return;}
            throw new Exception("Invalid pairing code accepted");
        }
        static int Main(){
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
            Console.WriteLine("Pairing, endpoint and app audio validation tests passed.");
            return 0;
        }
    }
}

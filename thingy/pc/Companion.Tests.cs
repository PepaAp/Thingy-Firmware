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
            Console.WriteLine("Pairing setup code tests passed.");
            return 0;
        }
    }
}

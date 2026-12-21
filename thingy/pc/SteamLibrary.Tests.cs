// Run only against synthetic fixture files; never launches a real executable.
using System;
using System.IO;
using System.Linq;
using System.Text;
namespace Thingy {
    internal static class SteamLibraryTests {
        static void Assert(bool condition,string detail){if(!condition)throw new Exception(detail);}
        static string Escape(string s){return s.Replace("\\","\\\\").Replace("\"","\\\"");}
        static void Manifest(string lib,string id,string name,string flags,string dirname){
            string apps=Path.Combine(lib,"steamapps");
            Directory.CreateDirectory(Path.Combine(apps,"common",dirname));
            File.WriteAllText(Path.Combine(apps,"appmanifest_"+id+".acf"),"\"AppState\" { \"appid\" \""+id+"\" \"name\" \""+Escape(name)+"\" \"StateFlags\" \""+flags+"\" \"installdir\" \""+dirname+"\" \"UserConfig\" { \"language\" \"english\" } }",Encoding.UTF8);
        }
        public static int Main(){
            string temp=Path.Combine(Path.GetTempPath(),"ThingySteamTest-"+Guid.NewGuid().ToString("N"));
            try {
                string root=Path.Combine(temp,"Steam"),alt=Path.Combine(temp,"Second Library");
                Directory.CreateDirectory(root);File.WriteAllBytes(Path.Combine(root,"steam.exe"),new byte[0]);
                Manifest(root,"440","Example \"game\"","4","Game One");
                Manifest(alt,"730","Other game","260","Game Two");
                Manifest(alt,"999","Incomplete","2","Pending");
                Manifest(root,"228980","Redistributables","4","Common");
                File.WriteAllText(Path.Combine(root,"steamapps","libraryfolders.vdf"),"// fixture\n\"libraryfolders\" { \"0\" { \"path\" \""+Escape(root)+"\" } \"1\" { \"path\" \""+Escape(alt)+"\" \"apps\" { \"730\" \"123\" } } }",Encoding.UTF8);
                File.WriteAllText(Path.Combine(root,"steamapps","appmanifest_100.acf"),"\"AppState\" {",Encoding.UTF8);
                var catalog=SteamLibrary.ScanRoot(root);
                Assert(catalog.Games.Keys.OrderBy(x=>x).SequenceEqual(new[]{"440","730"}),"Expected two installed games in separate libraries");
                Assert(catalog.Games["440"].Name=="Example \"game\"","Escaped game name");
                catalog.Launch("440",true); // validates only
                bool denied=false;try{catalog.Launch("440 -console",true);}catch(InvalidOperationException){denied=true;}
                Assert(denied,"Reject arbitrary launch arguments");
                Directory.Delete(catalog.Games["440"].Install,true);
                denied=false;try{catalog.Launch("440",true);}catch(InvalidOperationException){denied=true;}
                Assert(denied,"Reject removed game");
                Console.WriteLine("Steam library fixture checks passed.");return 0;
            }catch(Exception e){Console.Error.WriteLine(e.Message);return 1;}
            finally{try{Directory.Delete(temp,true);}catch{}}
        }
    }
}

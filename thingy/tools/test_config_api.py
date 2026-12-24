#!/usr/bin/env python3
"""Exercise the local editor, including authentication and the PC action spool."""
import base64, json, os, subprocess, sys, tempfile, time, unittest, urllib.request, urllib.error, http.cookiejar
from pathlib import Path
from PIL import Image
import io, zipfile
ROOT=Path(__file__).resolve().parents[1]
class ConfigAPI(unittest.TestCase):
    def test_source_companion_zip_matches_repository(self):
        pc=ROOT/"pc"
        with zipfile.ZipFile(pc/"Thingy-Windows-Companion.zip") as archive:
            names=set(archive.namelist())
            self.assertTrue({"Thingy-Companion.cs","SteamLibrary.cs","CompanionUpdate.cs","Build-Thingy.cmd","Start-Thingy.cmd","README.txt"}<=names)
            for name in names:
                self.assertEqual(archive.read(name),(pc/name).read_bytes(),name)
    def test_round_trip(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory=Path(tmp)/"thingy"
            port=18787
            env=dict(os.environ,XDG_CONFIG_HOME=tmp,THINGY_CONFIG_PORT=str(port))
            child=subprocess.Popen([sys.executable,str(ROOT/"tools/config_server.py")],env=env,stdout=subprocess.DEVNULL)
            base=f"http://127.0.0.1:{port}"
            client=urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
            def req(path,data=None,headers=None,opener=client):
                h={"Content-Type":"application/json"};h.update(headers or {})
                if path=="/api/pc" and isinstance(data,dict):data={"wait_ms":0,**data}
                r=urllib.request.Request(base+path,data=None if data is None else json.dumps(data).encode(),headers=h)
                with opener.open(r,timeout=8) as response:
                    return json.loads(response.read())
            def denied(code,fn):
                with self.assertRaises(urllib.error.HTTPError) as e:fn()
                self.assertEqual(e.exception.code,code)
            try:
                for _ in range(60):
                    if (directory/"editor-info.json").exists():break
                    time.sleep(.1)
                pin=json.loads((directory/"editor-info.json").read_text())["pin"]
                denied(403,lambda:req("/api/config"))
                denied(403,lambda:req("/api/login",{"pin":"wrong"}))
                denied(403,lambda:req("/api/login",{"pin":pin},{"Origin":"http://other.local"}))
                req("/api/login",{"pin":pin})
                config=req("/api/config")
                config["pages"] += [json.loads(json.dumps(config["pages"][0]))]
                config["pages"][0]["buttons"][0].update(label="Browser",kind="url",target="https://example.com")
                config["pages"][1]["buttons"][0].update(label="Copy",kind="hotkey",target="CTRL+C")
                config["pages"][0]["buttons"][1].update(label="Page 2",kind="page",target="1")
                config["clock"].update(layout="split",photo="figma",weather=True)
                img=io.BytesIO();Image.new("RGB",(640,360),"#789abc").save(img,format="JPEG")
                image=req("/api/upload",{"kind":"photo","data":base64.b64encode(img.getvalue()).decode()})["id"]
                config["picture"]["photos"]=[image]
                config["weather"].update(photo="figma",unit="F")
                saved=req("/api/config",config)
                self.assertEqual(len(saved["pages"]),2);self.assertEqual(saved["clock"]["layout"],"split")
                self.assertEqual(saved["picture"]["photos"],[image]);self.assertEqual(saved["weather"]["unit"],"F")
                with Image.open(directory/"media"/f"{image}-screen.png") as im:self.assertEqual(im.size,(800,480))
                denied(409,lambda:req("/api/config",config))
                saved["pages"][0]["buttons"][0]["target"]="file:///etc/passwd"
                denied(400,lambda:req("/api/config",saved))
                saved["pages"][0]["buttons"][0]["target"]="https://example.com"
                denied(403,lambda:req("/api/pc",{}))
                token=req("/api/pair",{})["token"]; headers={"Authorization":"Bearer "+token}
                self.assertEqual(req("/api/pc",{"apps":[{"id":"notepad","name":"Notepad"}]},headers)["actions"],[])
                self.assertTrue(req("/api/status")["pc"])
                for idx,age in [(0,0),(1,10)]:
                    (directory/"deck-actions"/f"{idx}.json").write_text(json.dumps({"page":0,"button":0,"revision":saved["revision"],"at":time.time()-age}))
                self.assertEqual(req("/api/pc",{},headers)["actions"],[{"kind":"url","target":"https://example.com","label":"Browser"}])
                # Only a paired, up-to-date PC can open the local chooser.
                denied(400,lambda:req("/api/pick-app",{}))
                denied(403,lambda:req("/api/pick-app",{},opener=urllib.request.build_opener()))
                apps=[{"id":"notepad","name":"Notepad"}]
                pc={"apps":apps,"picker_supported":True}
                req("/api/pc",pc,headers)
                picker=req("/api/pick-app",{})
                self.assertEqual(picker["state"],"requested")
                denied(400,lambda:req("/api/pick-app",{}))
                self.assertEqual(req("/api/pc",pc,headers)["picker"],{"id":picker["id"]})
                self.assertEqual(req("/api/status")["picker"]["state"],"opening")
                # Touch actions while user is in the picker are discarded.
                (directory/"deck-actions/picker.json").write_text(json.dumps({"page":0,"button":0,"revision":saved["revision"],"at":time.time()}))
                self.assertEqual(req("/api/pc",pc,headers)["actions"],[])
                added={"id":"app_test","name":"Example","path":"C:\\PRIVATE\\app.exe"}
                pc["apps"]=apps+[added]
                pc["picker_result"]={"id":"invalid","state":"selected","app_id":"app_test"}
                req("/api/pc",pc,headers)
                self.assertEqual(req("/api/status")["picker"]["state"],"opening")
                pc["picker_result"]["id"]=picker["id"]
                req("/api/pc",pc,headers)
                status=req("/api/status")
                self.assertEqual(status["picker"],{"id":picker["id"],"state":"selected","app_id":"app_test","name":"Example"})
                self.assertNotIn("path",status["apps"][-1])
                pc.pop("picker_result")
                picker=req("/api/pick-app",{})
                self.assertEqual(req("/api/pc",pc,headers)["picker"],{"id":picker["id"]})
                pc["picker_result"]={"id":picker["id"],"state":"cancelled"}
                req("/api/pc",pc,headers)
                self.assertEqual(req("/api/status")["picker"]["state"],"cancelled")
                pc.pop("picker_result",None);pc["picker_protocol"]=2;pc["wait_ms"]=0
                picker=req("/api/pick-app",{})
                self.assertEqual(req("/api/pc",pc,headers)["picker"],{"id":picker["id"]})
                # Lost response: deliver the identical request until acknowledged.
                self.assertEqual(req("/api/pc",pc,headers)["picker"],{"id":picker["id"]})
                pc["picker_result"]={"id":picker["id"],"state":"failed"}
                self.assertEqual(req("/api/pc",pc,headers)["actions"],[])
                self.assertEqual(req("/api/status")["picker"]["state"],"failed")
                pc.pop("picker_result",None);pc.pop("picker_protocol",None)

                # Legacy labels remain visible by default; hidden titles are persisted.
                self.assertTrue(saved["pages"][0]["buttons"][0]["show_label"])
                saved["pages"][0]["buttons"][2].update(
                    kind="macro",label="Work session",show_label=False,target="",
                    steps=[{"kind":"app","target":"notepad"},
                           {"kind":"app","target":"app_test"},
                           {"kind":"delay","ms":500},
                           {"kind":"url","target":"https://example.com"},
                           {"kind":"hotkey","target":"CTRL+C"}])
                saved=req("/api/config",saved)
                tile=saved["pages"][0]["buttons"][2]
                self.assertFalse(tile["show_label"]);self.assertEqual(tile["label"],"Work session")
                self.assertEqual(len(tile["steps"]),5)
                for bad in [
                    [],[{"kind":"macro","steps":tile["steps"]}],
                    [{"kind":"app","target":"C:/Windows/cmd.exe"}],
                    [{"kind":"url","target":"file:///etc/passwd"}],
                    [{"kind":"hotkey","target":"NOT_A_KEY"}],
                    [{"kind":"delay","ms":500}],
                    [{"kind":"delay","ms":10001},{"kind":"app","target":"notepad"}],
                    [{"kind":"delay","ms":10000}]*4+[{"kind":"app","target":"notepad"}],
                    [{"kind":"app","target":"notepad"}]*13
                ]:
                    invalid=json.loads(json.dumps(saved));invalid["pages"][0]["buttons"][2]["steps"]=bad
                    denied(400,lambda:req("/api/config",invalid))
                def tap(i,name):
                    (directory/"deck-actions"/(name+".json")).write_text(json.dumps({"page":0,"button":i,"revision":saved["revision"],"at":time.time()}))
                # Older companions receive no macro payload.
                pc.pop("picker_result",None);pc["wait_ms"]=0
                tap(2,"01");self.assertEqual(req("/api/pc",pc,headers)["actions"],[])
                # New companions get a single ordered macro, not interleaved commands.
                pc["macro_supported"]=True;pc["macro_busy"]=False
                tap(2,"01");tap(0,"02")
                self.assertEqual(req("/api/pc",pc,headers)["actions"],[{"kind":"macro","label":"Work session","steps":tile["steps"]}])
                self.assertTrue(req("/api/status")["macro_busy"])
                self.assertTrue(json.loads((directory/"pc-status.json").read_text())["macro_busy"])
                pc["macro_busy"]=True;tap(0,"03")
                self.assertEqual(req("/api/pc",pc,headers)["actions"],[])
                denied(400,lambda:req("/api/pick-app",{}))
                pc["macro_busy"]=False;req("/api/pc",pc,headers)
                self.assertFalse(req("/api/status")["macro_busy"])
                tap(0,"04")
                self.assertEqual(req("/api/pc",pc,headers)["actions"],[{"kind":"url","target":"https://example.com","label":"Browser"}])
                # Steam catalog contains only validated AppIDs and names.
                pc.update(steam_supported=True,steam_games=[
                    {"id":"440","name":"Team Fortress 2","path":"C:/private"},
                    {"id":"730","name":"Counter-Strike 2"},
                    {"id":"440 -console","name":"Invalid"},{"id":"4294967296","name":"Overflow"}])
                req("/api/pc",pc,headers)
                steam=req("/api/status")
                self.assertTrue(steam["steam_supported"])
                self.assertEqual(steam["steam_games"],[{"id":"730","name":"Counter-Strike 2"},{"id":"440","name":"Team Fortress 2"}])
                self.assertEqual(json.loads((directory/"pc-status.json").read_text())["steam_ids"],["730","440"])
                denied(403,lambda:req("/api/steam-art",{"appid":"440"},opener=urllib.request.build_opener()))
                denied(400,lambda:req("/api/steam-art",{"appid":"99999"}))
                # Artwork cache serves previously imported valid media, without internet.
                icon=req("/api/upload",{"kind":"icon","data":base64.b64encode(img.getvalue()).decode()})["id"]
                (directory/"steam-art.json").write_text(json.dumps({"440":icon}))
                self.assertEqual(req("/api/steam-art",{"appid":"440"})["id"],icon)
                saved["pages"][0]["buttons"][3].update(kind="steam",target="440",label="TF2",icon=icon,steam_art=icon)
                saved["pages"][0]["buttons"][4].update(kind="macro",label="Games",steps=[{"kind":"steam","target":"440"},{"kind":"delay","ms":500},{"kind":"steam","target":"730"}])
                saved=req("/api/config",saved)
                self.assertEqual(saved["pages"][0]["buttons"][3]["steam_art"],icon)
                for bad in ["0","440 -console","steam://run/440","4294967296"]:
                    invalid=json.loads(json.dumps(saved));invalid["pages"][0]["buttons"][3]["target"]=bad
                    denied(400,lambda:req("/api/config",invalid))
                    invalid=json.loads(json.dumps(saved));invalid["pages"][0]["buttons"][4]["steps"][0]["target"]=bad
                    denied(400,lambda:req("/api/config",invalid))
                tap(3,"steam-1")
                self.assertEqual(req("/api/pc",pc,headers)["actions"],[{"kind":"steam","target":"440","label":"TF2"}])
                tap(4,"steam-2")
                self.assertEqual(req("/api/pc",pc,headers)["actions"],[{"kind":"macro","label":"Games","steps":saved["pages"][0]["buttons"][4]["steps"]}])
                # Uninstalled games and older companions are not sent Steam actions.
                pc["steam_games"]=[{"id":"730","name":"Counter-Strike 2"}]
                req("/api/pc",pc,headers)
                tap(3,"steam-3");tap(4,"steam-4")
                self.assertEqual(req("/api/pc",pc,headers)["actions"],[])
                pc.pop("steam_supported");pc.pop("steam_games")
                tap(3,"steam-5");tap(4,"steam-6")
                self.assertEqual(req("/api/pc",pc,headers)["actions"],[])
                self.assertFalse(req("/api/status")["steam_supported"])
                # Local app shortcuts never become actions for the remote PC.
                buttons=saved["pages"][0]["buttons"]
                self.assertEqual(buttons[0]["icon_size"],100)
                buttons[8].update(kind="thingy_app",target="spotify",icon_size=55)
                buttons[9].update(kind="audio",target="mic_mute",label="Mic",icon=icon,muted_icon=icon,muted_color="#ff0000",icon_size=30)
                buttons[10].update(kind="audio",target="volume_up",icon_size=5)
                saved=req("/api/config",saved)
                buttons=saved["pages"][0]["buttons"]
                self.assertEqual((buttons[8]["target"],buttons[8]["icon_size"]),("spotify",55))
                self.assertEqual((buttons[9]["muted_icon"],buttons[9]["muted_color"],buttons[9]["icon_size"]),(icon,"#ff0000",30))
                self.assertEqual(buttons[10]["icon_size"],25)
                for i,bad in [(8,"settings"),(9,"run arbitrary command"),(10,"mute")]:
                    invalid=json.loads(json.dumps(saved));invalid["pages"][0]["buttons"][i]["target"]=bad
                    denied(400,lambda:req("/api/config",invalid))
                tap(8,"local");tap(9,"legacy-audio")
                self.assertEqual(req("/api/pc",pc,headers)["actions"],[])
                self.assertFalse(req("/api/status")["audio_supported"])
                pc.update(audio_supported=True,audio={"speaker":{"muted":False,"volume":40},"microphone":{"muted":True,"volume":60}})
                req("/api/pc",pc,headers)
                self.assertEqual(req("/api/status")["audio"],pc["audio"])
                self.assertEqual(json.loads((directory/"pc-status.json").read_text())["audio"],pc["audio"])
                tap(8,"local");tap(9,"mic");tap(10,"volume")
                self.assertEqual(req("/api/pc",pc,headers)["actions"],[
                    {"kind":"audio","target":"mic_mute","label":"Mic"},{"kind":"audio","target":"volume_up","label":""}])
                pc["audio"]["microphone"]["muted"]=False
                req("/api/pc",pc,headers)
                self.assertFalse(json.loads((directory/"pc-status.json").read_text())["audio"]["microphone"]["muted"])
                pc["audio"]={"microphone":{"muted":"false","volume":50},"speaker":{"muted":False,"volume":101}}
                tap(9,"missing");tap(10,"invalid")
                self.assertEqual(req("/api/pc",pc,headers)["actions"],[])
                self.assertEqual(req("/api/status")["audio"],{})
                # Legacy and advanced config round-trip, app sessions and explicit power confirmation.
                saved["dashboard"]={"enabled":True,"tiles":["clock_widget","deck","pc_widget","weather_widget","spotify","empty"],"color":"#123456","photo":""}
                saved["pages"][0]["profile_app"]="notepad"
                saved["pages"][0]["buttons"][5].update(kind="app_audio",target="mute:spotify",icon="icon:music",shape="circle",text_size=24,icon_x=10,text_position="top")
                saved["pages"][0]["buttons"][6].update(kind="power",target="shutdown")
                saved["pages"][0]["buttons"][7].update(kind="app",target="notepad",active_when_running=True,active_icon="icon:folder",active_color="#20855d")
                saved=req("/api/config",saved)
                self.assertEqual(saved["dashboard"]["tiles"][-1],"settings")
                self.assertEqual(saved["dashboard"]["extra_pages"],[])
                saved["dashboard"]["tiles"][-1]="empty"
                saved["dashboard"]["extra_pages"]=[["settings","clock","empty","empty","empty","empty"]]
                saved=req("/api/config",saved)
                self.assertEqual(saved["dashboard"]["tiles"][-1],"empty")
                self.assertEqual(saved["dashboard"]["extra_pages"][0][0],"settings")
                # Reject malformed or oversized pages without overwriting the saved layout.
                for invalid_pages in [[["empty"]], [["empty"]*6]*8, [["empty"]*5+["bogus"]]]:
                    invalid=json.loads(json.dumps(saved));invalid["dashboard"]["extra_pages"]=invalid_pages
                    denied(400,lambda:req("/api/config",invalid))
                self.assertEqual(req("/api/config")["dashboard"],saved["dashboard"])
                self.assertEqual(saved["pages"][0]["profile_app"],"notepad")
                self.assertEqual(saved["pages"][0]["buttons"][5]["icon"],"icon:music")
                self.assertEqual(saved["pages"][0]["buttons"][5]["text_size"],24)
                self.assertTrue(saved["pages"][0]["buttons"][7]["active_when_running"])
                for i,bad in [(5,"up:../../cmd"),(6,"cmd.exe")]:
                    invalid=json.loads(json.dumps(saved));invalid["pages"][0]["buttons"][i]["target"]=bad
                    denied(400,lambda:req("/api/config",invalid))
                pc["advanced"]={"version":"0.11.5","foreground":"notepad","running":["notepad","unapproved"],"app_audio":{"spotify":{"muted":False,"volume":51},"invalid/path":{"muted":False,"volume":100}},"power":True}
                req("/api/pc",pc,headers)
                self.assertEqual(req("/api/status")["advanced"]["running"],["notepad"])
                self.assertEqual(req("/api/status")["advanced"]["app_audio"],{"spotify":{"muted":False,"volume":51}})
                tap(5,"app-audio");tap(6,"power-unconfirmed")
                self.assertEqual(req("/api/pc",pc,headers)["actions"],[{"kind":"app_audio","target":"mute:spotify","label":""}])
                (directory/"deck-actions"/"confirmed.json").write_text(json.dumps({"page":0,"button":6,"revision":saved["revision"],"at":time.time(),"confirmed":True}))
                self.assertEqual(req("/api/pc",pc,headers)["actions"],[{"kind":"power","target":"shutdown","label":"","confirmed":True}])
                pc.pop("advanced");tap(5,"legacy-app-audio");tap(6,"legacy-power")
                self.assertEqual(req("/api/pc",pc,headers)["actions"],[])
                req("/api/pair",{});denied(403,lambda:req("/api/pc",{},headers))
                self.assertFalse(req("/api/status")["audio_supported"])
                self.assertEqual(req("/api/status")["audio"],{})
            finally:
                child.terminate();child.wait(timeout=5)
if __name__=="__main__":unittest.main()

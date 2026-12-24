/* Exercise editor rendering and event handlers in a minimal DOM test harness.
 * This is not a real browser or Windows execution test. */
"use strict";
const vm=require("node:vm"),fs=require("node:fs"),assert=require("node:assert/strict"),path=require("node:path");
const elements={},handlers={};
function element(){
 return {innerHTML:"",textContent:"",value:"",disabled:false,hidden:false,style:{},dataset:{},
  classList:{add(){},remove(){},toggle(){},contains(){return false;}},
  addEventListener(type,fn){this[type]=fn;},querySelector(){return null;},focus(){}};
}
const document={
 getElementById(id){return elements[id]??=element();},
 querySelectorAll(){return [];},
 addEventListener(type,fn){handlers[type]=fn;}
};
const ctx=vm.createContext({document,window:{addEventListener(){}},location:{origin:"http://thingy.local:8080",host:"thingy.local:8080",port:"8080"},
 ThingyInput:require("./editor/input-tools.js"),fetch:async()=>{throw Error("offline test");},console,Date,setInterval(){return 1;}});
vm.runInContext(fs.readFileSync(path.join(__dirname,"editor/editor.js"),"utf8"),ctx);
const run=code=>vm.runInContext(code,ctx);
run(`config={pages:[{name:"Main",buttons:Array.from({length:12},newButton)}]};
status={pc:true,picker_supported:true,macro_supported:true,apps:[{id:"notepad",name:"Notepad"},{id:"chrome",name:"Chrome"}]};
Object.assign(current(),{label:"Work",kind:"macro",show_label:false,steps:[
 {kind:"app",target:"notepad"},{kind:"delay",ms:500},{kind:"hotkey",target:"CTRL+C"}]});
renderDeck();`);
assert.match(elements.content.innerHTML,/Show title on tile/);
assert.match(elements.content.innerHTML,/Macro actions/);
assert.match(elements.content.innerHTML,/data-browse-step="0"/);
assert.match(elements.content.innerHTML,/data-record-step="2"/);
assert.match(elements.content.innerHTML,/Wait \(seconds\)/);
assert.match(elements.content.innerHTML,/value="0.5"/);
assert.doesNotMatch(elements["deck-grid"].innerHTML,/<span class="tile-label">Work<\/span>/);
run('current().show_label=true;deckGrid();');
assert.match(elements["deck-grid"].innerHTML,/<span class="tile-label">Work<\/span>/);
run('writeMacroField({target:{dataset:{step:"1",stepKey:"ms"},value:"1.2"}});');
assert.equal(run('current().steps[1].ms'),1200);
run('writeMacroField({target:{dataset:{step:"0",stepKey:"target"},value:"chrome"}});');
assert.equal(run('current().steps[0].target'),"chrome");
const recordButton=element(),hint=element(),input=element();
recordButton.closest=()=>({querySelector:sel=>sel===".record-hint"?hint:input});
ctx.recordButton=recordButton;
run('beginRecording(recordButton,2);');
handlers.keydown({key:"s",ctrlKey:true,shiftKey:true,preventDefault(){},stopImmediatePropagation(){}});
assert.equal(run('current().steps[2].target'),"CTRL+SHIFT+S");
assert.equal(input.value,"CTRL+SHIFT+S");
const fakeClick=async(dataset,id="")=>handlers.click({target:{closest:()=>({dataset,id})}});
(async()=>{
 await fakeClick({stepMove:"2",dir:"-1"});
 assert.equal(run('current().steps[1].kind'),"hotkey");
 await fakeClick({stepRemove:"2"});
 assert.equal(run('current().steps.length'),2);
 await fakeClick({},"add-macro-step");
 assert.equal(run('current().steps.length'),3);
 // File chooser result belongs to the original step even after navigation.
 run('picking={id:"test",obj:current().steps[2],deadline:Date.now()+1000};button=1;status.picker={id:"test",state:"selected",app_id:"notepad",name:"Notepad"};applyPickerStatus();');
 assert.equal(run('config.pages[0].buttons[0].steps[2].target'),"notepad");
 assert.equal(run('current().kind'),"none");
 // Steam selector, filtering, macro actions, and complete tile moves.
 run('status.steam_supported=true;status.steam_games=[{id:"440",name:"Team Fortress 2"},{id:"730",name:"Counter-Strike 2"}];button=1;Object.assign(current(),{kind:"steam",target:"440",label:"TF2",color:"#123456",icon:"0123456789abcdef01234567"});renderDeck();');
 assert.match(elements.content.innerHTML,/Launch Steam game/);
 assert.match(elements.content.innerHTML,/Search installed games/);
 assert.match(elements.content.innerHTML,/Team Fortress 2/);
 assert.match(elements.content.innerHTML,/Use Steam artwork/);
 assert.match(elements.content.innerHTML,/Reset color/);
 assert.match(elements["deck-grid"].innerHTML,/draggable="true"/);
 assert.equal(run('steamOptions({target:""},"fortress").length'),2);
 assert.equal(run('steamOptions({target:"440"},"counter").length'),3);
 await fakeClick({},"reset-color");
 assert.equal(run('current().color'),"#424242");
 assert.equal(run('current().icon'),"0123456789abcdef01234567");
 assert.equal(run('current().target'),"440");
 run('config.pages[0].buttons[0].steps.push({kind:"steam",target:"730"});button=0;renderDeck();');
 assert.match(elements.content.innerHTML,/data-steam-select="3"/);
 assert.match(elements.content.innerHTML,/Counter-Strike 2/);
 const source=run('config.pages[0].buttons[0]');
 const dest=run('config.pages[0].buttons[1]');
 // Actual delegated drag/drop handlers, not just the swap function.
 const tile=n=>({dataset:{button:String(n)},classList:{add(){},remove(){}}});
 handlers.dragstart({target:{closest:()=>tile(0)},dataTransfer:{setData(){}}});
 handlers.drop({target:{closest:()=>tile(1)},preventDefault(){}});
 assert.equal(run('config.pages[0].buttons[1]'),source);
 assert.equal(run('config.pages[0].buttons[0]'),dest);
 assert.equal(run('current().steps[3].target'),"730");
 assert.equal(run('button'),1);
 run('config.pages.push(newPage());');
 handlers.dragstart({target:{closest:()=>tile(1)},dataTransfer:{setData(){}}});
 handlers.drop({target:{closest:()=>({dataset:{page:"1"}})},preventDefault(){}});
 assert.equal(run('config.pages[1].buttons[0]'),source);
 assert.equal(run('config.pages[0].buttons[1].kind'),"none");
 assert.equal(run('page'),1);
 // Steam art arrives asynchronously; manual override and other tile data remain intact.
 ctx.fetch=async(path,opts)=>{assert.equal(path,"/api/steam-art");assert.equal(JSON.parse(opts.body).appid,"440");return {ok:true,json:async()=>({id:"abcdefabcdefabcdefabcdef"})};};
 run('page=0;button=0;current().icon="";current().steam_art="";');
 await run('applySteamArt(current())');
 assert.equal(run('current().icon'),"abcdefabcdefabcdefabcdef");
 assert.equal(run('current().steam_art'),"abcdefabcdefabcdefabcdef");
 // Deck shortcuts, icon sizing and mute appearance work without a PC connection.
 run('tab="deck";page=0;button=5;writeField({target:{dataset:{key:"kind"},value:"thingy_app"}});');
 assert.equal(run('current().target'),"spotify");
 assert.match(elements.content.innerHTML,/Open Thingy app/);
 assert.match(elements["deck-grid"].innerHTML,/Tile 6: Spotify/);
 run('writeField({target:{dataset:{key:"kind"},value:"audio"}});writeField({target:{dataset:{key:"target"},value:"mic_mute"}});');
 assert.match(elements.content.innerHTML,/Muted appearance/);
 run('Object.assign(current(),{icon:"aaaaaaaaaaaaaaaaaaaaaaaa",muted_icon:"bbbbbbbbbbbbbbbbbbbbbbbb",muted_color:"#ff0000"});writeField({target:{dataset:{key:"icon_size"},type:"range",value:"55"}});');
 assert.match(elements["deck-grid"].innerHTML,/--icon-size:55%/);
 assert.equal(elements["icon-size-value"].textContent,"55%");
 run('status.pc=true;status.audio_supported=true;status.audio={microphone:{muted:true,volume:62}};deckGrid();');
 assert.match(elements["deck-grid"].innerHTML,/bbbbbbbbbbbbbbbbbbbbbbbb-icon.png/);
 assert.match(elements["deck-grid"].innerHTML,/class="tile-state muted">MUTED/);
 assert.match(elements["deck-grid"].innerHTML,/background:#ff0000;--icon-size:55%/);
 run('status.audio.microphone.muted=false;deckGrid();');
 assert.doesNotMatch(elements["deck-grid"].innerHTML,/tile-state muted/);
 assert.match(elements["deck-grid"].innerHTML,/aaaaaaaaaaaaaaaaaaaaaaaa-icon.png/);
 run('status.pc=false;previewMute="muted";deckGrid();');
 assert.match(elements["deck-grid"].innerHTML,/tile-state muted/);
 run('previewMute="live";deckGrid();');
 assert.doesNotMatch(elements["deck-grid"].innerHTML,/tile-state muted/);
 assert.match(elements["deck-grid"].innerHTML,/Audio status unavailable/);
 // Dashboard drag-and-drop, single selected-app dropdown, and cross-page swap.
 ctx.confirm=()=>true;
 run('config.dashboard={enabled:true,color:"#202125",photo:"",tiles:["deck","spotify","weather","clock","picture","settings"]};config.weather={place:"Prague"};tab="dashboard";renderDashboard();');
 assert.match(elements.content.innerHTML,/id="dashboard-app"/);
 assert.doesNotMatch(elements.content.innerHTML,/data-dash-slot/);
 assert.equal(run('dashboardPages().length'),1); // legacy first page migration
 await fakeClick({dashTile:"0"});
 elements.content.change({target:{dataset:{dashApp:""},value:"clock_widget"}});
 assert.equal(run('config.dashboard.tiles[0]'),"clock_widget");
 const dash=n=>({dataset:{dashTile:String(n)},classList:{add(){},remove(){}}});
 handlers.dragstart({target:{closest:()=>dash(0)},dataTransfer:{setData(){}}});
 handlers.drop({target:{closest:()=>dash(1)},preventDefault(){}});
 assert.equal(run('config.dashboard.tiles[0]'),"spotify");
 assert.equal(run('config.dashboard.tiles[1]'),"clock_widget");
 await fakeClick({},"add-dashboard-page");
 assert.equal(run('dashboardPages().length'),2);
 assert.equal(run('dashPage'),1);
 elements.content.change({target:{dataset:{dashApp:""},value:"weather_widget"}});
 await fakeClick({dashPage:"0"});
 handlers.dragstart({target:{closest:()=>dash(1)},dataTransfer:{setData(){}}});
 handlers.drop({target:{closest:()=>({dataset:{dashPage:"1"}})},preventDefault(){}});
 assert.equal(run('config.dashboard.extra_pages[0][1]'),"clock_widget");
 assert.equal(run('config.dashboard.tiles[1]'),"empty");
 await fakeClick({dashTile:"0"});await fakeClick({},"dashboard-swap");await fakeClick({dashPage:"0"});await fakeClick({dashTile:"0"});
 assert.equal(run('config.dashboard.tiles[0]'),"weather_widget");
 assert.equal(run('config.dashboard.extra_pages[0][0]'),"spotify");
 await fakeClick({dashTile:"5"});
 const change={dataset:{dashApp:""},value:"empty"};elements.content.change({target:change});
 assert.equal(change.value,"settings");
 await fakeClick({},"delete-dashboard-page");
 assert.equal(run('dashboardPages().length'),2); // cannot delete the only Settings tile
 await fakeClick({dashPage:"1"});await fakeClick({},"delete-dashboard-page");
 assert.equal(run('dashboardPages().length'),1);
 assert.equal(run('config.dashboard.tiles[5]'),"settings");
 console.log("Macro, Steam, tile editing, app shortcuts, audio and multipage dashboard passed.");
})().catch(err=>{console.error(err);process.exitCode=1;});

// Browser-only UI rendering: no real Spotify login or Windows actions.
run(`spotify={loaded:true,linked:false,client_id:""};spotifyDraft="a".repeat(32);spotifyUrl="";renderSpotify();`);
assert.match(elements.content.innerHTML,/Prepare Spotify sign-in/);
assert.match(elements.content.innerHTML,/127\.0\.0\.1:8765\/callback/);
run(`spotifyUrl="https://accounts.spotify.com/authorize?state=fixture";renderSpotify();`);
assert.match(elements.content.innerHTML,/Finish connection/);
assert.match(elements.content.innerHTML,/Open Spotify sign-in/);
run(`spotify={loaded:true,linked:true,client_id:"a".repeat(32)};spotifyConnecting=false;spotifyUrl="";renderSpotify();`);
assert.match(elements.content.innerHTML,/Test connection/);
assert.match(elements.content.innerHTML,/Disconnect/);
run(`token="x".repeat(43);renderPC();`);
assert.match(elements.content.innerHTML,/THINGY-PAIR-V1/);
assert.match(elements.content.innerHTML,/Copy setup code/);
assert.equal(run("pairingCode()"),"THINGY-PAIR-V1\nhttp://thingy.local:8080\n"+"x".repeat(43));
console.log("Spotify and Windows setup rendering checks passed.");

"use strict";
const $=id=>document.getElementById(id);
const esc=v=>String(v??"").replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const safeColor=(c,d="#424242")=>/^#[0-9a-f]{6}$/i.test(c||"")?c:d;
const pic=(id,variant="screen")=>/^icon:[a-z-]+$/.test(id||"")?"/icons/"+id.slice(5)+".png":id==="figma"?"/figma-"+variant+".png":/^[a-f0-9]{24}$/.test(id||"")?"/media/"+id+"-"+variant+".png":"";
let config=null,tab="deck",page=0,button=0,dirty=false,status={pc:false,apps:[],steam_games:[]},saveBusy=false,statusTimer=null,token="",recording=null,picking=null,uploadBusy=false,dragged=null;
let previewMute="live",pasteKey="",libraryKey="";
let dashPage=0,dashTile=0,dashSwap=null;
const libraryIcons=["music","mic","speaker","volume-up","volume-down","mute","play","pause","clock","weather","picture","deck","settings","pc","lock","power","sleep","browser","folder","terminal"];
const powerActions=[["lock","Lock PC"],["sleep","Sleep PC"],["shutdown","Shut down PC"],["restart","Restart PC"]];
const dashOptions=[["deck","Console Deck"],["spotify","Spotify"],["weather","Weather"],["clock","Clock"],["picture","Picture Frame"],["settings","Settings"],["clock_widget","Clock widget"],["weather_widget","Weather widget"],["pc_widget","PC status widget"],["empty","Empty"]];
const dashIcons={deck:"deck",spotify:"music",weather:"weather",clock:"clock",picture:"picture",settings:"settings",clock_widget:"clock",weather_widget:"weather",pc_widget:"pc"};
function newDashboard(){return{enabled:false,color:"#202125",photo:"",tiles:dashOptions.slice(0,6).map(x=>x[0]),extra_pages:[]};}
function advanced(){return status.pc?(status.advanced||{}):{};}
function isAudio(b){return b.kind==="audio"||b.kind==="app_audio";}
function appAudioOptions(b){const list=Object.keys(advanced().app_audio||{}).sort().flatMap(name=>[["mute:"+name,name+" · Toggle mute"],["up:"+name,name+" · Volume +5%"],["down:"+name,name+" · Volume -5%"]]);return [["","Choose an active audio session"],...list,...(b.target&&!list.some(x=>x[0]===b.target)?[[b.target,b.target+" (unavailable)"]]:[])];}
function companionOutdated(){if(!status.pc||!status.companion_version)return false;const v=x=>(x||"").split(".").reduce((n,x)=>n*1000+(Number(x)||0),0);return v(advanced().version)<v(status.companion_version);}
function profileOptions(p){return [["","Manual page"],...status.apps.map(a=>[a.id,a.name||a.id]),...(p.profile_app&&!status.apps.some(a=>a.id===p.profile_app)?[[p.profile_app,p.profile_app+" (offline)"]]:[])];}
function activeApp(b){return b.kind==="app"&&b.active_when_running===true&&(advanced().running||[]).includes(b.target);}

const thingyApps=[["spotify","Spotify"],["clock","Clock"],["weather","Weather"],["picture","Picture Frame"]];
const audioActions=[["speaker_mute","Toggle speaker mute"],["volume_up","Volume up (+5%)"],["volume_down","Volume down (-5%)"],["mic_mute","Toggle microphone mute"],["mic_up","Microphone level up (+5%)"],["mic_down","Microphone level down (-5%)"]];
const audioTitles={speaker_mute:"Mute PC",volume_up:"Volume +",volume_down:"Volume -",mic_mute:"Mute mic",mic_up:"Mic +",mic_down:"Mic -"};
const muteToggle=b=>(b.kind==="audio"&&["speaker_mute","mic_mute"].includes(b.target))||(b.kind==="app_audio"&&b.target.startsWith("mute:"));
const iconSize=b=>Math.max(25,Math.min(100,Number(b.icon_size??100)||100));
const deckTitle=b=>b.label||(b.kind==="thingy_app"?thingyApps.find(x=>x[0]===b.target)?.[1]:b.kind==="audio"?audioTitles[b.target]:b.kind==="app_audio"?b.target.split(":")[1]:b.kind==="power"?powerActions.find(x=>x[0]===b.target)?.[1]:"")||"";
function audioEndpoint(b){if(b.kind==="app_audio")return advanced().app_audio?.[b.target.split(":")[1]];return status.pc&&status.audio_supported&&b.kind==="audio"?status.audio?.[b.target.startsWith("mic_")?"microphone":"speaker"]:null;}
function audioHint(b){if(b.kind==="app_audio"&&!b.target)return "Play audio on Windows, then choose a detected application.";if(!status.pc)return "Connect the Windows companion for PC audio controls.";if(b.kind==="app_audio"&&!advanced().version)return "Update the Windows companion to enable per-app audio.";if(!status.audio_supported)return "Update the Windows companion to enable audio control.";
 const e=audioEndpoint(b);if(!e)return "The selected Windows audio endpoint is unavailable.";return (b.kind==="app_audio"?b.target.split(":")[1]:b.target.startsWith("mic_")?"Microphone":"Speakers")+": "+(e.muted?"muted":"unmuted")+" · "+e.volume+"%";}
let spotify={linked:false,client_id:"",loaded:false},spotifyDraft="",spotifyUrl="",spotifyBusy=false,spotifyConnecting=false;
const titles={dashboard:["Dashboard","Arrange apps and widgets on Thingy."],spotify:["Spotify","Connect your Spotify account to Thingy."],deck:["Console Deck","Customize your twelve-button control surface."],clock:["Clock","Choose a layout, photograph and clock appearance."],picture:["Picture Frame","Create a full-screen photo slideshow."],weather:["Weather","Configure the location, units and background."],pc:["Windows companion","Connect your PC and choose which apps Thingy may open."]};
async function api(path,body){
 const opts=body===undefined?{}:{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(body)};
 const r=await fetch(path,{...opts,cache:"no-store"});
 let d=await r.json();if(!r.ok)throw Error(d.error||"Request failed");return d;
}
function notice(msg,error=false){$("message").textContent=msg;$("message").className="notice"+(error?" error":"");if(!msg)$("message").classList.add("hidden");}
function mark(){dirty=true;$("save").disabled=saveBusy||uploadBusy||!!picking;$("save-status").textContent="Unsaved changes";}
function clean(){dirty=false;$("save").disabled=true;$("save-status").textContent="Saved on Thingy";}
function newButton(){return{label:"",show_label:true,kind:"none",target:"",color:"#424242",icon:"",icon_size:100,muted_icon:"",muted_color:"#b4232f",active_when_running:false,active_icon:"",active_color:"#20855d",shape:"rounded",text_size:17,text_position:"auto",icon_x:50,icon_y:50,steam_art:"",steps:[]}}
function newPage(){return{name:"Page "+(config.pages.length+1),profile_app:"",buttons:Array.from({length:12},newButton)}}
function opt(value,label,current){return '<option value="'+esc(value)+'" '+(value===current?'selected':'')+'>'+esc(label)+'</option>'}
function field(name,value,attrs=""){return '<label class="field"><span>'+esc(name)+'</span>'+value+'</label>'}
function input(key,value,extra=""){return '<input data-key="'+key+'" value="'+esc(value)+'" '+extra+'>'}
function select(key,options,current){return '<select data-key="'+key+'">'+options.map(o=>opt(o[0],o[1],current)).join("")+'</select>'}
function img(id,variant="screen"){const url=pic(id,variant);return url?'<img src="'+esc(url)+'" alt="">':"";}
function current(){return config.pages[page].buttons[button]}
function mediaControl(key,id,kind="photo"){
 const library=kind==="icon"&&libraryKey===key?'<div class="icon-library">'+libraryIcons.map(name=>'<button type="button" class="icon-choice" data-library-icon="'+name+'" data-library-key="'+key+'" title="'+esc(name)+'" aria-label="'+esc(name)+'">'+img("icon:"+name,"icon")+'</button>').join("")+'</div>':"";
 return '<div class="photo-thumb">'+(id?img(id,kind==="icon"?"icon":"screen"):'No image selected')+'</div><div class="row" style="margin-top:10px"><button class="secondary" data-upload="'+key+'" data-kind="'+kind+'">Upload image</button><button class="secondary" data-paste="'+key+'">Paste image</button>'+(kind==="photo"?'<button class="secondary" data-figma="'+key+'">Figma photo</button>':'<button class="secondary" data-library="'+key+'">Icon library</button>')+(id?'<button class="secondary danger" data-clear="'+key+'">Remove</button>':'')+'</div>'+library;
}

function preview(){
 const box=$("preview");if(!box)return;
 if(tab==="clock"){
  const c=config.clock;const id=c.photo;const photo=pic(id,c.layout==="split"?"split":"full");
  box.className="display "+c.layout;box.style.color=safeColor(c.color,"#ffffff");let rect=c.layout==="split"?"left:2.5%;top:5.6%;width:45.6%;height:88.8%;":"left:2.5%;top:2.1%;width:95%;height:95.8%;";
  box.innerHTML=(photo?'<img class="photo" src="'+esc(photo)+'" style="'+rect+'filter:brightness('+(100-c.dim)+'%)" alt="">':'')+'<span class="mock-back">↩</span><div class="clock-time">'+(c.hour==="12"?"01:33":"13:33")+'</div>'+(c.date?'<div class="clock-date">13th Oct</div>':'')+(c.weather?'<div class="clock-weather">Partly cloudy · 18 °C</div>':'');
 }else if(tab==="picture"){const p=config.picture;box.className="display";box.innerHTML=p.photos.length?'<img src="'+esc(pic(p.photos[0],p.fit==="contain"?"contain":"screen"))+'" style="width:100%;height:100%;object-fit:'+p.fit+'" alt="">':'<div style="position:absolute;inset:0;display:grid;place-items:center;color:#999">Add photos</div>';}
 else if(tab==="weather"){const w=config.weather;box.className="display";box.style.color=safeColor(w.color,"#ffffff");box.innerHTML=(w.photo?'<img class="photo" src="'+esc(pic(w.photo,"full"))+'" style="left:2.5%;top:2.1%;width:95%;height:95.8%;filter:brightness('+(100-w.dim)+'%)" alt="">':'')+'<span class="mock-back">↩</span><div class="weather-place">'+esc(w.place||"Weather")+'</div><div class="weather-temp">'+(w.unit==="F"?"64 °F":"18 °C")+'</div><div class="weather-condition">Partly cloudy</div><div class="weather-condition" style="top:72%;font-size:12px">Preview conditions</div>';}
}
function appOptions(b){return [["","Choose an app"],...status.apps.map(a=>[a.id,a.name||a.id]),...(!status.apps.some(a=>a.id===b.target)&&b.target?[[b.target,b.target]]:[])];}
function games(){return status.steam_games||[];}
function steamOptions(b,query=""){
 const q=query.trim().toLowerCase(),list=games().filter(g=>!q||g.name.toLowerCase().includes(q)||g.id.includes(q));
 const result=[["","Choose a Steam game"],...list.map(g=>[g.id,g.name])];
 if(b.target&&!list.some(g=>g.id===b.target)){
  const known=games().find(g=>g.id===b.target);
  result.push([b.target,known?known.name:"Steam game "+b.target+" (unavailable)"]);
 }
 return result;
}
function steamHint(){
 return !status.pc?"Connect the Windows companion to load installed games.":!status.steam_supported?"Update the Windows companion to v0.11.0.":!games().length?"No installed Steam games detected. The list refreshes automatically.":games().length+" installed Steam titles";
}
function steamControl(b,step=null){
 const key=step===null?"tile":String(step);
 const attrs=step===null?'data-key="target"':'data-step="'+step+'" data-step-key="target"';
 return field("Search installed games",'<input type="search" data-steam-search="'+key+'" placeholder="Search by game name or ID">')
 +field("Steam game",'<select data-steam-select="'+key+'" '+attrs+'>'+steamOptions(b).map(([v,n])=>opt(v,n,b.target)).join("")+'</select>')
 +'<p class="help steam-hint">'+esc(steamHint())+'</p>'
 +(step===null?'<button class="secondary" id="steam-art" '+(!b.target||uploadBusy?"disabled":"")+'>Use Steam artwork</button>':'');
}
function updateSteamControls(updateGames=false){
 document.querySelectorAll(".steam-hint").forEach(el=>el.textContent=steamHint());
 if(tab!=="deck"||!updateGames)return;
 document.querySelectorAll("[data-steam-select]").forEach(el=>{
  const key=el.dataset.steamSelect,b=key==="tile"?current():current().steps?.[Number(key)];
  if(b?.kind!=="steam")return;
  const search=document.querySelector('[data-steam-search="'+key+'"]');
  el.innerHTML=steamOptions(b,search?.value||"").map(([v,n])=>opt(v,n,b.target)).join("");
 });
}
async function applySteamArt(b,force=false){
 if(!b.target||b.kind!=="steam"||!config.pages.some(p=>p.buttons.includes(b)))return;
 if(uploadBusy||saveBusy){notice("Wait for the current upload or save, then use Steam artwork.");return;}
 if(!force&&b.icon&&b.icon!==b.steam_art)return;
 const appid=b.target,oldIcon=b.icon;
 uploadBusy=true;updatePickerControls();notice("Loading Steam artwork…");
 try{
  const {id}=await api("/api/steam-art",{appid});
  // A slow artwork response must never replace a different game or tile.
  if(!config.pages.some(p=>p.buttons.includes(b))||b.kind!=="steam"||b.target!==appid||b.icon!==oldIcon)return;
  b.icon=id;b.steam_art=id;mark();render();notice("Steam artwork ready. Save changes to update Thingy.");
 }catch(e){notice(e.message||"Steam artwork unavailable. You can upload an image.",true);}
 finally{uploadBusy=false;updatePickerControls();const el=$("steam-art");if(el&&tab==="deck"&&current().kind==="steam")el.disabled=!current().target;}
}
function selectSteamGame(b,value){
 const previous=games().find(g=>g.id===b.target),selected=games().find(g=>g.id===value);
 if(b.target===value)return;
 const autoIcon=!!b.steam_art&&b.icon===b.steam_art;
 if(autoIcon){b.icon="";b.steam_art="";}
 b.target=value;
 if(selected&&(!b.label||(previous&&b.label===previous.name.slice(0,28))))b.label=selected.name.slice(0,28);
 mark();render();if(value&&(!b.icon||autoIcon))applySteamArt(b);
}
function canPick(){return status.pc&&status.picker_supported&&!status.macro_busy&&!picking&&!saveBusy;}
function pickerHint(){return !status.pc?"Connect the Windows companion first.":!status.picker_supported?"Update the Windows companion to use Browse PC.":status.macro_busy?"Wait for the macro to finish.":picking?"Choose an executable in the Windows dialog.":"Only the app you select is approved.";}
function pickerControl(step=null){return '<button class="secondary browse-pc" '+(step===null?'id="browse-pc"':'data-browse-step="'+step+'"')+' '+(canPick()?"":"disabled")+'>Browse PC…</button><p class="help picker-hint">'+esc(pickerHint())+'</p>';}
function updatePickerControls(updateApps=false){
 $("save").disabled=!dirty||saveBusy||uploadBusy||!!picking;
 document.querySelectorAll(".browse-pc").forEach(el=>el.disabled=!canPick());
 document.querySelectorAll(".picker-hint").forEach(el=>el.textContent=pickerHint());
 const help=$("macro-support-hint");
 if(help){help.textContent=status.pc&&!status.macro_supported?"Update the Windows companion to run macros.":status.macro_busy?"A macro is running on the PC.":"";help.hidden=!help.textContent;}
 if(!updateApps||tab!=="deck")return;
 const b=current();
 if(b.kind==="app"){
  const sel=$("content").querySelector('[data-key="target"]');
  if(sel&&sel.tagName==="SELECT")sel.innerHTML=appOptions(b).map(([v,n])=>opt(v,n,b.target)).join("");
 }
 if(b.kind==="macro")document.querySelectorAll('select[data-step-key="target"]').forEach(el=>{
  const step=b.steps[Number(el.dataset.step)];
  if(step?.kind==="app")el.innerHTML=appOptions(step).map(([v,n])=>opt(v,n,step.target)).join("");
 });
}
const stepKinds=[["app","Open Windows app"],["steam","Launch Steam game"],["url","Open website"],["hotkey","Keyboard shortcut"],["delay","Wait"]];
function newStep(){return {kind:"app",target:"",ms:500};}
function macroStepSelect(i,key,options,value){return '<select data-step="'+i+'" data-step-key="'+key+'">'+options.map(([v,n])=>opt(v,n,value)).join("")+'</select>';}
function macroStepInput(i,key,value,extra=""){return '<input data-step="'+i+'" data-step-key="'+key+'" value="'+esc(value)+'" '+extra+'>';}
function renderMacro(b){
 const steps=b.steps||[];
 const cards=steps.map((step,i)=>{
  let details="";
  if(step.kind==="app")details=field("Allowed app",macroStepSelect(i,"target",appOptions(step),step.target))+pickerControl(i);
  if(step.kind==="steam")details=steamControl(step,i);
  if(step.kind==="url")details=field("Website URL",macroStepInput(i,"target",step.target,'type="url" placeholder="https://example.com"'));
  if(step.kind==="hotkey")details=field("Shortcut",macroStepInput(i,"target",step.target,'placeholder="CTRL+SHIFT+S"'))+'<button class="secondary record-shortcut" data-record-step="'+i+'">Record shortcut</button><p class="help record-hint" aria-live="polite">Click Record, then press the shortcut.</p>';
  if(step.kind==="delay")details=field("Wait (seconds)",macroStepInput(i,"ms",(step.ms||500)/1000,'type="number" min="0.1" max="10" step="0.1"'));
  return '<div class="macro-step"><div class="row spread macro-step-head"><strong>Action '+(i+1)+'</strong><div class="row"><button class="icon-button" data-step-move="'+i+'" data-dir="-1" '+(i===0?"disabled":"")+' aria-label="Move action up">↑</button><button class="icon-button" data-step-move="'+i+'" data-dir="1" '+(i===steps.length-1?"disabled":"")+' aria-label="Move action down">↓</button><button class="icon-button danger" data-step-remove="'+i+'" aria-label="Remove action">×</button></div></div>'+field("Action type",macroStepSelect(i,"kind",stepKinds,step.kind))+details+'</div>';
 }).join("");
 return '<div class="macro-editor"><div class="row spread"><h3>Macro actions</h3><span class="help">'+steps.length+'/12</span></div><p class="help">Runs in order, from top to bottom. Add a wait if an app needs time to open before a shortcut.</p><p class="help" id="macro-support-hint" hidden></p>'+cards+'<button class="secondary" id="add-macro-step" '+(steps.length>=12?"disabled":"")+' style="width:100%">+ Add action</button></div>';
}
function renderDeck(){
 const b=current(),p=config.pages[page];
 const types=[["none","Unassigned"],["url","Open website"],["app","Open Windows app"],["thingy_app","Open Thingy app"],["audio","PC audio control"],["app_audio","Application volume"],["power","PC power control"],["steam","Launch Steam game"],["hotkey","Keyboard shortcut"],["macro","Macro (multiple actions)"],["page","Go to deck page"]];
 let target="";
 if(b.kind==="url")target=field("Website URL",input("target",b.target,'type="url" placeholder="https://example.com"'));
 else if(b.kind==="hotkey")target=field("Shortcut",input("target",b.target,'placeholder="CTRL+SHIFT+S"'))+'<button class="secondary" id="record-shortcut">Record shortcut</button><p class="help" id="record-hint" aria-live="polite">Click Record, then press the shortcut.</p>';
 else if(b.kind==="app")target=field("Allowed app",select("target",appOptions(b),b.target))+pickerControl();
 else if(b.kind==="thingy_app")target=field("Thingy app",select("target",thingyApps,b.target))+'<p class="help">Back returns to this deck page.</p>';
 else if(b.kind==="audio")target=field("Audio action",select("target",audioActions,b.target))+'<p class="help" id="audio-hint">'+esc(audioHint(b))+'</p>';
 else if(b.kind==="app_audio")target=field("Application and action",select("target",appAudioOptions(b),b.target))+'<p class="help" id="audio-hint">'+esc(audioHint(b)||"Play audio on the PC to detect applications.")+'</p>';
 else if(b.kind==="power")target=field("Power action",select("target",powerActions,b.target))+'<p class="help">Thingy asks for confirmation before sending this action to Windows.</p>';
 else if(b.kind==="steam")target=steamControl(b);
 else if(b.kind==="macro")target=renderMacro(b);
 else if(b.kind==="page")target=field("Destination page",select("target",config.pages.map((p,i)=>[String(i),p.name]),b.target));
 const muteStyle=muteToggle(b)?'<div class="mute-style"><div class="row spread"><h3>Muted appearance</h3></div><p class="help">Uses the actual Windows mute state. No second image required.</p>'+field("Muted background",input("muted_color",safeColor(b.muted_color,"#b4232f"),'type="color"'))+'<label>Muted image (optional)</label>'+mediaControl("muted_icon",b.muted_icon,"icon")+'<label class="field"><span>Preview selected tile</span><select id="mute-preview">'+[["live","Live PC state"],["normal","Unmuted"],["muted","Muted"]].map(x=>opt(x[0],x[1],previewMute)).join("")+'</select></label></div>':"";
 const activeStyle=b.kind==="app"?'<label class="check"><input type="checkbox" data-key="active_when_running" '+(b.active_when_running?"checked":"")+'> Change appearance while running</label>'+(b.active_when_running?'<div class="mute-style">'+field("Running background",input("active_color",safeColor(b.active_color,"#20855d"),'type="color"'))+'<label>Running image (optional)</label>'+mediaControl("active_icon",b.active_icon,"icon")+'<label class="field"><span>Preview selected tile</span><select id="mute-preview">'+[["live","Live PC state"],["normal","Not running"],["muted","Running"]].map(x=>opt(x[0],x[1],previewMute)).join("")+'</select></label></div>':""):"";
 const appearance=field("Tile shape",select("shape",[["rounded","Rounded"],["square","Square"],["circle","Circle"]],b.shape||"rounded"))+field("Title size",select("text_size",[["15","Small"],["17","Normal"],["20","Large"],["24","Extra large"]],String(b.text_size||17)))+field("Title position",select("text_position",[["auto","Automatic"],["top","Top"],["center","Center"],["bottom","Bottom"]],b.text_position||"auto"))+field("Horizontal icon position",input("icon_x",b.icon_x??50,'type="range" min="0" max="100"'))+field("Vertical icon position",input("icon_y",b.icon_y??50,'type="range" min="0" max="100"'));
 $("content").innerHTML='<div class="layout deck-layout"><section class="panel"><div class="preview-head"><h2 style="margin:0">Deck pages</h2><span>'+config.pages.length+'/8 pages</span></div><div class="page-tabs">'+config.pages.map((p,i)=>'<button data-page="'+i+'" class="'+(i===page?'active':'')+'">'+esc(p.name)+'</button>').join("")+'<button id="add-page" '+(config.pages.length>=8?'disabled':'')+'>+ Page</button></div><div class="row spread">'+field("Page name",input("page-name",p.name,'maxlength="22"'))+'<button class="secondary danger" id="delete-page" '+(config.pages.length===1?'disabled':'')+'>Delete page</button></div>'+field("Automatically open this page when",select("profile_app",profileOptions(p),p.profile_app||""))+'<div class="preview-wrap"><div class="deck-grid" id="deck-grid"></div></div><p class="help">Choose a button to edit. Drag a tile onto another to swap positions, or onto a page tab to move it to the first free slot.</p></section><section class="panel"><h2>Button '+(button+1)+'</h2>'+field("Title (optional)",input("label",b.label,'maxlength="28" placeholder="e.g. Browser"'))+'<label class="check"><input type="checkbox" data-key="show_label" '+(b.show_label!==false?"checked":"")+'> Show title on tile</label>'+field("Action",select("kind",types,b.kind))+target+'<div class="row color-row">'+field("Button color",input("color",safeColor(b.color),'type="color"'))+'<button class="secondary" id="reset-color">Reset color</button></div>'+'<label>Button image</label>'+mediaControl("icon",b.icon,"icon")+'<label class="field"><span class="row spread">Icon size <strong id="icon-size-value">'+iconSize(b)+'%</strong></span>'+input("icon_size",iconSize(b),'type="range" min="25" max="100" step="1"')+'</label>'+appearance+muteStyle+activeStyle+'<div class="row" style="margin-top:20px"><button class="secondary danger" id="clear-button">Clear button</button></div></section></div>';
 deckGrid();updatePickerControls();
}
function deckGrid(){
 const el=$("deck-grid");if(!el)return;
 el.innerHTML=config.pages[page].buttons.map((b,i)=>{
  const endpoint=audioEndpoint(b),forced=i===button&&muteToggle(b)&&previewMute!=="live";
  const muted=muteToggle(b)&&(forced?previewMute==="muted":endpoint?.muted===true);
  const running=b.kind==="app"&&b.active_when_running&&(i===button&&previewMute!=="live"?previewMute==="muted":activeApp(b));
  const known=forced||!!endpoint,icon=muted&&b.muted_icon?b.muted_icon:running&&b.active_icon?b.active_icon:b.icon;
  const title=b.show_label!==false&&deckTitle(b),color=muted?safeColor(b.muted_color,"#b4232f"):running?safeColor(b.active_color,"#20855d"):safeColor(b.color);
  const accessible=deckTitle(b)||({none:"Unassigned",url:"Website",app:"Windows app",steam:"Steam game",hotkey:"Shortcut",macro:"Macro",page:"Page link"}[b.kind]||"Tile");
  const indicator=muted?'<span class="tile-state muted">MUTED</span>':isAudio(b)&&!known?'<span class="tile-state" title="Audio status unavailable">?</span>':isAudio(b)&&!muteToggle(b)&&endpoint?'<span class="tile-state">'+endpoint.volume+'%</span>':running?'<span class="tile-state running">RUNNING</span>':"";
  const shape=["rounded","square","circle"].includes(b.shape)?b.shape:"rounded",pos=["auto","top","center","bottom"].includes(b.text_position)?b.text_position:"auto";
  const size=iconSize(b),area=shape==="circle"?70.4:100,renderSize=Math.min(size,area),left=(100-area)/2+(area-renderSize)*Math.max(0,Math.min(100,Number(b.icon_x??50)))/100,top=(100-area)/2+(area-renderSize)*Math.max(0,Math.min(100,Number(b.icon_y??50)))/100;
  const font=[15,17,20,24].includes(Number(b.text_size))?Number(b.text_size):17;
  return '<button class="deck-tile '+(icon?'has-art ':'')+'shape-'+shape+' title-'+pos+' '+(i===button?'active':'')+'" data-button="'+i+'" draggable="true" aria-label="Tile '+(i+1)+': '+esc(accessible)+(muted?", muted":"")+'" style="background:'+color+';--icon-size:'+size+'%;--render-size:'+renderSize+'%;--icon-left:'+left+'%;--icon-top:'+top+'%;--tile-font:'+font+'">'+(icon?img(icon,"icon"):'')+(title?'<span class="tile-label">'+esc(title)+'</span>':b.kind==="none"&&!icon?'<span class="plus">+</span>':'')+indicator+'</button>';
 }).join("");
}
function dashboardPages(){
 const d=config.dashboard||(config.dashboard=newDashboard());
 if(!Array.isArray(d.extra_pages))d.extra_pages=[];
 return [d.tiles,...d.extra_pages];
}
function setDashboardPages(pages){config.dashboard.tiles=pages[0];config.dashboard.extra_pages=pages.slice(1);}
function dashboardHasSettings(pages=dashboardPages()){return pages.some(p=>p.includes("settings"));}
function validDashSlot(pages,p,i){return Number.isInteger(p)&&Number.isInteger(i)&&i>=0&&i<6&&Array.isArray(pages[p])}
function swapDashboard(fromPage,fromSlot,toPage,toSlot){
 const pages=dashboardPages();
 if(saveBusy||!validDashSlot(pages,fromPage,fromSlot)||!validDashSlot(pages,toPage,toSlot)||(fromPage===toPage&&fromSlot===toSlot))return false;
 const a=pages[fromPage],b=pages[toPage];[a[fromSlot],b[toSlot]]=[b[toSlot],a[fromSlot]];
 dashPage=toPage;dashTile=toSlot;dashSwap=null;mark();render();return true;
}
function updateDashboardStatus(){
 document.querySelectorAll("[data-dashboard-pc-state]").forEach(el=>el.textContent=status.pc?"Connected":"Offline");
 document.querySelectorAll("[data-dashboard-pc-volume]").forEach(el=>el.textContent=status.audio?.speaker?status.audio.speaker.muted?"Muted":"Volume "+status.audio.speaker.volume+"%":"PC status");
}
function dashboardGrid(){
 const el=$("dashboard-grid");if(!el)return;const d=config.dashboard||newDashboard(),pages=dashboardPages();
 dashPage=Math.min(dashPage,pages.length-1);
 el.style.backgroundColor=safeColor(d.color,"#202125");
 el.style.backgroundImage=d.photo?'linear-gradient(#0003,#0003), url("'+pic(d.photo,"screen")+'")':"none";
 el.innerHTML=pages[dashPage].map((t,i)=>{
  const title=dashOptions.find(x=>x[0]===t)?.[1]||t;
  let content=t==="empty"?'<span class="dashboard-plus">+</span>':t==="clock_widget"?'<strong class="widget-value">13:33</strong><span>24 Dec</span>':t==="weather_widget"?'<strong class="widget-value">18 °C</strong><span>'+esc(config.weather.place||"Weather")+'</span>':t==="pc_widget"?img("icon:pc","icon")+'<span data-dashboard-pc-state></span><small data-dashboard-pc-volume></small>':img("icon:"+dashIcons[t],"icon")+'<span>'+esc(title)+'</span>';
  return '<button type="button" draggable="true" data-dash-tile="'+i+'" aria-label="Tile '+(i+1)+': '+esc(title)+'" aria-pressed="'+(i===dashTile)+'" class="dashboard-tile '+(t==="empty"?"empty ":"")+(i===dashTile?"active ":"")+(dashSwap?.page===dashPage&&dashSwap.slot===i?"swap-source":"")+'">'+content+'</button>';
 }).join("")+(pages.length>1?'<button class="dashboard-nav prev" data-dash-nav="-1" aria-label="Previous dashboard page">‹</button><button class="dashboard-nav next" data-dash-nav="1" aria-label="Next dashboard page">›</button><span class="dashboard-count">'+(dashPage+1)+'/'+pages.length+'</span>':"");
 updateDashboardStatus();
}
function renderDashboard(){
 if(!config.dashboard)config.dashboard=newDashboard();const d=config.dashboard,pages=dashboardPages();dashPage=Math.min(dashPage,pages.length-1);const t=pages[dashPage][dashTile];
 $("content").innerHTML='<div class="layout deck-layout"><section class="panel"><div class="preview-head"><h2>Dashboard pages</h2><span>'+pages.length+'/8 pages</span></div><div class="page-tabs">'+pages.map((p,i)=>'<button data-dash-page="'+i+'" class="'+(i===dashPage?"active":"")+'">Page '+(i+1)+'</button>').join("")+'<button id="add-dashboard-page" '+(pages.length>=8?"disabled":"")+'>+ Page</button></div><div class="preview-wrap"><div id="dashboard-grid" class="dashboard-grid"></div></div><div class="row spread dashboard-actions"><button class="secondary" id="dashboard-swap">'+(dashSwap?"Cancel swap":"Swap selected tile")+'</button><button class="secondary danger" id="delete-dashboard-page" '+(pages.length===1?"disabled":"")+'>Delete page</button></div><p class="help">'+(dashSwap?'Choose another tile to swap with Page '+(dashSwap.page+1)+', tile '+(dashSwap.slot+1)+'.':"Drag tiles to swap them, or drop onto a page tab to move into an empty slot. Click a tile to change its app.")+'</p><p class="help">'+(d.enabled?"Swipe or tap the arrows on Thingy to change pages. Changes apply after saving.":"Enable customization to use these pages on Thingy.")+'</p></section><section class="panel"><h2>Tile '+(dashTile+1)+'</h2>'+field("App or widget",'<select id="dashboard-app" data-dash-app>'+dashOptions.map(o=>opt(o[0],o[1],t)).join("")+'</select>')+'<hr class="dashboard-divider"><h2>Dashboard appearance</h2><label class="check"><input type="checkbox" data-key="enabled" '+(d.enabled?"checked":"")+'> Use custom dashboard</label>'+field("Background color",input("color",safeColor(d.color,"#202125"),'type="color"'))+'<label>Background photo</label>'+mediaControl("photo",d.photo)+'<p class="help">Appearance applies to all pages. Keep at least one Settings tile.</p><button class="secondary" id="reset-dashboard">Restore default</button></section></div>';
 dashboardGrid();
}
function renderClock(){
 const c=config.clock;
 $("content").innerHTML='<div class="layout"><section class="panel"><div class="preview-head"><h2 style="margin:0">Clock preview</h2><span>800 × 480</span></div><div class="preview-wrap"><div id="preview" class="display"></div></div><p class="help">Your selected time format and actual time are shown on Thingy.</p></section><section class="panel"><h2>Appearance</h2>'+field("Layout",select("layout",[["plain","Large clock"],["center","Large clock with photo"],["compact","Compact clock with photo"],["split","Split photo & clock"]],c.layout))+field("Time format",select("hour",[["device","Use device setting"],["24","24 hour"],["12","12 hour"]],c.hour))+'<label class="check"><input type="checkbox" data-key="date" '+(c.date?"checked":"")+'> Show date</label><label class="check"><input type="checkbox" data-key="weather" '+(c.weather?"checked":"")+'> Show current weather</label>'+field("Text color",input("color",safeColor(c.color,"#ffffff"),'type="color"'))+field("Photo dimming",input("dim",c.dim,'type="range" min="0" max="80"'))+'<label>Background photo</label>'+mediaControl("photo",c.photo)+'</section></div>';preview();
}
function renderPicture(){const p=config.picture;$("content").innerHTML='<div class="layout"><section class="panel"><div class="preview-head"><h2 style="margin:0">Picture preview</h2><span>800 × 480</span></div><div class="preview-wrap"><div id="preview" class="display"></div></div></section><section class="panel"><h2>Slideshow</h2>'+field("Image fit",select("fit",[["cover","Fill the display"],["contain","Show whole photo"]],p.fit))+field("Seconds per photo",input("seconds",p.seconds,'type="number" min="5" max="300"'))+'<div class="row spread"><h3 style="margin:0">Photos ('+p.photos.length+'/30)</h3><button class="secondary" data-upload="photos" data-kind="photo" '+(p.photos.length>=30?"disabled":"")+'>+ Add photos</button><button class="secondary" data-paste="photos" '+(p.photos.length>=30?"disabled":"")+'>Paste image</button></div><div class="photo-list">'+p.photos.map((id,i)=>'<div class="photo-item">'+img(id)+'<span class="label">Photo '+(i+1)+'</span><button class="icon-button" data-move="'+i+'" data-dir="-1" '+(i===0?"disabled":"")+' aria-label="Move up">↑</button><button class="icon-button" data-move="'+i+'" data-dir="1" '+(i===p.photos.length-1?"disabled":"")+' aria-label="Move down">↓</button><button class="icon-button danger" data-remove="'+i+'" aria-label="Remove photo">×</button></div>').join("")+'</div><button class="secondary" data-figma="photos" '+(p.photos.length>=30?"disabled":"")+'>Use Figma photo</button></section></div>';preview();}
function renderWeather(){const w=config.weather;$("content").innerHTML='<div class="layout"><section class="panel"><div class="preview-head"><h2 style="margin:0">Weather preview</h2><span>800 × 480</span></div><div class="preview-wrap"><div id="preview" class="display"></div></div><p class="help">Live weather comes from Open-Meteo. The preview uses example temperatures.</p></section><section class="panel"><h2>Location and appearance</h2><label>City or postal code</label><div class="row"><input id="city-search" placeholder="Prague" style="flex:1;min-width:120px;padding:10px;background:#12161d;color:white;border:1px solid #414a59;border-radius:8px"><button class="secondary" id="search-city">Search</button></div><div id="search-results" class="search-results"></div><p class="help" style="margin-top:12px">Selected: '+esc(w.place||"No location")+'</p>'+field("Temperature unit",select("unit",[["C","Celsius (°C)"],["F","Fahrenheit (°F)"]],w.unit))+field("Text color",input("color",safeColor(w.color,"#ffffff"),'type="color"'))+field("Photo dimming",input("dim",w.dim,'type="range" min="0" max="80"'))+'<label>Background photo</label>'+mediaControl("photo",w.photo)+'</section></div>';preview();}
function copyField(el){
 el.focus();el.select();el.setSelectionRange?.(0,el.value.length);
 // Local HTTP is not a secure context; the legacy user-initiated copy
 // fallback is needed on many browsers. If it fails, leave text selected.
 try{if(document.execCommand("copy"))return true;}catch(_){}
 return false;
}
function pairingCode(){return "THINGY-PAIR-V1\n"+location.origin+"\n"+token;}
function renderPC(){
 $("content").innerHTML='<div class="layout"><section class="panel"><div class="setup-heading"><h2>Connect Windows</h2><span class="connection-pill '+(status.pc?"connected":"")+'">'+(status.pc?(companionOutdated()?"Update available":"Connected"):"Not connected")+'</span></div><div class="setup-step"><span>1</span><div><h3>Install or open the companion</h3><p>Extract the download into a permanent folder. Double-click <strong>Thingy-Companion.exe</strong> or, if using a source-only package, <strong>Start-Thingy.cmd</strong>.</p><a class="primary link-button" href="/pc/Thingy-Windows-Companion.zip" download>Download for Windows</a>'+(companionOutdated()?'<p class="help">New companion available. Exit the old tray app before replacing it. Pairing is preserved.</p>':'')+'</div></div><div class="setup-step"><span>2</span><div><h3>Pair your PC</h3><p>Already connected? You can skip this step. Otherwise generate a setup code, then click <strong>Paste setup code</strong> in the Windows app.</p><button class="secondary" id="pair">'+(token?"Generate new code":"Generate setup code")+'</button>'+(token?'<label class="field"><span>Private setup code</span><textarea rows="3" class="token" readonly id="pair-code">'+esc(pairingCode())+'</textarea></label><button class="primary" id="copy-pair">Copy setup code</button><p class="help">For older companions, the second line is the address and the third is the token.</p>':'')+'</div></div><p class="help">Only use Thingy Studio on a trusted local network. Never expose the editor to the internet.</p></section><section class="panel"><h2>Approved applications</h2><div class="pc-status '+(status.pc?"online":"")+'"><i></i><span>'+(status.pc?"Windows PC connected":"Windows PC disconnected")+'</span></div><div id="apps-list">'+(status.apps.length?status.apps.map(a=>'<div class="app-list-item"><strong>'+esc(a.name)+'</strong></div>').join(""):(status.pc?'<p>No approved applications yet. Add them in the Windows companion.</p>':'<p>Connect the companion to load its approved apps.</p>'))+'</div><div style="margin-top:14px">'+pickerControl()+'</div></section></div>';
}
const redirectUri="http://127.0.0.1:8765/callback";
function renderSpotify(){
 const linked=spotify.linked, disabled=spotifyBusy||!spotify.loaded?"disabled":"";
 $("content").innerHTML='<div class="layout spotify-layout"><section class="panel"><div class="setup-heading"><h2>Spotify account</h2><span class="connection-pill '+(linked?"connected":"")+'">'+(!spotify.loaded?"Checking…":linked?"Linked":"Not linked")+'</span></div>'+
 (linked?'<p>Spotify credentials are saved on this Thingy. Open a track in Spotify on your phone or PC, then use Thingy to control playback.</p><div class="row"><button id="spotify-check" class="primary" '+disabled+'>Test connection</button><button id="spotify-reconnect" class="secondary" '+disabled+'>Reconnect</button><button id="spotify-disconnect" class="secondary danger" '+disabled+'>Disconnect</button></div>':'<p>Link Spotify to browse music and control playback on your active Spotify device.</p>')+
 ((!linked||spotifyConnecting)?'<div class="setup-step"><span>1</span><div><h3>Set up your Spotify developer app</h3><p>Open your <a href="https://developer.spotify.com/dashboard" target="_blank" rel="noopener noreferrer">Spotify developer dashboard</a>. Create or open your Web API app and add this exact redirect URI in its settings.</p><div class="row redirect-row"><input id="spotify-redirect" class="token" readonly value="'+redirectUri+'"><button id="copy-redirect" class="secondary">Copy</button></div><label class="field"><span>Client ID</span><input id="spotify-client" maxlength="32" autocomplete="off" spellcheck="false" '+disabled+' placeholder="Paste your Spotify Client ID" value="'+esc(spotifyDraft||spotify.client_id)+'"></label><p class="help">Only the Client ID is needed. Do not enter a client secret or a password.</p><button class="primary" id="spotify-start" '+disabled+'>'+(spotifyUrl?"Start again":"Prepare Spotify sign-in")+'</button></div></div>'+
 (spotifyUrl?'<div class="setup-step"><span>2</span><div><h3>Sign in on Spotify</h3><p>Open the authorization page in a new tab and approve access.</p><a class="primary link-button" href="'+esc(spotifyUrl)+'" target="_blank" rel="noopener noreferrer">Open Spotify sign-in</a></div></div><div class="setup-step"><span>3</span><div><h3>Finish linking</h3><p>After approving, your browser will open the localhost callback. If it says the page cannot be reached, that is expected. Copy the full address from its address bar, then paste it here.</p><label class="field"><span>Callback URL</span><textarea id="spotify-callback" rows="3" autocomplete="off" spellcheck="false" placeholder="'+redirectUri+'?code=…&amp;state=…"></textarea></label><div class="row"><button class="primary" id="spotify-finish" '+disabled+'>Finish connection</button><button class="secondary" id="spotify-cancel" '+disabled+'>Cancel</button></div><p class="help">The authorization attempt expires after five minutes. Do not share the callback URL.</p></div></div>':''):'')+
 '</section><aside class="panel"><h2>Before connecting</h2><p>Use your own eligible Spotify developer app. Spotify playback control requires Premium and an active playback device.</p><p>Thingy never asks for your Spotify password. Sign-in happens only on Spotify and the resulting tokens are stored privately on Thingy.</p><p class="help">No SSH connection or port forwarding is required.</p></aside></div>';
}
async function loadSpotify(){
 try{spotify={...await api("/api/spotify/status"),loaded:true};if(tab==="spotify")renderSpotify();}catch(e){if(tab==="spotify")notice(e.message,true);}
}
async function spotifyAction(action,body={}){
 if(spotifyBusy)return;spotifyBusy=true;const active=document.activeElement;if(active?.tagName==="BUTTON")active.disabled=true;
 try{
  const result=await api("/api/spotify/"+action,body);
  if(action==="start"){spotifyUrl=result.url;spotifyConnecting=true;notice("Sign-in is ready. Open Spotify to continue.");}
  if(action==="finish"){spotify={...result,loaded:true};spotifyUrl="";spotifyConnecting=false;spotifyDraft="";notice("Spotify linked. Open Spotify on Thingy to begin.");}
  if(action==="cancel"){spotifyUrl="";spotifyConnecting=false;notice("Authorization cancelled.");}
  if(action==="disconnect"){spotify={...result,loaded:true};spotifyUrl="";spotifyConnecting=false;spotifyDraft="";notice("Spotify disconnected from this Thingy.");}
  if(action==="check")notice(result.device?"Spotify is working. Active device: "+result.device:"Spotify is working. Start playback on your phone or PC.");
  if(tab==="spotify"&&action!=="check"){spotifyBusy=false;renderSpotify();}
 }catch(e){notice(e.message,true);}
 finally{spotifyBusy=false;if(active?.isConnected)active.disabled=false;}
}
function render(){recording=null;document.querySelectorAll("[data-tab]").forEach(b=>b.classList.toggle("active",b.dataset.tab===tab));$("title").textContent=titles[tab][0];$("subtitle").textContent=titles[tab][1];({dashboard:renderDashboard,deck:renderDeck,clock:renderClock,picture:renderPicture,weather:renderWeather,pc:renderPC,spotify:renderSpotify})[tab]();$("save").disabled=!dirty||saveBusy||uploadBusy||!!picking;if($("preview-changes"))$("preview-changes").hidden=!["deck","dashboard","clock","picture","weather"].includes(tab);$("save").parentElement?.classList.toggle("hidden",tab==="spotify"&&!dirty);}
function targetObject(key){if(tab==="deck")return ["page-name","profile_app"].includes(key)?config.pages[page]:current();return config[tab]}
function writeField(e){const key=e.target.dataset.key;if(!key)return;const obj=targetObject(key);if(key==="target"&&tab==="deck"&&obj.kind==="steam"){selectSteamGame(obj,e.target.value);return;}const value=e.target.type==="checkbox"?e.target.checked:e.target.type==="number"||e.target.type==="range"||key==="text_size"?Number(e.target.value):e.target.value;obj[key==="page-name"?"name":key]=value;if(key==="kind"){previewMute="live";pasteKey="";obj.target=value==="page"?"0":value==="thingy_app"?"spotify":value==="audio"?"speaker_mute":value==="power"?"lock":value==="app_audio"?appAudioOptions({target:""})[1]?.[0]||"":"";if(value==="macro"&&(!Array.isArray(obj.steps)||!obj.steps.length))obj.steps=[newStep()];render();}if(key==="target"&&tab==="deck"&&isAudio(obj)){previewMute="live";pasteKey="";render();}if(key==="active_when_running"||key==="enabled"){render();}if(key==="icon_size"&&$("icon-size-value"))$("icon-size-value").textContent=iconSize(obj)+"%";if(key==="layout"&&value!=="plain"&&!obj.photo){obj.photo="figma";render();}if(key==="page-name"){const b=document.querySelector(".page-tabs .active");if(b)b.textContent=value;}mark();if(tab==="deck")deckGrid();else if(tab==="dashboard")dashboardGrid();else preview();}
async function uploadImage(file,kind){
 const bitmap=await createImageBitmap(file);const bound=kind==="icon"?256:1200;const ratio=Math.min(1,bound/Math.max(bitmap.width,bitmap.height));const canvas=document.createElement("canvas");canvas.width=Math.max(1,Math.round(bitmap.width*ratio));canvas.height=Math.max(1,Math.round(bitmap.height*ratio));const ctx=canvas.getContext("2d");ctx.drawImage(bitmap,0,0,canvas.width,canvas.height);bitmap.close();
 const data=canvas.toDataURL(kind==="icon"?"image/png":"image/jpeg",.88).split(",")[1];return (await api("/api/upload",{kind,data})).id;
}
function changeImage(key,id){if(key==="photos"){if(config.picture.photos.length<30)config.picture.photos.push(id);}else {const obj=targetObject(key);obj[key]=id;if(key==="icon")obj.steam_art="";}mark();render();}
function imageTarget(key){return {obj:targetObject(key),key,tab,kind:["icon","muted_icon","active_icon"].includes(key)?"icon":"photo"};}
function targetExists(t){return t.tab==="deck"?config.pages.some(p=>p.buttons.includes(t.obj)):config[t.tab]===t.obj;}
async function uploadFiles(files,t){
 if(uploadBusy||saveBusy||!files.length){if(uploadBusy||saveBusy)notice("Wait for the current upload or save to finish.");return;}
 uploadBusy=true;$("save").disabled=true;notice("Uploading image…");
 try{
  for(const file of files){
   if(t.key==="photos"&&t.obj.photos.length>=30)break;
   if(!targetExists(t))throw Error("The selected item was removed.");
   const id=await uploadImage(file,t.kind);
   if(!targetExists(t))throw Error("The selected item was removed.");
   if(t.key==="photos")t.obj.photos.push(id);else {t.obj[t.key]=id;if(t.key==="icon")t.obj.steam_art="";}
   mark();
  }
  render();notice("Image ready. Save changes to update Thingy.");
 }catch(e){notice(e.message,true);}finally{uploadBusy=false;$("save").disabled=!dirty||saveBusy||!!picking;}
}
function chooseUpload(key,kind){
 const target=imageTarget(key),f=document.createElement("input");f.type="file";f.accept="image/png,image/jpeg,image/webp";f.multiple=key==="photos";
 f.onchange=()=>uploadFiles(Array.from(f.files),target);f.click();
}
document.addEventListener("paste",e=>{
 if(!config||recording||tab==="pc"||$("app").classList.contains("hidden"))return;
 const images=ThingyInput.clipboardImages(e);if(!images.length)return;
 e.preventDefault();const key=pasteKey||(tab==="deck"?"icon":tab==="picture"?"photos":"photo");pasteKey="";
 uploadFiles(images,imageTarget(key));
});
function recordHint(message){if(recording?.hint)recording.hint.textContent=message;}
function stopRecording(message){
 if(!recording)return;
 recording.button.textContent="Record shortcut";recording.button.classList.remove("recording");
 recordHint(message||"Click Record, then press the shortcut.");recording=null;
}
function beginRecording(el,stepIndex=null){
 if(recording){const same=recording.button===el;stopRecording();if(same)return;}
 const obj=stepIndex===null?current():current().steps[stepIndex];
 const parent=stepIndex===null?$("content"):el.closest(".macro-step");
 if(!obj||!parent)return;
 recording={obj,button:el,hint:stepIndex===null?$("record-hint"):parent.querySelector(".record-hint"),field:parent.querySelector(stepIndex===null?'[data-key="target"]':'[data-step-key="target"]')};
 el.textContent="Cancel recording";el.classList.add("recording");
 recordHint("Recording… press and hold your shortcut.");el.focus();
}
document.addEventListener("keydown",e=>{
 if(!recording)return;
 e.preventDefault();e.stopImmediatePropagation();
 if(e.repeat)return;
 const r=ThingyInput.shortcut(e);recordHint(r.display);
 if(r.state==="recorded"){
  recording.obj.target=r.value;mark();if(recording.field)recording.field.value=r.value;
  stopRecording("Recorded "+r.value+".");deckGrid();
 }
},true);
window.addEventListener("blur",()=>{if(recording)stopRecording("Recording paused when the browser lost focus. Try again.");});
async function browsePC(stepIndex=null){
 if(!canPick())return;
 // Capture the object so switching pages during the native dialog cannot change
 // a different button by accident.
 picking={id:null,obj:tab==="deck"?(stepIndex===null?current():current().steps[stepIndex]):null,deadline:Date.now()+190000};updatePickerControls();
 try{const p=await api("/api/pick-app",{});picking.id=p.id;notice("Choose an application in the Windows file picker.");}
 catch(e){picking=null;updatePickerControls();notice(e.message,true);}
}
function applyPickerStatus(){
 if(!picking||!picking.id)return;
 if(Date.now()>picking.deadline){picking=null;notice("The Windows file picker timed out. Try again.");return;}
 if(!status.picker||picking.id!==status.picker.id)return;
 const p=status.picker;
 if(!["selected","cancelled","expired","failed"].includes(p.state))return;
 const selected=picking.obj;picking=null;
 if(p.state==="selected"){
  const owner=selected&&config.pages.flatMap(p=>p.buttons).find(b=>b===selected||(b.kind==="macro"&&b.steps?.includes(selected)));
  if(owner&&selected.kind==="app"){
   selected.target=p.app_id;
   if(owner===selected&&!selected.label)selected.label=(p.name||"App").slice(0,28);
   mark();if(tab==="deck"&&current()===owner)render();else if(tab==="deck")deckGrid();
  }
  notice("Approved "+(p.name||"application")+". "+(selected?"Save changes to update Thingy.":"Choose it from an app button.")); 
 }else notice(p.state==="failed"?"Windows could not approve the app. Check the companion window and try again.":p.state==="expired"?"The file picker timed out. Try again.":"Application selection cancelled.",p.state==="failed");
 updatePickerControls();
}
function writeMacroField(e){
 const key=e.target.dataset.stepKey,i=Number(e.target.dataset.step);
 if(tab!=="deck"||current().kind!=="macro"||!current().steps?.[i])return;
 const step=current().steps[i];
 if(key==="kind"){step.kind=e.target.value;step.target="";step.ms=500;render();}
 else if(key==="ms"){step.ms=Math.round(Number(e.target.value)*1000);}
 else if(key==="target"){step.target=e.target.value;}
 mark();
}
$("content").addEventListener("input",e=>{
 if(e.target.id==="spotify-client"){spotifyDraft=e.target.value;return;}
 if(e.target.dataset.steamSearch!==undefined){
  const key=e.target.dataset.steamSearch,b=key==="tile"?current():current().steps?.[Number(key)];
  const el=document.querySelector('[data-steam-select="'+key+'"]');
  if(b&&el)el.innerHTML=steamOptions(b,e.target.value).map(([v,n])=>opt(v,n,b.target)).join("");
  return;
 }
 if(e.target.dataset.stepKey&&e.target.tagName!=="SELECT"){writeMacroField(e);return;}
 if(e.target.dataset.key&&e.target.tagName!=="SELECT"&&e.target.type!=="checkbox")writeField(e);
});
$("content").addEventListener("change",e=>{
 if(e.target.dataset.dashApp!==undefined){
  const pages=dashboardPages(),tiles=pages[dashPage],old=tiles[dashTile],value=e.target.value;
  if(saveBusy||!dashOptions.some(x=>x[0]===value)){e.target.value=old;return;}
  tiles[dashTile]=value;
  if(!dashboardHasSettings(pages)){tiles[dashTile]=old;e.target.value=old;notice("Keep at least one Settings tile across your dashboard pages.",true);return;}
  dashSwap=null;mark();render();return;
 }
 if(e.target.id==="mute-preview"){previewMute=e.target.value;deckGrid();return;}
 if(e.target.dataset.stepKey&&e.target.tagName==="SELECT"){writeMacroField(e);return;}
 if(e.target.dataset.key&&(e.target.tagName==="SELECT"||e.target.type==="checkbox"))writeField(e);
});
document.addEventListener("click",async e=>{
 const b=e.target.closest("button");if(!b||!config)return;
 const d=b.dataset;
 if(b.id==="record-shortcut"||d.recordStep!==undefined){beginRecording(b,d.recordStep===undefined?null:Number(d.recordStep));return;}
 if(recording)stopRecording();
 if(b.id==="browse-pc"||d.browseStep!==undefined){await browsePC(d.browseStep===undefined?null:Number(d.browseStep));return;}
 if(tab==="deck"&&current().kind==="macro"){
  const steps=current().steps;
  if(b.id==="add-macro-step"&&steps.length<12){steps.push(newStep());mark();render();return;}
  if(d.stepRemove!==undefined){steps.splice(Number(d.stepRemove),1);mark();render();return;}
  if(d.stepMove!==undefined){const i=Number(d.stepMove),j=i+Number(d.dir);if(j>=0&&j<steps.length){[steps[i],steps[j]]=[steps[j],steps[i]];mark();render();}return;}
 }
 if(b.id==="steam-art"&&tab==="deck"){await applySteamArt(current(),true);return;}
 if(b.id==="reset-color"&&tab==="deck"){current().color="#424242";mark();render();return;}
 if(d.library){libraryKey=libraryKey===d.library?"":d.library;render();return;}
 if(d.libraryIcon){const key=d.libraryKey;libraryKey="";changeImage(key,"icon:"+d.libraryIcon);return;}
 if(tab==="dashboard"){
  if(d.dashTile!==undefined){
   const i=Number(d.dashTile),pages=dashboardPages();if(!validDashSlot(pages,dashPage,i))return;
   if(dashSwap){const source=dashSwap;dashSwap=null;if(swapDashboard(source.page,source.slot,dashPage,i)){notice("Tiles swapped. Save changes to update Thingy.");return;}}
   dashTile=i;render();return;
  }
  if(d.dashPage!==undefined||d.dashNav!==undefined){
   const pages=dashboardPages(),next=d.dashPage!==undefined?Number(d.dashPage):(dashPage+Number(d.dashNav)+pages.length)%pages.length;
   if(Number.isInteger(next)&&next>=0&&next<pages.length){dashPage=next;dashTile=0;render();}return;
  }
  if(b.id==="dashboard-swap"){dashSwap=dashSwap?null:{page:dashPage,slot:dashTile};render();return;}
  if(b.id==="add-dashboard-page"){
   const pages=dashboardPages();if(saveBusy||pages.length>=8)return;
   pages.push(Array(6).fill("empty"));setDashboardPages(pages);dashPage=pages.length-1;dashTile=0;dashSwap=null;mark();render();return;
  }
  if(b.id==="delete-dashboard-page"){
   const pages=dashboardPages();if(saveBusy||pages.length<=1)return;
   const remaining=pages.filter((_,i)=>i!==dashPage);
   if(!dashboardHasSettings(remaining)){notice("Move Settings to another page before deleting this one.",true);return;}
   if(confirm("Delete this dashboard page?")){setDashboardPages(remaining);dashPage=Math.min(dashPage,remaining.length-1);dashTile=0;dashSwap=null;mark();render();}return;
  }
  if(b.id==="reset-dashboard"){if(saveBusy||!confirm("Restore the original dashboard and remove custom pages?"))return;config.dashboard=newDashboard();dashPage=0;dashTile=0;dashSwap=null;mark();render();return;}
 }
 if(b.id==="preview-changes"){const el=$("deck-grid")||$("dashboard-grid")||$("preview");if(el){const view=$("expanded-content");view.replaceChildren(el.cloneNode(true));view.firstElementChild.removeAttribute("id");if(tab==="dashboard"){view.firstElementChild.inert=true;view.querySelectorAll(".active,.swap-source").forEach(t=>t.classList.remove("active","swap-source"));}$("expanded-preview").showModal();}return;}
 if(b.id==="close-preview"){$("expanded-preview").close();return;}
 if(d.paste){pasteKey=d.paste;notice("Press Ctrl+V to paste an image from your clipboard.");return;}
 if(d.tab){if(tab==="spotify"&&$("spotify-client"))spotifyDraft=$("spotify-client").value;tab=d.tab;dashSwap=null;previewMute="live";pasteKey="";libraryKey="";render();notice("");if(tab==="spotify"&&!spotify.loaded)loadSpotify();return;}
 if(d.page!==undefined){page=+d.page;button=0;previewMute="live";pasteKey="";render();return;}
 if(d.button!==undefined){button=+d.button;previewMute="live";pasteKey="";libraryKey="";render();return;}
 if(d.upload){chooseUpload(d.upload,d.kind);return;}
 if(d.figma){changeImage(d.figma,"figma");return;}
 if(d.clear){changeImage(d.clear,"");return;}
 if(d.remove!==undefined){config.picture.photos.splice(+d.remove,1);mark();render();return;}
 if(d.move!==undefined){const i=+d.move,j=i+(+d.dir);[config.picture.photos[i],config.picture.photos[j]]=[config.picture.photos[j],config.picture.photos[i]];mark();render();return;}
 if(b.id==="add-page"){config.pages.push(newPage());page=config.pages.length-1;button=0;mark();render();}
 if(b.id==="delete-page"&&config.pages.length>1&&confirm("Delete this page?")){config.pages.splice(page,1);for(const p of config.pages)for(const item of p.buttons)if(item.kind==="page"){const n=+item.target;if(n===page){item.kind="none";item.target="";}else if(n>page)item.target=String(n-1);}page=Math.max(0,page-1);button=0;mark();render();}
 if(b.id==="clear-button"){previewMute="live";pasteKey="";config.pages[page].buttons[button]=newButton();mark();render();}
 if(b.id==="search-city"){try{const results=await api("/api/places?q="+encodeURIComponent($("city-search").value));$("search-results").replaceChildren();for(const r of results){const x=document.createElement("button");x.className="secondary";x.textContent=r.name;x.onclick=()=>{Object.assign(config.weather,{place:r.name,lat:r.lat,lon:r.lon});mark();render();};$("search-results").append(x);}if(!results.length)$("search-results").textContent="No locations found.";}catch(err){notice(err.message,true)}}
 if(b.id==="pair"){if((status.pc||token)&&!confirm("Replace the current pairing? The previous companion will be disconnected."))return;try{token=(await api("/api/pair",{})).token;render();}catch(err){notice(err.message,true)}return;}
 if(b.id==="copy-pair"){notice(copyField($("pair-code"))?"Setup code copied. Paste it in Thingy Companion.":"Setup code selected. Press Ctrl+C to copy.");return;}
 if(b.id==="copy-redirect"){notice(copyField($("spotify-redirect"))?"Redirect URI copied.":"Redirect URI selected. Press Ctrl+C to copy.");return;}
 if(b.id==="spotify-reconnect"){spotifyConnecting=true;renderSpotify();return;}
 if(b.id==="spotify-start"){spotifyDraft=$("spotify-client").value.trim();await spotifyAction("start",{client_id:spotifyDraft});return;}
 if(b.id==="spotify-finish"){await spotifyAction("finish",{callback:$("spotify-callback").value.trim()});return;}
 if(b.id==="spotify-check"){await spotifyAction("check");return;}
 if(b.id==="spotify-cancel"){await spotifyAction("cancel");return;}
 if(b.id==="spotify-disconnect"){if(confirm("Disconnect Spotify from Thingy? You can link again later."))await spotifyAction("disconnect");return;}
});
function moveTile(fromPage,fromSlot,toPage,toSlot){
 if(saveBusy||!config.pages[fromPage]||!config.pages[toPage]||!Number.isInteger(fromSlot)||!Number.isInteger(toSlot)||fromSlot<0||fromSlot>=12||toSlot<0||toSlot>=12)return false;
 if(fromPage===toPage&&fromSlot===toSlot)return false;
 const a=config.pages[fromPage].buttons,b=config.pages[toPage].buttons;
 [a[fromSlot],b[toSlot]]=[b[toSlot],a[fromSlot]];
 page=toPage;button=toSlot;mark();render();return true;
}
function unusedTile(b){
 return b.kind==="none"&&!b.label&&!b.icon&&!b.muted_icon&&!b.active_icon&&!b.active_when_running&&(!b.shape||b.shape==="rounded")&&(!b.text_position||b.text_position==="auto")&&(b.text_size??17)===17&&(b.icon_x??50)===50&&(b.icon_y??50)===50&&iconSize(b)===100&&safeColor(b.color)==="#424242";
}
function clearDrag(){
 dragged=null;document.querySelectorAll(".drag-over,.dragging").forEach(el=>el.classList.remove("drag-over","dragging"));
}
document.addEventListener("dragstart",e=>{
 if(!config||saveBusy)return;
 if(tab==="dashboard"){
  const tile=e.target.closest?.("[data-dash-tile]");if(!tile||!e.dataTransfer)return;
  const slot=Number(tile.dataset.dashTile),pages=dashboardPages();if(!validDashSlot(pages,dashPage,slot))return;
  dragged={dashboard:true,page:dashPage,slot,obj:pages[dashPage],value:pages[dashPage][slot]};
  e.dataTransfer.effectAllowed="move";e.dataTransfer.setData("text/plain","Thingy dashboard tile");tile.classList.add("dragging");return;
 }
 if(tab!=="deck")return;
 const tile=e.target.closest?.("[data-button]");
 if(!tile||!e.dataTransfer)return;
 dragged={page,slot:Number(tile.dataset.button),obj:config.pages[page].buttons[Number(tile.dataset.button)]};
 e.dataTransfer.effectAllowed="move";e.dataTransfer.setData("text/plain","Thingy tile");tile.classList.add("dragging");
});
document.addEventListener("dragover",e=>{
 if(!dragged||!((dragged.dashboard&&tab==="dashboard")||(!dragged.dashboard&&tab==="deck")))return;
 const dest=e.target.closest?.(dragged.dashboard?"[data-dash-tile],[data-dash-page]":"[data-button],[data-page]");
 if(!dest)return;
 e.preventDefault();e.dataTransfer.dropEffect="move";
 document.querySelectorAll(".drag-over").forEach(el=>{if(el!==dest)el.classList.remove("drag-over");});dest.classList.add("drag-over");
});
document.addEventListener("drop",e=>{
 if(!dragged||!((dragged.dashboard&&tab==="dashboard")||(!dragged.dashboard&&tab==="deck")))return;
 const source=dragged,dest=e.target.closest?.(source.dashboard?"[data-dash-tile],[data-dash-page]":"[data-button],[data-page]");clearDrag();if(!dest)return;
 e.preventDefault();
 if(source.dashboard){
  const pages=dashboardPages();
  if(pages[source.page]!==source.obj||source.obj[source.slot]!==source.value){notice("The source tile changed. Try dragging again.",true);return;}
  let p=dashPage,i;
  if(dest.dataset.dashTile!==undefined)i=Number(dest.dataset.dashTile);
  else{
   p=Number(dest.dataset.dashPage);if(p===source.page)return;
   i=pages[p]?.indexOf("empty")??-1;if(i<0){notice("That page has no free slots. Use Swap selected tile to swap across pages.",true);return;}
  }
  if(swapDashboard(source.page,source.slot,p,i))notice("Tile moved. Save changes to update Thingy.");return;
 }
 if(config.pages[source.page]?.buttons[source.slot]!==source.obj){notice("The source tile changed. Try dragging again.",true);return;}
 let p=page,i;
 if(dest.dataset.button!==undefined)i=Number(dest.dataset.button);
 else{
  p=Number(dest.dataset.page);if(p===source.page)return;
  i=config.pages[p]?.buttons.findIndex(unusedTile)??-1;
  if(i<0){notice("That page has no free slots. Clear a slot first.",true);return;}
 }
 if(moveTile(source.page,source.slot,p,i))notice("Tile moved. Save changes to update Thingy.");
});
document.addEventListener("dragend",clearDrag);
$("save").onclick=async()=>{if(!config||saveBusy||uploadBusy||picking)return;saveBusy=true;$("save").disabled=true;try{config=await api("/api/config",config);dashSwap=null;clean();render();notice("Changes saved. Thingy will update automatically.");}catch(e){notice(e.message,true);$("save").disabled=false;}finally{saveBusy=false;}};
async function refreshStatus(){
 try{
  const old=status.pc,oldApps=JSON.stringify(status.apps),oldGames=JSON.stringify(status.steam_games),oldSteam=status.steam_supported,oldAudio=JSON.stringify([status.audio_supported,status.audio,status.advanced]),oldVersion=advanced().version;status=await api("/api/status");
  $("pc-indicator").classList.toggle("online",status.pc);$("pc-indicator").querySelector("span").textContent=status.pc?(companionOutdated()?"PC update available":"PC connected"):"PC disconnected";
  if(status.pc&&!old)token="";if(tab==="pc"&&(old!==status.pc||oldApps!==JSON.stringify(status.apps)||oldVersion!==advanced().version))render();
  if(tab==="deck"){if($("audio-hint"))$("audio-hint").textContent=audioHint(current());if(!dragged&&(old!==status.pc||oldAudio!==JSON.stringify([status.audio_supported,status.audio,status.advanced])))deckGrid();}
  if(tab==="dashboard")updateDashboardStatus();
  if(tab==="deck"){const a=document.querySelector('[data-key="profile_app"]');if(a&&oldApps!==JSON.stringify(status.apps))a.innerHTML=profileOptions(config.pages[page]).map(x=>opt(x[0],x[1],config.pages[page].profile_app||"")).join("");const t=document.querySelector('[data-key="target"]');if(t&&document.activeElement!==t&&current().kind==="app_audio"&&oldAudio!==JSON.stringify([status.audio_supported,status.audio,status.advanced]))t.innerHTML=appAudioOptions(current()).map(x=>opt(x[0],x[1],current().target)).join("");}
  applyPickerStatus();updatePickerControls(oldApps!==JSON.stringify(status.apps));updateSteamControls(oldGames!==JSON.stringify(status.steam_games)||oldSteam!==status.steam_supported||old!==status.pc);
 }catch(_){}
}
async function start(){const wanted=(location.hash||"").slice(1);if(Object.prototype.hasOwnProperty.call(titles,wanted))tab=wanted;config=await api("/api/config");if(!config.dashboard)config.dashboard=newDashboard();$("login").classList.add("hidden");$("app").classList.remove("hidden");$("host").textContent=location.host;render();clean();if(tab==="spotify")loadSpotify();refreshStatus();if(!statusTimer)statusTimer=setInterval(refreshStatus,3000);}
$("pinform").onsubmit=async e=>{e.preventDefault();try{await api("/api/login",{pin:$("pin").value});$("pin").value="";await start();}catch(err){$("login-error").textContent=err.message;}};
window.addEventListener("beforeunload",e=>{if(dirty){e.preventDefault();e.returnValue="";}});
start().catch(()=>{});

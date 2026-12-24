/* Browser end-to-end test: mock only Spotify's HTTPS token exchange/playback.
 * The editor HTTP server, PIN, PKCE state, callback and pairing code are real. */
"use strict";
const {chromium}=require("playwright"),assert=require("node:assert/strict"),fs=require("node:fs"),os=require("node:os"),path=require("node:path"),{spawn}=require("node:child_process");
const tmp=fs.mkdtempSync(path.join(process.env.TMPDIR||os.tmpdir(),"thingy-setup-browser-")),port=18792,origin="http://127.0.0.1:"+port;
const child=spawn(process.env.PYTHON||"python3",["-c",`import config_server as c, spotify_api as s
s.token_request=lambda fields: {"access_token":"fake-access","refresh_token":"fake-refresh","expires_in":3600}
s.api=lambda endpoint: {"device":{"name":"Fixture PC"}}
server=c.BoundedHTTPServer(("127.0.0.1",c.PORT),c.Handler)
server.editor=c.Editor()
server.serve_forever()`],{env:{...process.env,XDG_CONFIG_HOME:tmp,THINGY_CONFIG_PORT:String(port),PYTHONPATH:__dirname},stdio:"ignore"});
(async()=>{
 let browser;
 try{
  const dir=path.join(tmp,"thingy");
  for(let i=0;i<80&&!fs.existsSync(path.join(dir,"editor-info.json"));i++)await new Promise(r=>setTimeout(r,100));
  const pin=JSON.parse(fs.readFileSync(path.join(dir,"editor-info.json"))).pin;
  browser=await chromium.launch({executablePath:process.env.CHROMIUM||chromium.executablePath(),headless:true,args:["--no-sandbox","--disable-dev-shm-usage"]});
  const page=await browser.newPage({viewport:{width:1366,height:900}});
  const errors=[];page.on("pageerror",err=>errors.push(err.message));
  await page.goto(origin+"/#spotify");
  await page.locator("#pin").fill(pin);await page.locator("#pinform button").click();
  await page.locator("#spotify-client:not([disabled])").waitFor();
  await page.locator("#spotify-client").fill("a".repeat(32));await page.locator("#spotify-start").click();
  const link=page.getByRole("link",{name:"Open Spotify sign-in"});await link.waitFor();
  const authorization=new URL(await link.getAttribute("href"));
  assert.equal(authorization.hostname,"accounts.spotify.com");assert.equal(authorization.searchParams.get("redirect_uri"),"http://127.0.0.1:8765/callback");
  await page.locator("#spotify-callback").fill("http://127.0.0.1:8765/callback?code=example-code&state="+authorization.searchParams.get("state"));
  await page.locator("#spotify-finish").click();await page.locator("#spotify-check").waitFor();
  await page.locator("#spotify-check").click();await page.getByText("Spotify is working. Active device: Fixture PC").waitFor();
  await page.locator('[data-tab="pc"]').click();await page.locator("#pair").click();await page.locator("#pair-code").waitFor();
  const lines=(await page.locator("#pair-code").inputValue()).split("\n");
  assert.equal(lines[0],"THINGY-PAIR-V1");assert.equal(lines[1],origin);assert.match(lines[2],/^[A-Za-z0-9_-]{43}$/);
  await page.locator("#copy-pair").click();
  await page.locator('[data-tab="spotify"]').click();
  page.once("dialog",d=>d.accept());await page.locator("#spotify-disconnect").click();
  await page.locator("#spotify-start").waitFor();
  await page.locator('[data-tab="deck"]').click();
  await page.locator('[data-key="kind"]').selectOption("thingy_app");
  assert.equal(await page.locator('[data-key="target"]').inputValue(),"spotify");
  await page.locator('[data-button="1"]').click();
  await page.locator('[data-key="kind"]').selectOption("audio");
  await page.locator('[data-key="target"]').selectOption("mic_mute");
  await page.locator('[data-key="icon_size"]').evaluate(el=>{el.value="55";el.dispatchEvent(new Event("input",{bubbles:true}));});
  assert.equal(await page.locator("#icon-size-value").textContent(),"55%");
  // Import two real, distinct PNGs through the normal browser upload tool.
  async function upload(key,color){
   const buffer=Buffer.from(await page.evaluate(color=>{
    const canvas=document.createElement("canvas");canvas.width=32;canvas.height=32;
    const ctx=canvas.getContext("2d");ctx.fillStyle=color;ctx.fillRect(0,0,32,32);
    return canvas.toDataURL("image/png").split(",")[1];
   },color),"base64");
   const chooser=page.waitForEvent("filechooser");
   await page.locator('[data-upload="'+key+'"]').click();
   await (await chooser).setFiles({name:key+".png",mimeType:"image/png",buffer});
   await page.locator('[data-clear="'+key+'"]').waitFor();
  }
  await upload("icon","#00ff00");
  await upload("muted_icon","#ff0000");
  const tile=page.locator('[data-button="1"]');
  await page.locator("#mute-preview").selectOption("normal");
  const normalImage=await tile.locator("img").getAttribute("src");
  assert.equal(await tile.evaluate(e=>e.style.getPropertyValue("--icon-size")),"55%");
  await page.locator("#mute-preview").selectOption("muted");
  await tile.locator(".tile-state.muted").waitFor();
  const mutedImage=await tile.locator("img").getAttribute("src");
  assert.notEqual(normalImage,mutedImage);
  assert.equal(await tile.evaluate(e=>getComputedStyle(e).backgroundColor),"rgb(180, 35, 47)");
  await page.locator("#save").click();
  await page.getByText("Changes saved. Thingy will update automatically.").waitFor();
  const config=await (await page.request.get(origin+"/api/config")).json();
  assert.equal(config.pages[0].buttons[0].target,"spotify");
  assert.equal(config.pages[0].buttons[1].icon_size,55);
  assert.notEqual(config.pages[0].buttons[1].icon,config.pages[0].buttons[1].muted_icon);
  await page.reload();await page.locator('[data-tab="deck"]').click();
  await page.locator('[data-button="1"]').click();
  assert.equal(await page.locator("#mute-preview").inputValue(),"live");
  async function pcMute(muted){
   const response=await page.request.post(origin+"/api/pc",{headers:{Authorization:"Bearer "+lines[2]},data:{apps:[],audio_supported:true,audio:{microphone:{muted,volume:60}},wait_ms:0}});
   assert.equal(response.status(),200);
  }
  await pcMute(true);await tile.locator(".tile-state.muted").waitFor({timeout:10000});
  assert.equal(await tile.locator("img").getAttribute("src"),mutedImage);
  await pcMute(false);await tile.locator(".tile-state.muted").waitFor({state:"detached",timeout:10000});
  assert.equal(await tile.locator("img").getAttribute("src"),normalImage);
  // Dashboard: change the selected app, drag to swap, create another page,
  // swap across pages via taps, and persist the result without losing Settings.
  await page.locator('[data-tab="dashboard"]').click();
  await page.locator('[data-key="enabled"]').check();
  await page.locator('[data-dash-tile="0"]').click();
  await page.locator('#dashboard-app').selectOption("clock_widget");
  await page.locator('[data-dash-tile="1"]').click();
  await page.locator('#dashboard-app').selectOption("pc_widget");
  await page.locator('[data-dash-tile="0"]').dragTo(page.locator('[data-dash-tile="1"]'));
  assert.equal(await page.locator('[data-dash-tile="0"]').getAttribute("aria-label"),"Tile 1: PC status widget");
  assert.equal(await page.locator('[data-dash-tile="1"]').getAttribute("aria-label"),"Tile 2: Clock widget");
  await page.locator('#add-dashboard-page').click();
  await page.locator('#dashboard-app').selectOption("weather_widget");
  await page.locator('[data-dash-page="0"]').click();
  await page.locator('[data-dash-tile="1"]').dragTo(page.locator('[data-dash-page="1"]'));
  assert.equal(await page.locator('[data-dash-tile="1"]').getAttribute("aria-label"),"Tile 2: Clock widget");
  await page.locator('[data-dash-tile="0"]').click();
  await page.locator('#dashboard-swap').click();
  await page.locator('[data-dash-page="0"]').click();
  await page.locator('[data-dash-tile="0"]').click();
  assert.equal(await page.locator('[data-dash-tile="0"]').getAttribute("aria-label"),"Tile 1: Weather widget");
  await page.locator('[data-dash-tile="5"]').click();
  await page.locator('#dashboard-app').selectOption("empty");
  assert.equal(await page.locator('#dashboard-app').inputValue(),"settings");
  await page.locator('#preview-changes').click();
  await page.locator('#expanded-preview[open]').waitFor();
  assert.ok((await (await page.request.get(origin+"/api/config")).json()).dashboard.enabled===false);
  await page.locator('#close-preview').click();
  await page.locator('#save').click();await page.getByText("Changes saved. Thingy will update automatically.").waitFor();
  const dashboardSaved=await (await page.request.get(origin+"/api/config")).json();
  assert.deepEqual(dashboardSaved.dashboard.tiles,["weather_widget","empty","weather","clock","picture","settings"]);
  assert.deepEqual(dashboardSaved.dashboard.extra_pages,[["pc_widget","clock_widget","empty","empty","empty","empty"]]);
  await page.reload();await page.locator('[data-tab="dashboard"]').click();
  await page.locator('[data-dash-nav="1"]').click();
  assert.equal(await page.locator('[data-dash-tile="1"]').getAttribute("aria-label"),"Tile 2: Clock widget");
  await page.setViewportSize({width:390,height:844});
  assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=window.innerWidth+1),"mobile dashboard must not overflow");
  await page.setViewportSize({width:1366,height:900});
  await page.locator('[data-tab="deck"]').click();
  await page.locator('[data-button="2"]').click();
  await page.locator('[data-key="kind"]').selectOption("power");
  await page.locator('[data-key="target"]').selectOption("sleep");
  await page.locator('[data-library="icon"]').click();
  await page.locator('[data-library-icon="sleep"]').click();
  await page.locator('[data-key="shape"]').selectOption("circle");
  await page.locator('[data-key="text_size"]').selectOption("24");
  await page.locator('[data-key="text_position"]').selectOption("bottom");
  await page.locator("#save").click();await page.getByText("Changes saved. Thingy will update automatically.").waitFor();
  const after=await (await page.request.get(origin+"/api/config")).json();
  assert.equal(after.dashboard.tiles[0],"weather_widget");
  assert.equal(after.dashboard.extra_pages[0][1],"clock_widget");
  assert.equal(after.pages[0].buttons[2].icon,"icon:sleep");
  assert.equal(after.pages[0].buttons[2].shape,"circle");
  assert.equal(after.pages[0].buttons[2].text_size,24);
  await page.setViewportSize({width:390,height:844});
  assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=window.innerWidth+1),"mobile deck view must not overflow");
  await page.locator('[data-tab="spotify"]').click();
  await page.setViewportSize({width:390,height:844});await page.locator("#spotify-client").waitFor();
  assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=window.innerWidth+1),"mobile Spotify view must not overflow");
  assert.deepEqual(errors,[]);
  console.log("Browser setup, PKCE callback, connection check, pairing code, disconnect and mobile layout passed.");
 }finally{if(browser)await browser.close();if(child.exitCode===null){child.kill();await new Promise(resolve=>child.once("exit",resolve));}fs.rmSync(tmp,{recursive:true,force:true});}
})().catch(err=>{console.error(err);process.exitCode=1;});

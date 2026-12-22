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
  await page.setViewportSize({width:390,height:844});await page.locator("#spotify-client").waitFor();
  assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=window.innerWidth+1),"mobile Spotify view must not overflow");
  assert.deepEqual(errors,[]);
  console.log("Browser setup, PKCE callback, connection check, pairing code, disconnect and mobile layout passed.");
 }finally{if(browser)await browser.close();if(child.exitCode===null){child.kill();await new Promise(resolve=>child.once("exit",resolve));}fs.rmSync(tmp,{recursive:true,force:true});}
})().catch(err=>{console.error(err);process.exitCode=1;});

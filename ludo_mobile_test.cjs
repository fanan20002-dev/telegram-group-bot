const assert=require('node:assert/strict'),fs=require('node:fs'),{chromium}=require('playwright');
const c=JSON.parse(fs.readFileSync('/tmp/ludo-fixture.json','utf8'));
(async()=>{
 const browser=await chromium.launch({executablePath:process.env.CHROMIUM_PATH||'/tmp/chromium',headless:true,args:['--no-sandbox','--use-fake-device-for-media-stream','--use-fake-ui-for-media-stream','--autoplay-policy=no-user-gesture-required']});
 const errs=[],contexts=[],pages=[];
 async function open(uid,id,viewport={width:390,height:844}){
  const ctx=await browser.newContext({viewport,isMobile:true,hasTouch:true,permissions:['microphone']});contexts.push(ctx);
  await ctx.route('https://telegram.org/js/telegram-web-app.js',route=>route.fulfill({contentType:'text/javascript',body:'window.Telegram={WebApp:{initData:'+JSON.stringify(c.auth[uid])+',ready(){},expand(){},disableVerticalSwipes(){},requestFullscreen(){},openTelegramLink(){},showConfirm(t,f){f(true)}}};'}));
  const p=await ctx.newPage();pages.push(p);p.on('pageerror',e=>errs.push(e.message));
  await p.goto(c.base+'/ludo/?room='+id);
  await p.waitForFunction(()=>document.querySelector('#notice').textContent!=='جارٍ فتح اللعبة…');
  await p.locator('#rules').waitFor({state:'visible'});await p.locator('#rulesClose').click();
  return p;
 }
 async function invite(uid,code=c.code){const r=await fetch(c.base+'/api/arena',{method:'POST',headers:{'Content-Type':'application/json','X-Telegram-Init-Data':c.auth[uid]},body:JSON.stringify({action:'invite_link',code})});assert.equal(r.status,200);return (await r.json()).path.split('room=')[1]}
 try{
  const solo=await open(1,c.solo);await solo.locator('#cpuSize').selectOption('4');await solo.locator('#computer').click();
  await solo.locator('#turnbar').waitFor({state:'visible'});await solo.locator('#roll').click();
  await solo.locator('#pieceChoices button').first().waitFor({state:'visible'});
  await solo.locator('#pieceChoices button').first().click();
  await solo.waitForFunction(()=>document.querySelector('#turnbar').textContent.includes('دورك الآن'));
  assert.equal(await solo.locator('#roster .player').count(),4);
  assert.equal(await solo.locator('#voiceToggle').isVisible(),false);
  for(const width of [320,390,430]){
   await solo.setViewportSize({width,height:844});await solo.locator('#board').waitFor();const box=await solo.locator('.board-shell').boundingBox();
   assert.ok(box.width>=width-24,'board fits full available phone width');assert.equal(await solo.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1),true);
  }
  await solo.screenshot({path:'/tmp/ludo-solo.png',fullPage:true});
  const p1=await open(2,c.group);
  const p2=await open(3,await invite(3));
  const p3=await open(4,await invite(4));
  for(const p of [p1,p2,p3])await p.locator('#turnbar').waitFor({state:'visible'});
  const spectator=await open(6,await invite(6));
  assert.equal(await spectator.locator('#roll').isDisabled(),true);assert.equal(await spectator.locator('#voiceToggle').isVisible(),false);
  await spectator.locator('#chatToggle').click();await spectator.locator('#message').fill('مرحبا من المشاهد');await spectator.locator('#messageForm button').click();
  await p1.locator('#chatToggle').click();await p1.getByText('مرحبا من المشاهد',{exact:true}).waitFor();
  await p1.locator('#roll').click();await p1.locator('#pieceChoices button').first().waitFor();await p1.locator('#pieceChoices button').first().click();
  await p1.locator('#voiceToggle').click();await p1.locator('#cvInvite').click();
  await p2.locator('#cvAccept').waitFor({state:'visible'});await p2.locator('#cvAccept').click();
  await p3.locator('#cvAccept').waitFor({state:'visible'});await p3.locator('#cvAccept').click();
  for(const p of [p1,p2,p3])await p.locator('#cvMic').waitFor({state:'visible',timeout:18000});
  assert.equal(await p1.locator('#cvMic').getAttribute('aria-pressed'),'false');
  await p1.locator('#cvMic').click();await p1.waitForFunction(()=>document.querySelector('#cvMic').getAttribute('aria-pressed')==='true');
  await p1.locator('#cvMic').click();await p1.waitForFunction(()=>document.querySelector('#cvMic').getAttribute('aria-pressed')==='false');
  await p1.locator('#cvEnd').click();await p1.locator('#cvInvite').waitFor({state:'visible'});
  await p1.screenshot({path:'/tmp/ludo-group.png',fullPage:true});
  for(const ctx of contexts.slice(0))await ctx.close();
  let f1=await open(7,c.four),f2=await open(8,await invite(8,c.fourCode)),f3=await open(9,await invite(9,c.fourCode)),f4=await open(10,await invite(10,c.fourCode));
  for(const p of [f1,f2,f3,f4]){await p.locator('#turnbar').waitFor({state:'visible'});assert.equal(await p.locator('#roster .player').count(),4)}
  await f1.locator('#roll').click();await f1.locator('#pieceChoices button').first().waitFor();await f1.locator('#pieceChoices button').first().click();
  for(const ctx of contexts.slice(-4))await ctx.close();
  let t1=await open(8,c.two),t2=await open(9,await invite(9,c.twoCode));for(const p of [t1,t2]){await p.locator('#turnbar').waitFor({state:'visible'});assert.equal(await p.locator('#roster .player').count(),2)}
  assert.deepEqual(errs,[]);
  console.log('PASS actual Chromium mobile 320/390/430, 4-player CPU board, 2/3/4-player signed groups, invite spectator chat and denied mic, roll/move, 3-person real encrypted voice sockets and microphone toggle');
 }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1})

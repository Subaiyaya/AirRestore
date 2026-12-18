// Use an isolated desktop server and output directory. Remote tracks are synthetic.
const {chromium}=require('playwright');
const assert=require('node:assert/strict');
const path=require('node:path');
(async()=>{
 const browser=await chromium.launch({channel:'msedge',headless:true,args:['--mute-audio']});
 try{
  const page=await browser.newPage({locale:'zh-TW',viewport:{width:390,height:844}});
  const errors=[];
  page.on('pageerror',e=>errors.push(e.message));
  await page.goto(process.argv[2]||'http://127.0.0.1:8765');
  // Exercise the optional legacy suffix; the default is covered by replay_ui.js.
  await page.evaluate(()=>document.querySelector('#suffix').click());
  const fixture=path.resolve(__dirname,'../docs/assets/demo_audio/reference.wav');
  const items=page.locator('#songs .song');
  const states=()=>items.evaluateAll(rows=>rows.map(r=>r.dataset.state));
  let calls=0, release;
  const gate=()=>new Promise(r=>release=r);
  let waiting=gate();
  await page.route('**/link/list',route=>route.fulfill({json:{items:[
   {name:'first',link:'https://example.org/one'},{name:'last',link:'https://example.org/two'}
  ]}}));
  await page.route('**/link',async route=>{
   calls++;
   if(calls===1||calls===4)await waiting;
   if(calls===1)return route.fulfill({body:'{"error":"network"}\n'});
   if(calls===4)return route.abort();
   const response=await page.request.post(new URL('/quick',page.url()).href,{
    headers:{'Content-Type':'application/octet-stream','X-Extension':'wav','X-Settings':route.request().headers()['x-settings']},
    data:require('node:fs').readFileSync(fixture)
   });
   await route.fulfill({response})
  });
  await page.fill('#link','https://example.org/playlist?list=demo');
  await page.click('#openLink');
  await page.waitForFunction(()=>document.querySelectorAll('.song').length===2);
  await page.locator('[data-action=up]').last().click();
  assert.match(await items.first().textContent(),/last/);
  assert.match(await page.textContent('#playlistInfo'),/可能略過不可用項目/);
  assert.match(await page.textContent('[data-t=firstTools]'),/86 MB/);
  await page.setInputFiles('#files',fixture);
  assert.deepEqual(await states(),['waiting','waiting','waiting']);
  assert.equal(calls,0);
  await page.click('#begin');
  await page.waitForSelector('[data-state=download]');
  await page.setInputFiles('#files',fixture);
  assert.equal(await items.count(),4);
  await page.click('#pause');
  release();
  await page.waitForSelector('[data-state=failed]');
  assert.deepEqual(await states(),['failed','waiting','waiting','waiting']);
  await page.click('#begin');
  await page.waitForFunction(()=>document.querySelectorAll('[data-state=complete]').length===3);
  assert.equal(await page.locator('[data-action=open]').count(),2);
  assert.equal(await page.locator('#list a').nth(1).getAttribute('download'),'reference_AirRestore.mp3');
  assert.equal(await page.getAttribute('#save','download'),'reference_AirRestore (2).mp3');
  assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
  await page.click('[data-action=retry]');
  await page.waitForFunction(()=>document.querySelectorAll('[data-state=complete]').length===4);
  assert.equal(calls,3);
  await page.click('#clear');
  waiting=gate();
  await page.fill('#link','https://example.org/one https://example.org/two');
  await page.click('#openLink');
  await page.click('#begin');
  await page.waitForSelector('[data-state=download]');
  await page.click('#cancel');
  release();
  await page.waitForSelector('[data-state=cancelled]');
  assert.deepEqual(await states(),['cancelled','waiting']);
  await page.locator('[data-action=remove]').last().click();
  assert.equal(await items.count(),1);
  await page.click('#clear');
  assert.equal(await items.count(),0);
  assert.deepEqual(errors,[]);
  console.log('Queue OK');
 }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1});

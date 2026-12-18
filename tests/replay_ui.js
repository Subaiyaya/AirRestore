// Run against a fresh, isolated output directory.
const {chromium}=require('playwright');
const assert=require('node:assert/strict');
const path=require('node:path');
const fs=require('node:fs');
(async()=>{
 const profile=fs.mkdtempSync(path.join(require('node:os').tmpdir(),'airrestore-replay-'));
 const base=process.argv[2]||'http://127.0.0.1:8765';
 const errors=[];
 let context,calls=0,release;
 const gate=new Promise(resolve=>release=resolve);
 async function launch(){
  context=await chromium.launchPersistentContext(profile,{channel:'msedge',headless:true,
   args:['--mute-audio'],locale:'zh-TW',viewport:{width:390,height:844}});
  const page=context.pages()[0]||await context.newPage();
  page.on('pageerror',e=>errors.push(e.message));
  await context.route('**/link/file',async route=>{
   if(++calls===3)await gate;
   await route.continue()
  });
  return page
 }
 try{
  let page=await launch();
  await page.goto(base);
  assert.equal(await page.isChecked('#firstSuffix'),false);
  await page.selectOption('#firstFmt','wav24');
  const fixture=(name,source)=>({name,mimeType:'audio/wav',
   buffer:fs.readFileSync(path.join(__dirname,'../docs/assets/demo_audio',source+'.wav'))});
  await page.setInputFiles('#files',[fixture('夕暮れ🌅.wav','before'),fixture('海.wav','reference'),fixture('空.wav','before')]);
  await page.click('#begin');
  const ready=()=>page.waitForFunction(()=>buffers&&!document.getElementById('play').disabled);
  const select=async i=>{await page.locator('.song span').nth(i).click();await ready()};
  const fingerprint=()=>page.evaluate(async()=>({
   name:document.querySelector('#save').download,
   spectra:[...document.querySelectorAll('#chart path')].map(p=>p.getAttribute('d')),
   samples:await Promise.all(buffers.map(async b=>Array.from(new Uint8Array(
    await crypto.subtle.digest('SHA-256',b.getChannelData(0))))))}));
  await page.waitForFunction(()=>queue[1]?.state==='complete'&&active===queue[2],null,{timeout:180000});
  await select(0);await page.click('#expand');
  const a=await fingerprint();
  for(const [lang,label,hint] of [['zh','輸出已存到','瀏覽器設定檔'],['ja','出力の保存先','ブラウザープロファイル'],['en','Output saved to','browser profile']]){
   await page.selectOption('#lang',lang);
   assert.ok((await page.textContent('#saved')).startsWith(label+' '));
   assert.ok((await page.textContent('[data-t=historyHint]')).includes(hint));
   assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
  }
  await page.selectOption('#lang','zh');
  assert.equal(a.name,'夕暮れ🌅.wav');
  assert.equal(a.spectra.length,2);
  assert.notDeepEqual(a.samples[0],a.samples[1]);
  await page.click('#play');await page.click('#before');
  await page.waitForFunction(()=>nodes.length===2&&selected===0);
  await select(1);
  assert.equal(await page.evaluate(()=>nodes.length),0);
  const b=await fingerprint();
  assert.equal(b.name,'海.wav');
  for(let i=0;i<2;i++){
   assert.notDeepEqual(a.samples[i],b.samples[i]);
   assert.notEqual(a.spectra[i],b.spectra[i]);
  }
  release();
  await page.waitForFunction(()=>!running&&queue[2].state==='complete');
  assert.deepEqual(await fingerprint(),b);
  await page.evaluate(()=>{for(const i of [0,1,0])document.querySelectorAll('.song span')[i].click()});
  await ready();assert.deepEqual(await fingerprint(),a);
  await context.close();page=await launch();await page.goto(base);
  await page.waitForFunction(()=>queue.length===3);
  await select(1);await page.click('#expand');
  assert.deepEqual(await fingerprint(),b);
  await select(0);assert.deepEqual(await fingerprint(),a);
  assert.equal(calls,3);
  await page.locator('[data-action=remove]').first().click();
  assert.equal(await page.evaluate(()=>buffers===null&&nodes.length===0),true);
  await page.reload();await page.waitForFunction(()=>queue.length===2);
  await page.click('#clear');await page.reload();await page.evaluate(()=>restored);
  assert.equal(await page.locator('.song').count(),0);
  assert.deepEqual(errors,[]);
  console.log('Replay OK');
 }finally{
  await context?.close();
  fs.rmSync(profile,{recursive:true,force:true,maxRetries:5})
 }
})().catch(e=>{console.error(e);process.exitCode=1});

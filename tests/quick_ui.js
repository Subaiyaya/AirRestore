// Run against an isolated test server: node tests/quick_ui.js http://127.0.0.1:8765
const {chromium}=require('playwright');
const assert=require('node:assert/strict');
const path=require('node:path');
(async()=>{
 const browser=await chromium.launch({channel:'msedge',headless:true,args:['--mute-audio']});
 try {
 const page=await browser.newPage({locale:'ja-JP',viewport:{width:1280,height:800}});
 // The test clock runs on a silent Web Audio sink even without an OS audio device.
 await page.addInitScript(()=>{window.AudioContext=class extends AudioContext{
   constructor(){super({sinkId:{type:'none'}})}
 }});
 const errors=[];
 page.on('pageerror',e=>{errors.push(e.message);console.error(e.message)});
 const base=process.argv[2]||'http://127.0.0.1:8765';
 await page.goto(base);
  // Exercise the optional legacy suffix; the default is covered by replay_ui.js.
  await page.evaluate(()=>document.querySelector('#suffix').click());
 assert.equal(await page.inputValue('#lang'),'ja');
 const pub=await page.evaluate(()=>document.documentElement.dataset.public==='1');
 if(pub)assert.equal((await page.request.get(base+'/api/status')).status(),404);
 else assert.equal((await page.request.post(base+'/api/analyze',{headers:{Origin:'https://example.org'},data:{path:'unused'}})).status(),403);
 await page.selectOption('#lang','zh');
 const folder=path.resolve(__dirname,'../docs/assets/demo_audio');
 const exportDir=process.env.AIRRESTORE_TEST_OUT;
 if(exportDir)await page.screenshot({path:path.join(exportDir,'idle.png')});
 assert.equal(await page.inputValue('#firstFmt'),'mp3');
 await page.selectOption('#firstFmt','wav24');
 assert.equal(await page.inputValue('#fmt'),'wav24');
 await page.setInputFiles('#files',path.join(folder,'before.wav'));
 if(!pub){assert.ok(await page.isHidden('#busy'));await page.click('#begin')}
 await page.waitForFunction(()=>!document.getElementById('done').hidden || document.getElementById('err').textContent.length>0,null,{timeout:360000});
 assert.equal(await page.textContent('#err'),'');
 assert.match(await page.textContent('#diagnosis'),/15.0/);
 const result=await page.evaluate(()=>({cut:meta.cutoff_hz,peak:meta.true_peak_dbtp,lag:meta.delay_samples,samples:meta.output_samples}));
 assert.equal(result.samples,352800);assert.equal(result.lag,0);
 await page.click('#play');await page.waitForFunction(()=>Number(document.getElementById('seek').value)>.15);
 const before=await page.inputValue('#seek');
 await page.click('#before');await page.click('#after');
 await page.waitForFunction(t=>Number(document.getElementById('seek').value)>t+.05,Number(before));
 assert.equal(await page.evaluate(()=>nodes.length),2);
 await page.click('#play');await page.click('#expand');
 if(exportDir)await page.screenshot({path:path.join(exportDir,'desktop.png'),fullPage:true});
 await page.click('#chart',{position:{x:200,y:120}});
 assert.equal(await page.isChecked('#auto'),false);
 await page.check('#auto');
 await page.selectOption('#lang','en');
 await page.setViewportSize({width:390,height:844});
 assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
 if(exportDir)await page.screenshot({path:path.join(exportDir,'advanced.png'),fullPage:true});
 const d=page.waitForEvent('download');await page.click('#save');const down=await d;
 assert.equal(down.suggestedFilename(),'before_AirRestore.wav');
 if(exportDir)await down.saveAs(path.join(exportDir,'result.wav'));
 await page.click('#again');
 await page.setInputFiles('#files',path.join(folder,'reference.wav'));
 if(!pub)await page.click('#begin');
 await page.waitForSelector('#done:not([hidden])',{timeout:60000});
 assert.match(await page.textContent('#diagnosis'),/No repair/);
 if(!pub){
  await page.click('#again');
  await page.click('#clear');
  const dt=await page.evaluateHandle(()=>new DataTransfer());
  const data=require('node:fs').readFileSync(path.join(folder,'reference.wav')).toString('base64');
  await page.evaluate(([d,b64])=>{
   const b=Uint8Array.from(atob(b64),x=>x.charCodeAt(0));
   for(const f of ['a.wav','b.wav'])d.items.add(new File([b],f,{type:'audio/wav'}))
  },[dt,data]);
  await page.dispatchEvent('#drop','drop',{dataTransfer:dt});
  assert.equal(await page.locator('#songs .song').count(),2);
  await page.click('#begin');
  await page.waitForFunction(()=>document.querySelectorAll('#list a').length===2);
  assert.deepEqual(await page.locator('#list a').evaluateAll(links=>links.map(l=>l.download)),['a_AirRestore.wav','b_AirRestore.wav']);
 }
 assert.deepEqual(errors,[]);
 console.log(JSON.stringify({pub,result,errors,download:down.suggestedFilename(),bypass:true}));
 }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1});


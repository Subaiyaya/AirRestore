// Exercise a real WAV write failure. The retry must produce decodable audio.
const {chromium} = require('playwright');
const assert = require('node:assert/strict');
const path = require('node:path');
const os = require('node:os');
const fs = require('node:fs');

(async()=>{
  const folder=fs.mkdtempSync(path.join(os.tmpdir(),'airrestore-retry-'));
  const browser=await chromium.launch({channel:'msedge',headless:true,args:['--mute-audio']});
  try{
    const page=await browser.newPage();
    const errors=[], states=[];
    page.on('pageerror',e=>errors.push(e.message));
    page.on('response',async r=>{
      if(/\/api\/job\/[^/]+$/.test(r.url()) && r.ok()) states.push((await r.json()).state);
    });
    await page.goto(new URL('/classic',process.argv[2]).href);
    const source=path.resolve(process.argv[3]||'docs/assets/demo_audio/reference.wav');
    const out=path.join(folder,'blocked.wav');
    fs.mkdirSync(out);
    await page.fill('#inPath',source);
    await page.fill('#outPath',out);
    await page.check('input[value=local]');
    await page.click('#btnRender');
    await page.waitForFunction(()=>document.querySelector('#renderMsg').textContent.includes('失敗'),null,{timeout:180000});
    const message=await page.textContent('#renderMsg');
    assert.match(message,/blocked\.wav/);
    assert.equal(await page.isEnabled('#btnRender'),true);
    assert.equal(await page.isDisabled('#btnCancel'),true);
    assert.equal(states.at(-1),'error');
    const count=states.length;
    await page.waitForTimeout(1900);
    assert.equal(states.length,count,'terminal job was polled again');
    fs.rmdirSync(out);
    await page.click('#btnRender');
    await page.waitForFunction(()=>document.querySelector('#renderMsg').textContent.includes('完成'),null,{timeout:180000});
    const frames=await page.evaluate(async b64=>{
      const context=new OfflineAudioContext(2,1,44100);
      return (await context.decodeAudioData(Uint8Array.from(atob(b64),c=>c.charCodeAt(0)).buffer)).length;
    },fs.readFileSync(out).toString('base64'));
    assert.equal(frames,352800);
    assert.equal(states.at(-1),'done');
    assert.deepEqual(errors,[]);
    console.log(JSON.stringify({file:path.basename(source),states,frames,errors}));
  }finally{
    await browser.close();
    fs.rmSync(folder,{recursive:true,force:true});
  }
})().catch(e=>{console.error(e);process.exitCode=1});

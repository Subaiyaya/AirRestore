// Run after tools/demo.py --input-only with an isolated local or trial server.
// The media response is synthetic. No live site, clipboard, or audio output is used.
const {chromium} = require('playwright');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');

(async () => {
  const browser = await chromium.launch({channel:'msedge', headless:true, args:['--mute-audio']});
  try {
    const page = await browser.newPage({locale:'zh-TW', viewport:{width:390, height:844}});
    await page.addInitScript(() => {
      window.AudioContext = class extends AudioContext {
        constructor() { super({sinkId:{type:'none'}}); }
      };
    });
    const errors = [];
    page.on('pageerror', e => errors.push(e.message));
    const base = process.argv[2] || 'http://127.0.0.1:8765';
    await page.goto(base);
  // Exercise the optional legacy suffix; the default is covered by replay_ui.js.
  await page.evaluate(()=>document.querySelector('#suffix').click());
    const pub = await page.evaluate(() => document.documentElement.dataset.public === '1');
    for (const selector of ['#link','#openLink','#folder','#update'])
      assert.equal(await page.isVisible(selector), !pub);
    if (pub) {
      for (const route of ['/link','/link/folder','/link/update']) {
        const response = await page.request.post(base+route, {
          headers:{Origin:base,'Content-Type':'application/octet-stream'}, data:'https://example.org/song'
        });
        assert.equal(response.status(),404);
      }
      console.log('Trial: link routes and controls unavailable');
      return;
    }
    for (const lang of ['en','ja','zh']) {
      await page.selectOption('#lang',lang);
      assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
    }
    await page.route('**/link/update', route => route.fulfill({json:{version:'2026.12.12'}}));
    await page.click('#update');
    await page.waitForFunction(() => document.querySelector('#toolsInfo').textContent.includes('2026.12.12'));
    const file = fs.readFileSync(path.resolve(__dirname,'../docs/assets/demo_audio/reference.wav'));
    let calls = 0;
    await page.route('**/link', async route => {
      assert.equal(route.request().postData(),'https://example.org/song');
      if (++calls === 1) return route.fulfill({body:'{"error":"login"}\n'});
      const res = await page.request.post(base+'/quick', {
        headers:{'Content-Type':'application/octet-stream','X-Extension':'wav'},data:file
      });
      assert.equal(res.status(),200);
      const raw = await res.body();
      let at = 0, info;
      do {
        const next = raw.indexOf(10, at);
        assert.ok(next > at);
        info = JSON.parse(raw.subarray(at,next).toString());
        at = next+1;
        assert.ok(!info.error);
      } while (!info.done);
      assert.ok(info.bypassed);
      info.saved = 'AirRestore-test';
      const header = '{"stage":"download","bytes":100}\n'+JSON.stringify(info)+'\n';
      await route.fulfill({contentType:'application/octet-stream',
                           body:Buffer.concat([Buffer.from(header),raw.subarray(at)])});
    });
    await page.fill('#link','https://example.org/song');
    await page.locator('#link').evaluate(el => el.dispatchEvent(
      new InputEvent('input',{inputType:'insertFromPaste'})));
    assert.equal(calls,0);
    await page.click('#begin');
    await page.waitForFunction(() => document.querySelector('#err').textContent.length > 0);
    assert.match(await page.textContent('#err'),/登入/);
    assert.equal(await page.textContent('[data-action=retry]'),'重試');
    await page.click('[data-action=retry]');
    await page.waitForSelector('#done:not([hidden])');
    assert.match(await page.textContent('#saved'),/AirRestore-test/);
    assert.match(await page.textContent('#saved'),/^原音與輸出已存到 /);
    assert.ok(await page.isVisible('#play'));
    assert.ok(await page.isVisible('#save'));
    await page.click('#play');
    await page.waitForFunction(() => +document.getElementById('seek').value > .1);
    await page.click('#before');
    await page.click('#after');
    await page.click('#play');
    const download = page.waitForEvent('download');
    await page.click('#save');
    assert.equal((await download).suggestedFilename(),'example.org_AirRestore.wav');
    await page.click('#expand');
    const apply = page.waitForResponse(r => r.url() === base+'/quick');
    await page.click('#apply');
    assert.ok((await apply).ok());
    await page.waitForSelector('#done:not([hidden])');
    assert.equal(calls,2);
    assert.deepEqual(errors,[]);
    console.log('Desktop: paste, retry, bypass A/B, WAV, apply without another download');
  } finally {
    await browser.close();
  }
})().catch(e => { console.error(e); process.exitCode=1; });

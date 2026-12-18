// Headless UI test: paste path -> analyze -> preview (A/B) -> render (local GPU).
// Run with Playwright installed: node tests/ui_test.js [url] [input] [backend]
const { chromium } = require('playwright');
const path = require('path');
const fs = require('fs');
const assert = require('node:assert/strict');
const os = require('node:os');

const URL = process.argv[2] || 'http://127.0.0.1:8766/';
const INPUT = process.argv[3] || path.resolve(__dirname, 'ref_aac128.m4a');
const BACKEND = process.argv[4] || 'local';
const SHOTS = process.env.AIRRESTORE_TEST_OUT || fs.mkdtempSync(path.join(os.tmpdir(), 'airrestore-test-'));
const OUTWAV = path.resolve(SHOTS, `ui_render_${BACKEND}.wav`);
const PFX = BACKEND === 'local' ? '' : BACKEND + '_';
fs.mkdirSync(SHOTS, { recursive: true });

(async () => {
  const browser = await chromium.launch({ channel: 'msedge', headless: true, args: ['--mute-audio'] });
  const page = await browser.newPage({ viewport: { width: 1400, height: 1050 } });
  const errors = [];
  page.on('pageerror', e => errors.push('pageerror: ' + e.message));
  page.on('console', m => { if (m.type() === 'error') errors.push('console: ' + m.text()); });
  const log = {};
  const t0 = Date.now();
  await page.goto(new globalThis.URL("/classic", URL).href);
  await page.fill('#inPath', INPUT);
  await page.fill('#outPath', OUTWAV);
  await page.click('#btnAnalyze');
  await page.waitForFunction(() => document.querySelector('#kCut').textContent !== '—', null, { timeout: 120000 });
  log.analyze = { cutoff: await page.textContent('#kCut'), crossover: await page.textContent('#kXo'), info: await page.textContent('#kInfo') };
  await page.screenshot({ path: path.join(SHOTS, PFX + '1_analyze.png'), fullPage: true });

  await page.click('#btnPreview');
  await page.waitForFunction(() => /起/.test(document.querySelector('#pvInfo').textContent) || /失敗/.test(document.querySelector('#pvInfo').textContent), null, { timeout: 300000 });
  log.preview = await page.textContent('#pvInfo');
  assert.match(log.preview, /起/);
  assert.doesNotMatch(log.preview, /失敗|取消/);
  for (const k of ['dry', 'res', 'out']) {
    await page.click(`.ab button[data-k=${k}]`);
    await page.waitForTimeout(400);
  }
  log.audio = await page.evaluate(() => ['aDry', 'aOut', 'aRes'].map(id => {
    const a = document.getElementById(id); return { id, duration: a.duration, readyState: a.readyState, error: a.error && a.error.code };
  }));
  await page.click('#btnStop');
  await page.screenshot({ path: path.join(SHOTS, PFX + '2_preview.png'), fullPage: true });

  await page.check(`input[name=backend][value=${BACKEND}]`);
  assert.ok(!fs.existsSync(OUTWAV), 'Choose a fresh output directory');
  await page.click('#btnRender');
  await page.waitForTimeout(1500);
  await page.screenshot({ path: path.join(SHOTS, PFX + '3_rendering.png'), fullPage: true });
  await page.waitForFunction(() => /完成|失敗|取消/.test(document.querySelector('#renderMsg').textContent), null, { timeout: 1800000 });
  log.render = { msg: await page.textContent('#renderMsg'), results: await page.textContent('#results') };
  await page.screenshot({ path: path.join(SHOTS, PFX + '4_done.png'), fullPage: true });
  assert.match(log.render.msg, /^完成/);
  assert.ok(fs.statSync(OUTWAV).size > 44);
  const decoded = await page.evaluate(async wav=>{
    const ctx = new OfflineAudioContext(2,1,44100);
    return (await ctx.decodeAudioData(Uint8Array.from(atob(wav),c=>c.charCodeAt(0)).buffer)).duration;
  },fs.readFileSync(OUTWAV).toString('base64'));
  assert.ok(decoded>0);
  log.duration=decoded;
  log.errors = errors;
  log.seconds = (Date.now() - t0) / 1000;
  console.log(JSON.stringify(log, null, 1));
  await browser.close();
  process.exit(errors.length ? 2 : 0);
})().catch(e => { console.error('FAIL', e); process.exit(1); });

// E13 控制規格:點位表接線極性欄位(contact / active / fail_state / safety)在 Web UI 的預覽與 VAR 宣告。
// 先啟動 `python -m plc_st serve --port 8765`,再執行:NODE_PATH=$(npm root -g) node tests/ui_e13.js [截圖資料夾]
const { chromium } = require('playwright');
const fs = require('fs');
const path = require('path');
const { execFileSync } = require('child_process');
const S = path.resolve(process.argv[2] || 'docs/screenshots/e13') + '/';
fs.mkdirSync(S, { recursive: true });
const URL0 = process.env.PLC_URL || 'http://127.0.0.1:8765/';
const TAGS = execFileSync('python', ['-m', 'plc_st', 'spec', 'tags', 'examples/spec/water_tank.spec.json']).toString();

(async () => {
  const b = await chromium.launch();
  const ctx = await b.newContext({ viewport: { width: 1440, height: 900 }, deviceScaleFactor: 2 });
  const pg = await ctx.newPage();
  const errs = []; pg.on('pageerror', e => errs.push(String(e)));
  const res = []; const ok = (n, c, d = '') => { res.push({ name: n, pass: !!c, detail: d }); console.log((c ? 'PASS ' : 'FAIL ') + n + (d ? '  [' + d + ']' : '')); };
  const shot = async f => { await pg.evaluate(() => { document.getElementById('toasts').innerHTML = ''; }); await pg.waitForTimeout(150); await pg.screenshot({ path: S + f }); };
  const ready = () => pg.waitForFunction("document.querySelectorAll('#profile option').length>3");
  await pg.goto(URL0); await ready();
  await pg.evaluate(() => { try { localStorage.clear(); } catch (e) {} });
  await pg.reload(); await ready();
  await pg.click('#nav button[data-t=gen]');

  await pg.fill('#tags', TAGS);
  await pg.waitForFunction("document.getElementById('tagpv').textContent.includes('可轉成 VAR 宣告')", null, { timeout: 5000 });
  const pv = await pg.innerText('#tagpv');
  ok('E13UI-1 規格轉出的點位表(含 contact / active / fail_state / safety 欄)預覽 0 錯誤', !pv.includes('處錯誤') && pv.includes('estop_ok'), pv.replace(/\n/g, ' ').slice(0, 160));
  await pg.click('button:has-text("點位表 → VAR 宣告")');
  await pg.waitForFunction("document.getElementById('code').value.includes('estop_ok')", null, { timeout: 5000 });
  const code = await pg.inputValue('#code');
  ok('E13UI-2 VAR 宣告註解帶接線極性 [NC; TRUE=…; 斷線=FALSE; 安全=hardwired]', code.includes('[NC; TRUE=急停未按下(迴路正常); 斷線=FALSE; 安全=hardwired]'), code.split('\n')[3]);
  await pg.evaluate(() => document.getElementById('tags').scrollIntoView({ block: 'start' }));
  await shot('01_tags_polarity_var.png');

  await pg.fill('#tags', TAGS.replace(',NC,急停未按下', ',N/C,急停未按下'));
  await pg.waitForFunction("document.getElementById('tagpv').textContent.includes('處錯誤')", null, { timeout: 5000 });
  const pv2 = await pg.innerText('#tagpv');
  ok('E13UI-3 contact 寫錯(N/C)→ 預覽標示錯誤「應為 NO / NC」', pv2.includes('✘ 1 處錯誤') && pv2.includes('應為 NO / NC'), pv2.replace(/\n/g, ' ').slice(0, 200));
  await pg.evaluate(() => document.getElementById('tagpv').scrollIntoView({ block: 'center' }));
  await shot('02_tags_polarity_error.png');

  ok('E13UI-4 沒有頁面錯誤', errs.length === 0, errs.join(' | '));
  await b.close();
  const pass = res.filter(r => r.pass).length;
  console.log(`\n${pass}/${res.length} PASS`);
  fs.writeFileSync(S + 'results.json', JSON.stringify(res, null, 1));
  process.exit(pass === res.length ? 0 : 1);
})();

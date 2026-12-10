// A2a UI 測試:常用標準函式(examples/stdlib_a2a.st:BYTE ROL 跑馬燈、BCD、FIND/MID/CONCAT、STRING(n)、MUX)。
// 先啟動 `python -m plc_st serve --port 8765`,再執行:NODE_PATH=$(npm root -g) node tests/ui_a2a.js [截圖資料夾]
const { chromium } = require('playwright');
const fs = require('fs');
const path = require('path');
const R = path.resolve(__dirname, '..') + '/';
const S = path.resolve(process.argv[2] || 'docs/screenshots/a2a') + '/';
const URL0 = process.env.PLC_URL || 'http://127.0.0.1:8765/';
fs.mkdirSync(S, { recursive: true });
(async () => {
  const b = await chromium.launch();
  const pg = await b.newPage({ viewport: { width: 1440, height: 900 }, deviceScaleFactor: 2 });
  const errs = []; pg.on('pageerror', e => errs.push(String(e)));
  const res = []; const ok = (n, c, d = '') => { res.push(!!c); console.log((c ? 'PASS ' : 'FAIL ') + n + (d ? '  [' + d + ']' : '')); };
  const T = async t => { await pg.click(`#nav button[data-t=${t}]`); };
  const shot = async f => { await pg.evaluate(() => { document.getElementById('toasts').innerHTML = ''; }); await pg.screenshot({ path: S + f }); };
  const src = fs.readFileSync(R + 'examples/stdlib_a2a.st', 'utf8');
  await pg.goto(URL0);
  await pg.waitForFunction("document.querySelectorAll('#profile option').length>3");
  await pg.evaluate(() => { try { localStorage.clear(); } catch (e) {} });

  // 1. 靜態檢查:新函式不再是 unknown function
  await pg.fill('#code', src);
  await pg.click('text=靜態檢查'); await pg.waitForFunction("document.getElementById('chkout').textContent.length>0");
  const chk = await pg.innerText('#chkout');
  ok('A2a-01 stdlib_a2a.st 靜態檢查無錯誤(MUX/FIND/MID/BCD/STRING(n) 皆認得)', !/error/i.test(chk) && !/unknown function/.test(chk), chk.replace(/\n/g, ' | ').slice(0, 120));
  await shot('01_editor_check.png');

  // 2. 檢查器:字串函式指派給 INT → 型別錯誤;過長字串字面值 → 警告
  const bad = src.replace("p := FIND(code, 'LOT=');", "p := MID(code, 2, 1);\n    lot := 'ABCDEFGHIJK';");
  await pg.fill('#code', bad);
  await pg.click('text=靜態檢查'); await pg.waitForFunction("/type mismatch/.test(document.getElementById('chkout').textContent)");
  const chk2 = await pg.innerText('#chkout');
  ok('A2a-02 MID 結果指派給 INT 報型別不符', /type mismatch: STRING assigned to INT/.test(chk2), chk2.replace(/\n/g, ' | ').slice(0, 200));
  ok('A2a-03 超過 STRING(8) 的字面值提出截斷警告', /longer than lot : STRING\(8\)/.test(chk2));
  await shot('02_check_type_and_length.png');

  // 3. 模擬:跑馬燈 BYTE 旋轉 16#80 → 16#01;BCD、MUX、字串結果
  await pg.fill('#code', src);
  await T('sim');
  await pg.click('#sim_step'); await pg.waitForSelector('#io .sw[aria-label=run]');
  // 面板在啟動回應時就建好(週期 0 的值);要等單步回應渲染(週期 1)才讀值,否則在較慢的 CI 上會讀到初值 0
  await pg.waitForFunction("document.getElementById('simclk').textContent.includes('週期 1 ')");
  const val = async n => pg.evaluate(n => { const r = [...document.querySelectorAll('#io .ior')].find(e => e.querySelector('.nm').textContent == n); if (!r) return null; const l = r.querySelector('.lamp'); return l ? (l.classList.contains('on') ? 'TRUE' : 'FALSE') : r.querySelector('.val').textContent; }, n);
  const stepOnce = async () => { const c = await pg.innerText('#simclk'); await pg.click('#sim_step'); await pg.waitForFunction(c => document.getElementById('simclk').textContent != c, c); };
  ok('A2a-04 BCD:thumb 16#0123 → seg = 246(BCD)', ['582', '16#246', '16#0246'].includes(await val('seg')), `seg=${await val('seg')}`);
  ok('A2a-05 MUX 配方 1 → speed = 900', (await val('speed')) === '900');
  ok('A2a-06 FIND/MID + STRING(8) 截斷 → lot = 26112900', /26112900/.test(await val('lot') || ''), `lot=${await val('lot')}`);
  ok('A2a-07 CONCAT 3 個以上引數', /LOT 26112900 \/ 900/.test(await val('label') || ''), `label=${await val('label')}`);
  await pg.click('#io .sw[aria-label=run]');
  const lampsSeen = [];
  for (let i = 0; i < 44; i++) { await stepOnce(); const v = await val('lamps'); if (lampsSeen[lampsSeen.length - 1] !== v) lampsSeen.push(v); }
  const nums = lampsSeen.map(v => v && v.startsWith('16#') ? parseInt(v.slice(3), 16) : Number(v));
  const i128 = nums.indexOf(128);
  ok('A2a-08 跑馬燈 BYTE ROL:16#80 之後回到 16#01(不會變成 256 / 0)', i128 >= 0 && nums[i128 + 1] === 1 && Math.max(...nums) <= 255, lampsSeen.join(','));
  await shot('03_sim_running_light.png');

  // 4. 匯出卡片:STRING(n) 依廠牌換算
  await T('exp');
  await pg.waitForSelector('#expcards .xcard[data-fmt=plcopen]'); await pg.waitForTimeout(900);
  const card = async f => pg.evaluate(f => { const c = document.querySelector(`#expcards .xcard[data-fmt=${f}]`); return { ok: c.classList.contains('ok'), text: c.innerText }; }, f);
  const cards = await Promise.all(['plcopen', 'scl', 'l5x', 'gxworks', 'sysmac'].map(card));
  ok('A2a-09 五種廠牌匯出卡片皆可匯出', cards.every(c => c.ok), cards.map(c => c.ok).join(','));
  await shot('04_export_cards.png');
  const btn = pg.locator('#expcards .xcard[data-fmt=scl] button', { hasText: '預覽' }); await btn.first().click();
  await pg.waitForSelector('#exppvbox:not([hidden])'); await pg.waitForTimeout(300);
  const pv = await pg.innerText('#exppv');
  ok('A2a-10 SCL 預覽:STRING(8) → String[8]', pv.includes('lot : String[8]'), pv.slice(0, 120));
  await shot('05_export_scl_preview.png');
  ok('A2a-11 全程無 JS 錯誤', errs.length === 0, errs.join(' | '));
  const n = res.filter(Boolean).length;
  console.log(`${n}/${res.length} PASS`);
  await b.close();
  process.exit(n === res.length ? 0 : 1);
})().catch(e => { console.error(e); process.exit(2); });

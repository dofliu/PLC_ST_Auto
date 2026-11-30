// A2b UI 測試:日期時間型別(examples/datetime_demo.st):檢查、I/O 面板 IEC 格式顯示、TOD# 強制值、情境 JSON、匯出卡片。
// 先啟動 `python -m plc_st serve --port 8765`,再執行:NODE_PATH=$(npm root -g) node tests/ui_a2b.js [截圖資料夾]
const { chromium } = require('playwright');
const fs = require('fs');
const path = require('path');
const R = path.resolve(__dirname, '..') + '/';
const S = path.resolve(process.argv[2] || 'docs/screenshots/a2b') + '/';
const URL0 = process.env.PLC_URL || 'http://127.0.0.1:8765/';
fs.mkdirSync(S, { recursive: true });
(async () => {
  const b = await chromium.launch();
  const pg = await b.newPage({ viewport: { width: 1440, height: 900 }, deviceScaleFactor: 2 });
  const errs = []; pg.on('pageerror', e => errs.push(String(e)));
  const res = []; const ok = (n, c, d = '') => { res.push(!!c); console.log((c ? 'PASS ' : 'FAIL ') + n + (d ? '  [' + d + ']' : '')); };
  const T = async t => { await pg.click(`#nav button[data-t=${t}]`); };
  const shot = async f => { await pg.evaluate(() => { document.getElementById('toasts').innerHTML = ''; }); await pg.screenshot({ path: S + f }); };
  const src = fs.readFileSync(R + 'examples/datetime_demo.st', 'utf8');
  const scn = fs.readFileSync(R + 'examples/datetime_demo.scenario.json', 'utf8');
  await pg.goto(URL0);
  await pg.waitForFunction("document.querySelectorAll('#profile option').length>3");
  await pg.evaluate(() => { try { localStorage.clear(); } catch (e) {} });

  // 1. 靜態檢查
  await pg.fill('#code', src);
  await pg.click('text=靜態檢查'); await pg.waitForFunction("document.getElementById('chkout').textContent.length>0");
  const chk = await pg.innerText('#chkout');
  ok('A2b-01 datetime_demo.st 靜態檢查無錯誤(TOD/DATE/DT/LTIME、CTU_DINT、LTON)', !/error/i.test(chk), chk.replace(/\n/g, ' | ').slice(0, 120));
  await shot('01_editor_check.png');

  // 2. 型別錯誤:TIME 指派給 TOD
  await pg.fill('#code', src.replace('now_tod := ADD_TOD_TIME(start_tod, T#1h30m);', 'now_tod := T#1h30m;'));
  await pg.click('text=靜態檢查'); await pg.waitForFunction("/type mismatch/.test(document.getElementById('chkout').textContent)");
  const chk2 = await pg.innerText('#chkout');
  ok('A2b-02 TIME 指派給 TOD 報型別不符', /type mismatch: TIME assigned to TOD/.test(chk2), chk2.replace(/\n/g, ' | ').slice(0, 160));
  await shot('02_check_mismatch.png');

  // 3. 模擬:I/O 面板以 IEC 格式顯示
  await pg.fill('#code', src);
  await T('sim');
  await pg.click('#sim_step'); await pg.waitForSelector('#io .ior');
  const val = async n => pg.evaluate(n => { const r = [...document.querySelectorAll('#io .ior')].find(e => e.querySelector('.nm').textContent == n); if (!r) return null; const l = r.querySelector('.lamp'); return l ? (l.classList.contains('on') ? 'TRUE' : 'FALSE') : r.querySelector('.val').textContent; }, n);
  ok('A2b-03 TOD 顯示為 TOD#09:30:00', (await val('now_tod')) === 'TOD#09:30:00', `now_tod=${await val('now_tod')}`);
  ok('A2b-04 DATE / DT 顯示為 D# / DT#', (await val('today')) === 'D#2026-11-30' && (await val('stamp')) === 'DT#2026-11-30-09:30:00', `${await val('today')} ${await val('stamp')}`);
  ok('A2b-05 TOD_TO_STRING 結果', /TOD#09:30:00/.test(await val('msg') || ''), `msg=${await val('msg')}`);
  ok('A2b-06 TIME / LTIME 仍顯示毫秒', (await val('elapsed')) === '5400000ms' && (await val('long_t')) === '1500ms', `${await val('elapsed')} ${await val('long_t')}`);
  await shot('03_sim_io_panel.png');

  // 4. 情境測試:期望值寫 TOD# / DT# / T#
  await T('test');
  await pg.click('#scnmode_j');
  await pg.fill('#scn', scn);
  await pg.click('#tstbtn'); await pg.waitForFunction("document.getElementById('tstout').textContent.length>0");
  const out = await pg.innerText('#tstout');
  ok('A2b-07 情境(期望值用 TOD#/DT#/T# 常數)全部通過', out.trim().startsWith('PASS'), out.slice(0, 160));
  await pg.click('#scnmode_t'); await pg.waitForTimeout(300);
  await shot('04_scenario_pass.png');
  await pg.click('#scnmode_j');
  await pg.fill('#scn', scn.replace('"now_tod": "TOD#09:30:00"', '"now_tod": "TOD#09:31:00"'));
  await pg.click('#tstbtn'); await pg.waitForFunction("document.getElementById('tstout').textContent.includes('FAIL')");
  ok('A2b-08 錯誤的 TOD 期望值被偵測(FAIL)', (await pg.innerText('#tstout')).includes('now_tod'), (await pg.innerText('#tstout')).slice(0, 160));
  await pg.click('#scnmode_t'); await pg.waitForTimeout(300);
  await shot('05_scenario_fail.png');

  // 5. 匯出卡片:PLCopen / SCL 可匯出;L5X / GX Works3 / Sysmac(LTIME)拒絕並說明
  await T('exp');
  await pg.waitForSelector('#expcards .xcard[data-fmt=plcopen]'); await pg.waitForTimeout(900);
  const card = async f => pg.evaluate(f => { const c = document.querySelector(`#expcards .xcard[data-fmt=${f}]`); return { ok: c.classList.contains('ok'), text: c.innerText }; }, f);
  const [po, scl, l5x, gx, sy] = await Promise.all(['plcopen', 'scl', 'l5x', 'gxworks', 'sysmac'].map(card));
  ok('A2b-09 PLCopen / SCL 可匯出', po.ok && scl.ok, `${po.ok},${scl.ok}`);
  ok('A2b-10 L5X / GX Works3 / Sysmac 拒絕並說明沒有對應型別', !l5x.ok && !gx.ok && !sy.ok && /型別 TOD/.test(l5x.text) && /型別 LTIME/.test(sy.text),
     [l5x, gx, sy].map(c => c.text.replace(/\n/g, ' ').slice(0, 60)).join(' | '));
  await shot('06_export_cards.png');
  ok('A2b-11 全程無 JS 錯誤', errs.length === 0, errs.join(' | '));
  const n = res.filter(Boolean).length;
  console.log(`${n}/${res.length} PASS`);
  await b.close();
  process.exit(n === res.length ? 0 : 1);
})().catch(e => { console.error(e); process.exit(2); });

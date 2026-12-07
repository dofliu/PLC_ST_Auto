// C3 UI 測試:題庫第 21–30 題在「測試」頁執行、錯誤解被抓到、TOD 題匯出卡片、f_edge 關鍵字警告。
// 先啟動 `python -m plc_st serve --port 8765`,再執行:NODE_PATH=$(npm root -g) node tests/ui_c3.js [截圖資料夾]
const { chromium } = require('playwright');
const fs = require('fs');
const path = require('path');
const R = path.resolve(__dirname, '..') + '/';
const S = path.resolve(process.argv[2] || 'docs/screenshots/c3') + '/';
const URL0 = process.env.PLC_URL || 'http://127.0.0.1:8765/';
const BM = R + 'plc_st/benchmark_tasks/';
fs.mkdirSync(S, { recursive: true });
(async () => {
  const b = await chromium.launch();
  const pg = await b.newPage({ viewport: { width: 1440, height: 900 }, deviceScaleFactor: 2 });
  const errs = []; pg.on('pageerror', e => errs.push(String(e)));
  const res = []; const ok = (n, c, d = '') => { res.push(!!c); console.log((c ? 'PASS ' : 'FAIL ') + n + (d ? '  [' + d + ']' : '')); };
  const T = async t => { await pg.click(`#nav button[data-t=${t}]`); };
  const shot = async f => { await pg.evaluate(() => { document.getElementById('toasts').innerHTML = ''; }); await pg.screenshot({ path: S + f }); };
  const rd = f => fs.readFileSync(BM + f, 'utf8');
  const runTest = async (code, scn) => {
    await pg.fill('#code', code);
    await T('test'); await pg.click('#scnmode_j'); await pg.fill('#scn', scn);
    await pg.click('#scnmode_t'); await pg.waitForTimeout(200);
    await pg.evaluate(() => { document.getElementById('tstout').textContent = ''; });
    await pg.click('#tstbtn'); await pg.waitForFunction("document.getElementById('tstout').textContent.length>0", null, { timeout: 60000 });
    return pg.innerText('#tstout');
  };
  const firstFail = async () => pg.evaluate(() => { const r = [...document.querySelectorAll('#scnbody tr.fail')][0]; if (r) r.scrollIntoView({ block: 'center' }); });
  await pg.goto(URL0);
  await pg.waitForFunction("document.querySelectorAll('#profile option').length>3");
  await pg.evaluate(() => { try { localStorage.clear(); } catch (e) {} });

  // 1. 新增 10 題參考解在 UI 的情境測試全部通過
  const slugs = ['21_sump_pump_alternation', '22_weight_grading', '23_stack_light', '24_two_speed_conveyor', '25_winder_tension',
    '26_ratio_dosing', '27_cip_sequence', '28_rotary_indexer', '29_lighting_tod', '30_runtime_meter'];
  const fails = [];
  for (const s of slugs) {
    const o = await runTest(rd(s + '/reference.st'), rd(s + '/scenario.json'));
    if (!o.trim().startsWith('PASS')) fails.push(s + ': ' + o.slice(0, 80));
  }
  ok('C3-01 BM-21–30 參考解在測試頁全部 PASS', fails.length === 0, fails.join(' | '));

  // 2. BM-29 照明(TOD 輸入、1 秒掃描、30 分鐘手動延長):通過且表格顯示 TOD 設定值與全域不變式
  await runTest(rd('29_lighting_tod/reference.st'), rd('29_lighting_tod/scenario.json'));
  const sets29 = await pg.evaluate(() => [...document.querySelectorAll('#scnbody input[data-k=set]')].map(i => i.value).join(' | '));
  const inv29 = await pg.evaluate(() => document.getElementById('scninv').textContent);
  ok('C3-02 BM-29 表格的設定欄顯示 TOD 值(TOD#18:00:00)', /rtc_tod='?TOD#18:00:00/.test(sets29), sets29.slice(0, 120));
  ok('C3-03 BM-29 顯示「全域不變式 2 條」', /全域不變式 2 條/.test(inv29), inv29);
  await pg.evaluate(() => { const r = [...document.querySelectorAll('#scnbody tr')].find(t => /18:00:00 主照明熄/.test(t.innerText)); if (r) r.scrollIntoView({ block: 'center' }); });
  await shot('01_bm29_tod_pass.png');
  // 使用者在表格中手打不加引號的 TOD 常數 → JSON 為字串、情境照常通過
  const inp = await pg.$('#scnbody input[data-i="1"][data-k="set"]');
  await inp.fill('rtc_tod=TOD#06:00:00'); await inp.dispatchEvent('change');
  await pg.click('#scnmode_j'); await pg.waitForTimeout(200);
  const j29 = JSON.parse(await pg.inputValue('#scn'));
  await pg.evaluate(() => { document.getElementById('tstout').textContent = ''; });
  await pg.click('#tstbtn'); await pg.waitForFunction("document.getElementById('tstout').textContent.length>0", null, { timeout: 60000 });
  const o29 = await pg.innerText('#tstout');
  ok('C3-03b 表格手打 rtc_tod=TOD#06:00:00 → JSON 字串且情境通過', j29.steps[1].set.rtc_tod === 'TOD#06:00:00' && /^PASS/.test(o29.trim()),
    JSON.stringify(j29.steps[1].set) + ' ' + o29.slice(0, 60));

  // 3. BM-27 CIP:溫度不足時計時歸零(應暫停)→「累計滿 5 秒」步驟失敗
  const ref27 = rd('27_cip_sequence/reference.st');
  const o3 = await runTest(ref27.replace('IF c_in THEN\n  c_total := c_acc + c_t.ET;\nELSE\n  c_acc := c_total;\nEND_IF;', 'c_total := c_t.ET;'),
    rd('27_cip_sequence/scenario.json'));
  ok('C3-04 BM-27 計時歸零的錯誤解 FAIL 於「累計滿 5 秒」', /FAIL/.test(o3) && /累計滿 5 秒/.test(o3), o3.replace(/\n/g, ' | ').slice(0, 200));
  await firstFail();
  await shot('02_bm27_timer_restart_fail.png');

  // 4. BM-28 分度台:不等夾緊到位就加工 → 不變式「鑽頭須夾緊到位」違反並標週期
  const ref28 = rd('28_rotary_indexer/reference.st');
  const o4 = await runTest(ref28.replace('    IF clamped THEN\n      state := 4;', '    IF TRUE THEN\n      state := 4;'),
    rd('28_rotary_indexer/scenario.json'));
  const cell = await pg.evaluate(() => [...document.querySelectorAll('#scnbody .ck.er')].map(e => e.textContent).find(t => /鑽頭須夾緊/.test(t)) || '');
  ok('C3-05 BM-28 未夾緊就加工被不變式抓到(⚠ … 違反 @第 n 週期)', /FAIL/.test(o4) && /⚠ 鑽頭須夾緊到位 違反 @第 \d+ 週期/.test(cell), cell || o4.slice(0, 160));
  await firstFail();
  await shot('03_bm28_drill_unclamped_fail.png');

  // 5. BM-24 二段速:沒有換速空檔 → 失敗
  const ref24 = rd('24_two_speed_conveyor/reference.st');
  const o5 = await runTest(ref24.replace('      IF high_sel AND low_t.Q THEN\n        state := 2;', '      IF high_sel AND low_t.Q THEN\n        state := 3;'),
    rd('24_two_speed_conveyor/scenario.json'));
  ok('C3-06 BM-24 無換速空檔的錯誤解 FAIL', /FAIL/.test(o5) && /換速空檔/.test(o5), o5.replace(/\n/g, ' | ').slice(0, 200));

  // 6. 匯出卡片:BM-29(TOD)PLCopen / SCL / Sysmac 可匯出;L5X / GX Works3 拒絕並說明 TOD 沒有對應
  await pg.fill('#code', rd('29_lighting_tod/reference.st'));
  await T('exp');
  await pg.waitForSelector('#expcards .xcard[data-fmt=plcopen]'); await pg.waitForTimeout(1200);
  const card = async f => pg.evaluate(f => { const c = document.querySelector(`#expcards .xcard[data-fmt=${f}]`); return { ok: c.classList.contains('ok'), text: c.innerText }; }, f);
  const [po, scl, l5x, gx, sy] = await Promise.all(['plcopen', 'scl', 'l5x', 'gxworks', 'sysmac'].map(card));
  ok('C3-07 BM-29 PLCopen / SCL / Sysmac 可匯出', po.ok && scl.ok && sy.ok, `${po.ok},${scl.ok},${sy.ok}`);
  ok('C3-08 BM-29 L5X / GX Works3 拒絕並說明型別 TOD', !l5x.ok && !gx.ok && /TOD/.test(l5x.text) && /TOD/.test(gx.text),
    [l5x, gx].map(c => c.text.replace(/\n/g, ' ').slice(0, 60)).join(' | '));
  await shot('04_bm29_export_cards.png');

  // 7. 靜態檢查:f_edge(IEC 邊緣偵測關鍵字)可攜性警告
  await pg.fill('#code', 'PROGRAM p\nVAR\n  f_edge : R_TRIG;\n  pulse : BOOL;\n  n : INT;\nEND_VAR\nf_edge(CLK := pulse);\nIF f_edge.Q THEN\n  n := n + 1;\nEND_IF;\nEND_PROGRAM\n');
  await T('sim');
  await pg.evaluate(() => { document.getElementById('chkout').textContent = ''; });
  await pg.click('text=靜態檢查'); await pg.waitForFunction("document.getElementById('chkout').textContent.length>0");
  const chk = await pg.innerText('#chkout');
  ok('C3-09 f_edge 顯示 IEC 邊緣偵測關鍵字警告並建議改名', /f_edge is an IEC 61131-3 keyword \(edge-detection qualifier\)/.test(chk) && /f_edge_trig/.test(chk),
    chk.replace(/\n/g, ' | ').slice(0, 200));
  ok('C3-10 只是警告、不是錯誤', !/^\s*error/im.test(chk), chk.slice(0, 120));
  await shot('05_f_edge_warning.png');
  ok('C3-11 全程無 JS 錯誤', errs.length === 0, errs.join(' | '));
  const n = res.filter(Boolean).length;
  console.log(`${n}/${res.length} PASS`);
  await b.close();
  process.exit(n === res.length ? 0 : 1);
})().catch(e => { console.error(e); process.exit(2); });

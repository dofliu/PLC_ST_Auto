// C2 UI 測試:題庫第 11–20 題在「測試」頁執行、錯誤解被抓到、可攜性警告(step / integral)在靜態檢查顯示。
// 先啟動 `python -m plc_st serve --port 8765`,再執行:NODE_PATH=$(npm root -g) node tests/ui_c2.js [截圖資料夾]
const { chromium } = require('playwright');
const fs = require('fs');
const path = require('path');
const R = path.resolve(__dirname, '..') + '/';
const S = path.resolve(process.argv[2] || 'docs/screenshots/c2') + '/';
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
    await pg.click('#tstbtn'); await pg.waitForFunction("document.getElementById('tstout').textContent.length>0");
    return pg.innerText('#tstout');
  };
  await pg.goto(URL0);
  await pg.waitForFunction("document.querySelectorAll('#profile option').length>3");
  await pg.evaluate(() => { try { localStorage.clear(); } catch (e) {} });

  // 1. 新增 10 題參考解在 UI 的情境測試全部通過
  const slugs = ['11_batch_dosing', '12_mixing_tank', '13_elevator_3f', '14_temp_hysteresis', '15_pi_flow',
    '16_sfc_cylinders', '17_car_wash', '18_auto_door', '19_compressor_lead_lag', '20_packing_counter'];
  const fails = [];
  for (const s of slugs) {
    const o = await runTest(rd(s + '/reference.st'), rd(s + '/scenario.json'));
    if (!o.trim().startsWith('PASS')) fails.push(s + ': ' + o.slice(0, 80));
  }
  ok('C2-01 BM-11–20 參考解在測試頁全部 PASS', fails.length === 0, fails.join(' | '));

  // 2. BM-13 電梯:顯示全域不變式 4 條
  await runTest(rd('13_elevator_3f/reference.st'), rd('13_elevator_3f/scenario.json'));
  const inv = await pg.evaluate(() => document.getElementById('scninv').textContent);
  ok('C2-02 BM-13 表格顯示「全域不變式 4 條」', /全域不變式 4 條/.test(inv), inv);
  await shot('01_bm13_elevator_pass.png');

  // 3. BM-18 自動門:關門中有人只停不反向 → 「反向開門」步驟失敗
  const ref18 = rd('18_auto_door/reference.st');
  const o3 = await runTest(ref18.replace('    IF sensor THEN\n      state := 1;\n    ELSIF closed_lim THEN', '    IF closed_lim THEN'),
    rd('18_auto_door/scenario.json'));
  ok('C2-03 BM-18 防夾不反向的錯誤解 FAIL', /FAIL/.test(o3) && /反向/.test(o3), o3.replace(/\n/g, ' | ').slice(0, 200));
  await pg.evaluate(() => { const r = [...document.querySelectorAll('#scnbody tr.fail')][0]; if (r) r.scrollIntoView({ block: 'center' }); });
  await shot('02_bm18_no_reverse_fail.png');

  // 4. BM-15 PI:拿掉抗積分飽和 → 步驟不變式「已離開 100%」違反
  const ref15 = rd('15_pi_flow/reference.st');
  const o4 = await runTest(ref15.replace('    i_term := out - kp * err;   (* 回算抗飽和 *)', '    ;'), rd('15_pi_flow/scenario.json'));
  ok('C2-04 BM-15 積分飽和被步驟不變式抓到', /FAIL/.test(o4) && /已離開 100%/.test(o4), o4.replace(/\n/g, ' | ').slice(0, 200));
  const cell = await pg.evaluate(() => [...document.querySelectorAll('#scnbody .ck.er')].map(e => e.textContent).find(t => /已離開/.test(t)) || '');
  ok('C2-05 步驟結果顯示「⚠ 已離開 100% 違反 @第 n 週期」', /⚠ 已離開 100% 違反 @第 \d+ 週期/.test(cell), cell);
  await pg.evaluate(() => { const r = [...document.querySelectorAll('#scnbody tr.fail')][0]; if (r) r.scrollIntoView({ block: 'center' }); });
  await shot('03_bm15_windup_fail.png');

  // 5. 靜態檢查:step / integral 可攜性警告
  await pg.fill('#code', 'PROGRAM p\nVAR\n  step : INT;\n  integral : REAL;\nEND_VAR\nstep := step + 1;\nintegral := integral + 0.5;\nEND_PROGRAM\n');
  await T('sim');
  await pg.evaluate(() => { document.getElementById('chkout').textContent = ''; });
  await pg.click('text=靜態檢查'); await pg.waitForFunction("document.getElementById('chkout').textContent.length>0");
  const chk = await pg.innerText('#chkout');
  ok('C2-06 step 顯示 IEC 關鍵字警告', /step is an IEC 61131-3 keyword/.test(chk), chk.replace(/\n/g, ' | ').slice(0, 200));
  ok('C2-07 integral 顯示 OpenPLC/matiec INTEGRAL 警告', /INTEGRAL function block/.test(chk), chk.replace(/\n/g, ' | ').slice(0, 200));
  ok('C2-08 只是警告、不是錯誤', !/^\s*error/im.test(chk), chk.slice(0, 120));
  await shot('04_keyword_warning.png');
  ok('C2-09 全程無 JS 錯誤', errs.length === 0, errs.join(' | '));
  const n = res.filter(Boolean).length;
  console.log(`${n}/${res.length} PASS`);
  await b.close();
  process.exit(n === res.length ? 0 : 1);
})().catch(e => { console.error(e); process.exit(2); });

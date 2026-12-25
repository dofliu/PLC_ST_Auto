// F2f 發布前審查意見修正在 Web UI 的驗證:快轉不再讓重新啟用的計時器提早到時;規格單元改名 / 合併後按「復原」,工作區 POU 的對應與
// 「產生」頁選用的單元一起還原;SCL 匯出的具名引數順序;L5X 對「有的實例 RETAIN、有的沒有」說明改法。
// 先啟動 `python -m plc_st serve --port 8765`,再執行:NODE_PATH=$(npm root -g) node tests/ui_f2f.js [截圖資料夾]
const { chromium } = require('playwright');
const fs = require('fs');
const path = require('path');
const S = path.resolve(process.argv[2] || 'docs/screenshots/f2f') + '/';
const URL0 = process.env.PLC_URL || 'http://127.0.0.1:8765/';
fs.mkdirSync(S, { recursive: true });

(async () => {
  const b = await chromium.launch();
  const pg = await (await b.newContext({ viewport: { width: 1440, height: 900 }, deviceScaleFactor: 2 })).newPage();
  const errs = []; pg.on('pageerror', e => errs.push(String(e)));
  pg.on('dialog', d => d.accept());
  const res = []; const ok = (n, c, d = '') => { res.push({ name: n, pass: !!c }); console.log((c ? 'PASS ' : 'FAIL ') + n + (d !== '' ? '  [' + String(d).replace(/\n/g, ' ').slice(0, 260) + ']' : '')); };
  const T = t => pg.click(`#nav button[data-t=${t}]`);
  const ready = () => pg.waitForFunction("document.querySelectorAll('#profile option').length>3");
  const txt = sel => pg.evaluate(s => { const e = document.querySelector(s); return e ? e.innerText : ''; }, sel);
  const shot = async name => { await pg.waitForTimeout(200); await pg.evaluate(() => { document.getElementById('toasts').innerHTML = ''; }); await pg.screenshot({ path: S + name }); };
  await pg.goto(URL0); await ready(); await pg.evaluate(() => localStorage.clear()); await pg.reload(); await ready();

  // ---- 1. 快轉:計時器停用後再啟用 ----
  await pg.fill('#code', 'PROGRAM P\nVAR_INPUT en : BOOL; END_VAR\nVAR_OUTPUT q : BOOL; END_VAR\nVAR t : TON; END_VAR\nIF en THEN t(IN := TRUE, PT := T#1s); END_IF;\nq := t.Q;\nEND_PROGRAM\n');
  await T('test'); await pg.click('#scnmode_j');
  await pg.fill('#scn', JSON.stringify({ scan_ms: 10, steps: [{ name: '啟用 1 週期', set: { en: true }, cycles: 1 }, { name: '停用 10 週期', set: { en: false }, cycles: 10 },
    { name: '再啟用:才過 200 ms', set: { en: true }, cycles: 10, expect: { q: false } }, { name: '再過 0.79 秒', cycles: 79, expect: { q: false } }, { name: '滿 1 秒', cycles: 1, expect: { q: true } }] }, null, 1));
  await pg.click('#scnmode_t'); await pg.click('#tstbtn'); await pg.waitForFunction(() => /PASS|FAIL/.test(document.getElementById('tstout').textContent), null, { timeout: 15000 });
  ok('F2FUI-01 計時器停用後再啟用:200 ms 時 q = FALSE,滿 1 秒才 TRUE(快轉模式)', (await txt('#tstout')).includes('PASS · 5/5'), await txt('#tstout'));
  await shot('01_fast_forward_fixed.png');

  // ---- 2. 規格單元改名 → 復原:POU 對應與選用的單元一起還原 ----
  await T('gen'); await pg.evaluate(() => wsMode(true)); await pg.waitForFunction(() => document.querySelectorAll('#wsexsel option').length > 2);
  await pg.selectOption('#wsexsel', 'geothermal'); await pg.click('#wsexbtn'); await pg.waitForFunction(() => ws.pous[0] && ws.pous[0].name === 'FB_Separator' && rk.res && sp.res);
  const state = () => pg.evaluate(() => ({ pou: ws.pous.map(p => p.unit || ''), sel: sp.unit, units: sp.res.units.map(u => u.name) }));
  await pg.evaluate(() => { sp.unit = 'CoolingTower'; if (!sp.res.units.some(u => u.name === sp.unit)) sp.unit = sp.res.units[2].name; spUseUi(); });
  const s0 = await state(), old = s0.sel;
  await T('spec'); await pg.evaluate(() => spMode('edit'));
  await pg.evaluate(u => spOp({ op: 'rename_unit', unit: u, name: 'Tower2' }), old); await pg.waitForFunction(() => sp.res.units.some(u => u.name === 'Tower2'));
  const s1 = await state();
  ok('F2FUI-02 改名:POU 對應與「產生」頁選用的單元都換成新名稱(原本選用的單元默默跳回第一個)', s1.sel === 'Tower2' && s1.pou.includes('Tower2') && !s1.pou.includes(old), JSON.stringify(s1));
  await pg.click('#spundo'); await pg.waitForFunction(u => sp.res.units.some(x => x.name === u), old);
  const s2 = await state();
  ok('F2FUI-03 復原改名:規格、POU 對應、選用的單元全部回到改名前', JSON.stringify(s2) === JSON.stringify(s0), JSON.stringify(s2));
  await T('gen'); await pg.click('#genbtn');
  await pg.waitForFunction(() => genCtl === null && !ws.pous.some(p => p.st === 'run') && /工作區完成|✘|停止|未通過/.test(document.getElementById('genst').textContent), null, { timeout: 60000 });
  ok('F2FUI-04 復原後工作區照常驗證通過(修正前:找不到單元)', await pg.evaluate(() => ws.pous.every(p => p.st === 'ok')), await txt('#genst'));
  await shot('02_undo_restores_mapping.png');

  // ---- 3. 改名後使用者自己改過對應 → 復原不覆蓋 ----
  await T('spec'); await pg.evaluate(u => spOp({ op: 'rename_unit', unit: u, name: 'Tower3' }), old); await pg.waitForFunction(() => sp.res.units.some(u => u.name === 'Tower3'));
  await pg.evaluate(() => { ws.pous.find(p => p.unit === 'Tower3').unit = ''; }); await pg.click('#spundo'); await pg.waitForFunction(u => sp.res.units.some(x => x.name === u), old);
  ok('F2FUI-05 改名後手動改過的 POU 對應,復原時不覆蓋', !(await state()).pou.includes(old), JSON.stringify((await state()).pou));

  // ---- 4. 合併 → 復原 ----
  await pg.evaluate(async () => { await spLoad({ spec_version: 1, units: ['A', 'B'].map(n => ({ name: n, io: [{ name: 'x_' + n, type: 'BOOL', direction: 'OUT' }] })) }, ''); ws.pous = ['A', 'B'].map(n => wsNew('fb', 'FB_' + n, { src: 'code', unit: n })); ws.cur = 0; wsRender(); sp.unit = 'A'; });
  await pg.evaluate(() => spOp({ op: 'merge_units', unit: 'A', into: 'B' })); await pg.waitForFunction(() => sp.res.units.length === 1);
  const m1 = await state();
  await pg.evaluate(() => spUndo()); await pg.waitForFunction(() => sp.res.units.length === 2);
  const m2 = await state();
  ok('F2FUI-06 合併單元 A → B 後復原:兩個 POU 各自回到原本的單元', m1.pou.join() === 'B,B' && m1.sel === 'B' && m2.pou.join() === 'A,B' && m2.sel === 'A', JSON.stringify([m1, m2]));

  // ---- 5. 匯出 ----
  const ex = (src, fmt) => pg.evaluate(async ([s, f]) => { try { return JSON.stringify(await api('/api/export', { source: s, code: s, format: f })); } catch (e) { return 'ERR ' + e.message; } }, [src, fmt]);
  const scl = await ex('PROGRAM P\nVAR x : INT; END_VAR\nx := SUB(IN2 := 2, IN1 := 10);\nEND_PROGRAM', 'scl');
  ok('F2FUI-07 SCL:SUB(IN2 := 2, IN1 := 10) → (10 - 2)', scl.includes('x := (10 - 2);'), scl.slice(-160));
  const fb = 'FUNCTION_BLOCK Counter\nVAR_OUTPUT n : INT; END_VAR\nn := n + 1;\nEND_FUNCTION_BLOCK\nPROGRAM P\nVAR RETAIN c : Counter; END_VAR\nVAR d : Counter; END_VAR\nc(); d();\nEND_PROGRAM\n';
  await pg.evaluate(() => wsMode(false)); await pg.fill('#code', fb); await T('exp');
  const l5 = await ex(fb, 'l5x');
  ok('F2FUI-08 L5X:同一個 FB 有的實例 RETAIN、有的沒有 → 拒絕並說明改法', l5.startsWith('ERR') && l5.includes('Counter') && l5.includes('VAR RETAIN'), l5);

  ok('F2FUI-09 沒有 JavaScript 錯誤', errs.length === 0, errs.join('/'));
  await b.close();
  const bad = res.filter(r => !r.pass).length; console.log(`${res.length - bad}/${res.length} passed`); process.exit(bad ? 1 : 0);
})().catch(e => { console.error(e); process.exit(2); });

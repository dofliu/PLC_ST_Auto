// C1 UI 測試:實務題庫情境(逐週期不變式 invariants、observe)在「測試」頁的顯示。
// 先啟動 `python -m plc_st serve --port 8765`,再執行:NODE_PATH=$(npm root -g) node tests/ui_c1.js [截圖資料夾]
const { chromium } = require('playwright');
const fs = require('fs');
const path = require('path');
const R = path.resolve(__dirname, '..') + '/';
const S = path.resolve(process.argv[2] || 'docs/screenshots/c1') + '/';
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
  const runTest = async (code, scn, want) => {
    await pg.fill('#code', code);
    await T('test'); await pg.click('#scnmode_j'); await pg.fill('#scn', scn);
    await pg.click('#scnmode_t'); await pg.waitForTimeout(200);  // 表格模式執行,逐步結果留在表格中
    await pg.evaluate(() => { document.getElementById('tstout').textContent = ''; });
    await pg.click('#tstbtn'); await pg.waitForFunction("document.getElementById('tstout').textContent.length>0");
    return pg.innerText('#tstout');
  };
  await pg.goto(URL0);
  await pg.waitForFunction("document.querySelectorAll('#profile option').length>3");
  await pg.evaluate(() => { try { localStorage.clear(); } catch (e) {} });

  // 1. BM-02 正逆轉互鎖:參考解全部通過,表格模式顯示全域不變式數量
  const ref2 = rd('02_fwd_rev_interlock/reference.st'), scn2 = rd('02_fwd_rev_interlock/scenario.json');
  const o1 = await runTest(ref2, scn2);
  ok('C1-01 BM-02 參考解情境全部通過', o1.trim().startsWith('PASS'), o1.slice(0, 120));
  const inv = await pg.evaluate(() => { const e = document.getElementById('scninv'); return { hidden: e.hidden, text: e.textContent }; });
  ok('C1-02 表格模式顯示「全域不變式 2 條」', !inv.hidden && /全域不變式 2 條/.test(inv.text), inv.text);
  await shot('01_bm02_pass.png');

  // 2. 拿掉互鎖的錯誤解:不變式違反並標示週期
  const bad2 = ref2.replace('  ELSIF rev_btn AND NOT fwd_btn THEN\n    rev := TRUE;\n  END_IF;\nEND_IF;',
    '  END_IF;\nEND_IF;\nIF rev_btn AND NOT stop THEN rev := TRUE; END_IF;');
  const o2 = await runTest(bad2, scn2);
  ok('C1-03 錯誤解 FAIL 並指出「正逆轉互鎖 違反 @第 n 週期」', /FAIL/.test(o2) && /正逆轉互鎖 違反 @第 9 週期/.test(o2), o2.replace(/\n/g, ' | ').slice(0, 200));
  const cell = await pg.evaluate(() => [...document.querySelectorAll('#scnbody .ck.er')].map(e => e.textContent).find(t => /正逆轉互鎖/.test(t)) || '');
  ok('C1-04 步驟結果顯示「⚠ 正逆轉互鎖 違反 @第 n 週期」', /⚠ 正逆轉互鎖 違反 @第 \d+ 週期/.test(cell), cell);
  await pg.evaluate(() => { const r = [...document.querySelectorAll('#scnbody tr.fail')][0]; if (r) r.scrollIntoView({ block: 'center' }); });
  await shot('02_bm02_interlock_violation.png');

  // 3. BM-08 警報燈不閃爍:observe 失敗;步驟有 🛡 標記
  const ref8 = rd('08_alarm_ack/reference.st'), scn8 = rd('08_alarm_ack/scenario.json');
  const o3 = await runTest(ref8.replace('  lamp := flash;', '  lamp := TRUE;'), scn8);
  ok('C1-05 警報燈不閃爍被 observe 抓到', /FAIL/.test(o3) && /lamp\(observe\)/.test(o3), o3.replace(/\n/g, ' | ').slice(0, 200));
  const obs = await pg.evaluate(() => [...document.querySelectorAll('#scnbody .ck.er')].map(e => e.textContent).find(t => /observe/.test(t)) || '');
  ok('C1-06 顯示「未出現 FALSE(出現過 TRUE)」', /未出現 FALSE/.test(obs) && /出現過 TRUE/.test(obs), obs);
  const shield = await pg.evaluate(() => document.querySelectorAll('#scnbody td.c-n .pwr').length);
  ok('C1-07 含步驟不變式/observe 的步驟顯示 🛡 標記', shield >= 3, `n=${shield}`);
  await shot('03_bm08_observe_fail.png');

  // 4. BM-08 參考解通過;表格 → JSON 來回切換保留 invariants / observe
  const o4 = await runTest(ref8, scn8);
  ok('C1-08 BM-08 參考解通過', o4.trim().startsWith('PASS'), o4.slice(0, 120));
  await pg.click('#scnmode_j'); await pg.waitForTimeout(200);
  const j = JSON.parse(await pg.inputValue('#scn'));
  ok('C1-09 表格↔JSON 切換後 invariants 與 observe 保留', j.invariants && j.invariants.length === 3 && j.steps.some(s => s.observe && s.observe.lamp),
     `inv=${(j.invariants || []).length}`);
  await pg.click('#scnmode_t'); await pg.waitForTimeout(200);
  await shot('04_bm08_pass.png');

  // 5. 語法錯誤的不變式:顯示錯誤而非崩潰
  const o5 = await runTest(ref2, scn2.replace('"NOT (fwd AND rev)"', '"NOT (fwd AND"'));
  ok('C1-10 不變式語法錯誤有明確訊息', /invariant/.test(o5), o5.replace(/\n/g, ' | ').slice(0, 160));
  ok('C1-11 全程無 JS 錯誤', errs.length === 0, errs.join(' | '));
  const n = res.filter(Boolean).length;
  console.log(`${n}/${res.length} PASS`);
  await b.close();
  process.exit(n === res.length ? 0 : 1);
})().catch(e => { console.error(e); process.exit(2); });

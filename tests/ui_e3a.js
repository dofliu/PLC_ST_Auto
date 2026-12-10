// E3a UI 測試:功能塊實例陣列(U16)— 靜態檢查(索引範圍、未加索引呼叫、成員不存在、從未呼叫)、U12 安全 lint 支援實例陣列、
// I/O 面板與波形自動列出每個元素的輸出 `ax[1].Busy`、批次事件 / 情境可寫 `ax[3].MoveTime`、FB 輸出不可強制。
// 先啟動 `python -m plc_st serve --port 8765`,再執行:NODE_PATH=$(npm root -g) node tests/ui_e3a.js [截圖資料夾]
const { chromium } = require('playwright');
const fs = require('fs');
const path = require('path');
const S = path.resolve(process.argv[2] || 'docs/screenshots/e3a') + '/';
const URL0 = process.env.PLC_URL || 'http://127.0.0.1:8765/';
const ROOT = path.resolve(__dirname, '..');
fs.mkdirSync(S, { recursive: true });

// 匿名示範:四軸定位(examples/fb_array_axes.st,自行撰寫)
const SRC = fs.readFileSync(path.join(ROOT, 'examples', 'fb_array_axes.st'), 'utf8');
const SCN = fs.readFileSync(path.join(ROOT, 'examples', 'fb_array_axes.scenario.json'), 'utf8');
const lineOf = (code, s) => code.split('\n').findIndex(l => l.includes(s)) + 1;

(async () => {
  const b = await chromium.launch();
  const ctx = await b.newContext({ viewport: { width: 1440, height: 900 }, deviceScaleFactor: 2 });
  const pg = await ctx.newPage();
  const errs = []; pg.on('pageerror', e => errs.push(String(e)));
  const res = []; const ok = (n, c, d = '') => { res.push({ name: n, pass: !!c, detail: d }); console.log((c ? 'PASS ' : 'FAIL ') + n + (d ? '  [' + d + ']' : '')); };
  const shot = async f => { await pg.evaluate(() => { document.getElementById('toasts').innerHTML = ''; }); await pg.waitForTimeout(150); await pg.screenshot({ path: S + f }); };
  const T = async t => { await pg.click(`#nav button[data-t=${t}]`); };
  const ready = () => pg.waitForFunction("document.querySelectorAll('#profile option').length>3");
  await pg.goto(URL0); await ready();
  await pg.evaluate(() => { try { localStorage.clear(); } catch (e) {} });
  await pg.reload(); await ready();
  const check = async code => {
    await T('gen'); await pg.fill('#code', code);
    await pg.evaluate(() => { document.getElementById('st_chk').textContent = ''; });
    await pg.click('button:has-text("靜態檢查")');
    await pg.waitForFunction("/檢查 \\d+ 錯/.test(document.getElementById('st_chk').textContent)", null, { timeout: 5000 });
    if (await pg.isHidden('#chkout')) await pg.click('#drawer [role=button]');
    return pg.innerText('#chkout');
  };

  // ---- 1. 靜態檢查 ----
  await check(SRC);
  const pill = await pg.innerText('#st_chk');
  ok('E3aUI-01 四軸範例(ARRAY[1..4] OF FB_Axis、FOR 迴圈 ax[i](...)、ax[i].InPos)靜態檢查 0 錯 0 警告', /檢查 0 錯 \/ 0 警告/.test(pill), pill);
  const bad = SRC.replace('Q_AllInPos := nInPos = 4;',
    'Q_AllInPos := nInPos = 4;\nax[5](Enable := TRUE);\nax(Enable := FALSE);\nQ_Busy := ax[1].Moving;');
  const L = lineOf(bad, 'ax[5](Enable');
  const dw = await check(bad);
  ok('E3aUI-02 常數索引超出範圍 ax[5] → error(行號、界限)', new RegExp(`error\\s+line ${L}: array index 5 out of range \\[1\\.\\.4\\] for ax`).test(dw), dw.replace(/\n/g, ' | ').slice(0, 260));
  ok('E3aUI-03 未加索引呼叫 ax(...) → error 提示 ax[i](...);成員不存在 → error',
     new RegExp(`error\\s+line ${L + 1}: ax is an array of FB_Axis; call one element: ax\\[i\\]\\(\\.\\.\\.\\)`).test(dw) &&
     new RegExp(`error\\s+line ${L + 2}: FB_Axis has no member Moving`).test(dw), dw.replace(/\n/g, ' | ').slice(0, 400));
  await shot('01_check_fb_array_errors.png');

  // ---- 2. 從未呼叫 + U12 安全 lint(實例陣列只在 CASE 分支內呼叫)----
  const lint = `PROGRAM Lint
VAR
  st : INT;
  tStep : ARRAY[1..3] OF TON;
  tAll : ARRAY[1..3] OF TON;
  tNever : ARRAY[1..2] OF TON;
  i : INT;
  go : BOOL;
  q : BOOL;
END_VAR
FOR i := 1 TO 3 DO
  tAll[i](IN := go, PT := T#1s);
END_FOR;
CASE st OF
  10: tStep[1](IN := go, PT := T#2s);
      IF tStep[1].Q THEN st := 20; END_IF;
  20: tStep[2](IN := go, PT := T#2s);
END_CASE;
q := tNever[1].Q OR tAll[2].Q;
END_PROGRAM`;
  const dl = await check(lint);
  ok('E3aUI-04 U12:tStep[i] 只在 CASE 分支內呼叫 → safety warning;FOR 迴圈每週期呼叫的 tAll 不報',
     /warning\s+line 15: safety: TON tStep\[i\] is only called inside IF\/CASE branches/.test(dl) && !/tAll/.test(dl), dl.replace(/\n/g, ' | ').slice(0, 300));
  ok('E3aUI-05 讀取輸出卻從未呼叫的 tNever → warning(輸出永遠停在初值)',
     /warning\s+line 19: function block instance tNever\[i\] \(TON\) is used but never called/.test(dl), dl.replace(/\n/g, ' | ').slice(0, 300));
  await shot('02_lint_fb_array.png');

  // ---- 3. 模擬:I/O 面板列出每軸輸出 ----
  await pg.fill('#code', SRC);
  await T('sim');
  await pg.click('#sim_step'); await pg.waitForSelector('#io .ior');
  await pg.waitForFunction("document.getElementById('simclk').textContent.includes('週期 1 ')");
  const row = n => pg.evaluate(n => { const r = [...document.querySelectorAll('#io .ior')].find(e => e.querySelector('.nm').textContent == n); if (!r) return null; const v = r.querySelector('.val'), l = r.querySelector('.lamp'), g = r.closest('.iog'); return { ty: r.querySelector('.ty').textContent, grp: g ? g.querySelector('h4, .h, summary, div').textContent : '', lamp: !!l, val: v ? v.textContent : l ? (l.classList.contains('on') ? 'TRUE' : 'FALSE') : null }; }, n);
  const names = await pg.evaluate(() => [...document.querySelectorAll('#io .ior .nm')].map(e => e.textContent));
  const axCols = names.filter(n => /^ax\[\d\]\./.test(n));
  ok('E3aUI-06 I/O 面板自動列出 4 軸 × 3 個輸出(ax[1].Busy … ax[4].Fault)', axCols.length === 12 && axCols[0] === 'ax[1].Busy' && axCols[11] === 'ax[4].Fault', axCols.join(','));
  let b1 = await row('ax[1].Busy');
  ok('E3aUI-07 FB 輸出以燈號顯示(型別 BOOL、不可強制)', b1 && b1.lamp && b1.ty === 'BOOL' && !(await pg.$('#io .sw[aria-label="ax[1].Busy"]')), JSON.stringify(b1));
  await pg.click('#io .sw[aria-label="I_Start"]');
  await pg.waitForFunction("document.querySelector('#io .sw[aria-label=\"I_Start\"]').getAttribute('aria-checked')=='true'");
  const stepOnce = async () => { const c = await pg.innerText('#simclk'); await pg.click('#sim_step'); await pg.waitForFunction(c => document.getElementById('simclk').textContent != c, c); };
  await stepOnce(); await stepOnce();
  b1 = await row('ax[1].Busy'); const ip = await row('ax[4].InPos'), qb = await row('Q_Busy');
  ok('E3aUI-08 按啟動 → ax[1].Busy 亮、ax[4].InPos 未亮、Q_Busy 亮', b1.val === 'TRUE' && ip.val === 'FALSE' && qb.val === 'TRUE', `${JSON.stringify(b1)} ${JSON.stringify(ip)}`);
  await pg.evaluate(() => document.getElementById('io').scrollIntoView({ block: 'start' }));
  await shot('03_sim_io_fb_array.png');

  // FB 輸出不可強制(API 層把關),FB 輸入可強制
  const api = await pg.evaluate(async () => {
    const start = await (await fetch('/api/sim/start', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ code: document.getElementById('code').value }) })).json();
    const step = async set => (await fetch('/api/sim/step', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ id: start.id, set }) })).json();
    const outErr = await step({ 'ax[1].Busy': true });
    const inOk = await step({ 'ax[2].MoveTime': 'T#50ms' });
    const meta = start.meta.find(m => m.name == 'ax[2].InPos');
    return { outErr: outErr.error || '', inOk: !inOk.error, meta };
  });
  ok('E3aUI-09 API:強制 FB 輸出 ax[1].Busy 被拒絕;強制 FB 輸入 ax[2].MoveTime 可以;meta 標示 section=output、fb',
     /ax\[1\]\.Busy is an output/.test(api.outErr) && api.inOk && api.meta && api.meta.section === 'output' && api.meta.fb === true,
     JSON.stringify(api).slice(0, 240));

  // ---- 4. 批次波形:事件寫 ax[3].MoveTime(第 3 軸卡住)----
  await pg.click('#sim_reset').catch(() => {});
  await pg.evaluate(() => { document.getElementById('batchbox').open = true; });
  await pg.fill('#cycles', '160');
  await pg.fill('#events', '2:ax[3].MoveTime=T#3s\n3:I_Start=true\n5:I_Start=false');
  await pg.click('#batchbtn');
  await pg.waitForFunction("lastWave&&lastWave.rows&&lastWave.rows.length==160", null, { timeout: 8000 });
  const lane = await pg.evaluate(() => { const g = n => wv.lanes.find(x => x.nm == n); const f = g('ax[3].Fault'), p = g('ax[1].InPos'), q = g('Q_Fault');
    return { has: !!(f && p && q), f1: f ? f.vals.indexOf(true) : -1, p1: p ? p.vals.indexOf(true) : -1, q1: q ? q.vals.indexOf(true) : -1, pLast: p ? p.vals[p.vals.length - 1] : null }; });
  ok('E3aUI-10 批次事件可寫 ax[3].MoveTime=T#3s;波形:ax[1].InPos 先到位,約 1 s 後 ax[3].Fault 與 Q_Fault 變 TRUE、全部停止',
     lane.has && lane.p1 > 0 && lane.p1 < 40 && lane.f1 > 90 && lane.f1 < 120 && lane.q1 === lane.f1 && lane.pLast === false, JSON.stringify(lane));
  await pg.evaluate(() => document.getElementById('wavebox').scrollIntoView({ block: 'center' }));
  await shot('04_wave_fb_array.png');

  // ---- 5. 情境測試:ax[3].MoveTime 強制、ax[i].Busy 期望值、observe、元素成員不變式 ----
  await T('test');
  await pg.click('#scnmode_j'); await pg.fill('#scn', SCN);
  await pg.click('#scnmode_t'); await pg.waitForTimeout(200);
  await pg.click('#tstbtn'); await pg.waitForFunction("document.getElementById('tstout').textContent.length>0");
  const out = await pg.innerText('#tstout');
  ok('E3aUI-11 範例情境(7 步、2 條不變式含 ax[3].Fault)全部通過', out.trim().startsWith('PASS'), out.slice(0, 160));
  const cells = await pg.evaluate(() => [...document.querySelectorAll('#scnbody .ck.ok')].map(e => e.textContent));
  ok('E3aUI-12 逐步結果顯示 ax[2].Busy=TRUE、ax[3].Fault=TRUE', cells.some(t => t.includes('ax[2].Busy=TRUE')) && cells.some(t => t.includes('ax[3].Fault=TRUE')), cells.slice(0, 8).join(' | '));
  await shot('05_scenario_pass.png');
  await pg.click('#scnmode_j');
  await pg.fill('#scn', SCN.replace('"ax[1].Fault": false', '"ax[1].Fault": true'));
  await pg.click('#tstbtn'); await pg.waitForFunction("document.getElementById('tstout').textContent.includes('FAIL')");
  const fo = await pg.innerText('#tstout');
  ok('E3aUI-13 期望 ax[1].Fault=TRUE 不符 → FAIL 並指出元素名稱', /ax\[1\]\.Fault/.test(fo), fo.slice(0, 200));
  await pg.click('#scnmode_t'); await pg.waitForTimeout(200);
  await pg.evaluate(() => { const r = document.querySelector('#scnbody tr.fail'); if (r) r.scrollIntoView({ block: 'center' }); });
  await shot('06_scenario_fail_element.png');
  await pg.click('#scnmode_j');
  await pg.fill('#scn', SCN.replace('"ax[3].MoveTime": "T#3s"', '"ax[7].MoveTime": "T#3s"'));
  await pg.evaluate(() => { document.getElementById('tstout').textContent = ''; });
  await pg.click('#tstbtn'); await pg.waitForFunction("document.getElementById('tstout').textContent.length>0");
  const eo = await pg.innerText('#tstout');
  ok('E3aUI-14 情境寫到不存在的元素 ax[7] → 明確錯誤(索引範圍)', /array index 7 out of range \[1\.\.4\] for ax/.test(eo), eo.slice(0, 160));

  ok('E3aUI-15 全程無 JS 例外', errs.length === 0, errs.join(' | ').slice(0, 200));
  await b.close();
  const fail = res.filter(r => !r.pass).length;
  console.log(`\n${res.length - fail}/${res.length} PASS`);
  fs.writeFileSync(S + 'results.json', JSON.stringify(res, null, 1));
  process.exit(fail ? 1 : 0);
})().catch(e => { console.error(e); process.exit(1); });

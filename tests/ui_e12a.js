// E12a UI 測試:大型多軸綜合範例(examples/multiaxis/ 四柱同步升降平台)在 Web UI 走一遍 ——
// Profile siemens-s7-1200 → 載入合併後的 lift4.st(52 個 AT I/O、ax : ARRAY[1..4] OF FB_Axis、兩個列舉)→ 檢查 0 錯誤、0 個 safety: / hw:
// → 「產生」頁上傳點位表 → 機架貼上組態 JSON(CPU 1214C + SM 1221 DI16 + SM 1222 DQ16 + SM 1231 AI4)→ 已綁定 52 / 62
// → 「測試」頁載入情境(21 條設備回授、8 條不變式、兩段 2.5 h 長時程)→ PASS 38/38、CASE 14/14、快轉
// → 「模擬」頁批次執行一次上升循環(設備回授規則由情境帶入)→ 波形游標停在上升途中,機架燈號回放那個週期 → 現場假設 6 項。
// 先啟動 `python -m plc_st serve --port 8765`,再執行:NODE_PATH=$(npm root -g) node tests/ui_e12a.js [截圖資料夾]
const { chromium } = require('playwright');
const fs = require('fs');
const path = require('path');
const S = path.resolve(process.argv[2] || 'docs/screenshots/e12a') + '/';
const URL0 = process.env.PLC_URL || 'http://127.0.0.1:8765/';
const EX = path.join(path.resolve(__dirname, '..'), 'examples', 'multiaxis') + '/';
fs.mkdirSync(S, { recursive: true });
const RACK = fs.readFileSync(EX + 'rack.json', 'utf8');
// 一次上升循環:現場輸入正常、荷重 5 t(4–20 mA 原始值 6912)、第 5 週期按上升鈕 0.2 s;其餘輸入由設備回授規則跟隨
const EVENTS = ['0:I_EStopOk=TRUE', '0:I_GuardOk=TRUE', '0:I_StopOk=TRUE', '0:AI_Load=6912', '5:I_RaisePB=TRUE', '7:I_RaisePB=FALSE'].join('\n');

(async () => {
  const b = await chromium.launch();
  const ctx = await b.newContext({ viewport: { width: 1440, height: 900 }, deviceScaleFactor: 2 });
  const pg = await ctx.newPage();
  const errs = []; pg.on('pageerror', e => errs.push(String(e)));
  pg.on('dialog', d => d.accept());
  const res = []; const ok = (n, c, d = '') => { res.push({ name: n, pass: !!c, detail: d }); console.log((c ? 'PASS ' : 'FAIL ') + n + (d ? '  [' + d + ']' : '')); };
  const clearToasts = () => pg.evaluate(() => { document.getElementById('toasts').innerHTML = ''; });
  const T = async t => { await pg.click(`#nav button[data-t=${t}]`); };
  const badge = () => pg.evaluate(() => { const e = document.getElementById('rkbadge'); return { text: e.textContent, cls: e.className }; });
  const ledsOn = () => pg.evaluate(() => [...document.querySelectorAll('#rkstage .rkled.on')].map(e => e.dataset.ch).filter(Boolean).sort());

  await pg.goto(URL0); await pg.waitForFunction("document.querySelectorAll('#profile option').length>3");
  await pg.evaluate(() => { try { localStorage.clear(); } catch (e) {} });
  await pg.reload(); await pg.waitForFunction("document.querySelectorAll('#profile option').length>3");
  await pg.evaluate(() => setSplit(30));
  await pg.selectOption('#profile', 'siemens-s7-1200');

  // ---- 1. 載入程式、靜態檢查 ----
  await pg.setInputFiles('#codefile', EX + 'lift4.st');
  await pg.waitForFunction(() => document.getElementById('code').value.includes('PROGRAM Lift4'));
  const lines = await pg.evaluate(() => document.getElementById('code').value.split('\n').length);
  ok('E12A-01 載入 lift4.st(工作區合併結果):360 行、四軸 FB 實例陣列', lines >= 360 && (await pg.evaluate(() => document.getElementById('code').value.includes('ax : ARRAY[1..4] OF FB_Axis;'))), String(lines));
  const chk = await pg.evaluate(async () => { const r = await fetch('/api/check', { method: 'POST', headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ code: document.getElementById('code').value, profile: 'siemens-s7-1200' }) }); return (await r.json()).issues; });
  ok('E12A-02 S7-1200 檢查:0 錯誤、0 個 safety: 警告,只有 4 個方言提示(列舉 ×2、實例陣列、AT 位址)',
    !chk.some(i => i.severity === 'error') && !chk.some(i => i.msg.startsWith('safety:')) && chk.length === 4 && chk.every(i => i.msg.startsWith('dialect:')), chk.map(i => i.msg.slice(0, 40)).join(' | '));

  // ---- 2. 點位表 + 機架組態 ----
  await T('gen');
  await pg.setInputFiles('#tagsfile', EX + 'lift4.csv');
  await pg.waitForFunction(() => document.getElementById('tags').value.includes('AI_Load'));
  await T('sim');
  await pg.waitForSelector('#rkempty button');
  await pg.click('#rkempty button:has-text("設定機架")');
  await pg.waitForFunction("document.querySelectorAll('#rk_cpu option').length>10");
  await pg.click('#rkjsonbox summary');
  await pg.fill('#rkjson', RACK);
  await pg.waitForFunction(() => document.getElementById('rkbadge').textContent.startsWith('已綁定 52 / 62'), null, { timeout: 10000 }).catch(() => {});
  let bd = await badge();
  ok('E12A-03 貼上機架組態 JSON(CPU 1214C + SM 1221 DI16 + SM 1222 DQ16 + SM 1231 AI4):點位表與程式 52 個 I/O 全部綁定到 62 個通道、沒有警告',
    bd.text === '已綁定 52 / 62' && bd.cls === 'badge ok', JSON.stringify(bd));
  const mods = await pg.$$eval('#rkstage .rkmod', x => x.map(e => e.dataset.place));
  ok('E12A-04 機架圖:CPU + 插槽 2 / 3 / 4 四個模組', mods.join() === 'cpu,2,3,4', mods.join());
  await pg.click('#rkjsonbox summary');
  await pg.evaluate(() => { document.getElementById('rkcfgbox').open = false; });

  // ---- 3. 情境測試:21 條設備回授、8 條不變式、長時程、CASE 覆蓋率 ----
  await T('test');
  await pg.setInputFiles('#scnfile', EX + 'lift4.scenario.json');
  await pg.waitForFunction(() => document.getElementById('scn').value.includes('Q_Ax4_Up'));
  const fbn = await pg.textContent('#fbn');
  ok('E12A-05 載入情境檔:設備回授規則 21 條(四軸鎖銷 / 伺服 / 煞車 / 上下行程 + 給油壓力)', fbn.trim() === '21 條', fbn);
  const t0 = Date.now();
  await pg.evaluate(() => tst());
  await pg.waitForFunction(() => /^(PASS|FAIL|STError)/.test(document.getElementById('tstout').textContent), null, { timeout: 60000 });
  const secs = (Date.now() - t0) / 1000;
  const out = await pg.innerText('#tstout');
  ok('E12A-06 情境 38 步全部 PASS(含急停、光柵、傾斜、超載、斷線、軸故障、warm 重啟)', out.startsWith('PASS · 38/38 步驟'), out.split('\n')[0]);
  ok('E12A-07 長時程:模擬 5 h 以上、快轉跳過大部分週期、數秒內完成', /⏩ 長時程:模擬 5 h/.test(out) && out.includes('快轉跳過') && secs < 20, `${secs.toFixed(1)} s · ` + (out.split('\n').find(l => l.startsWith('⏩')) || ''));
  const pill = await pg.textContent('#st_tst');
  ok('E12A-08 狀態列:✔ 情境 PASS 38/38 · CASE 100%', pill.includes('PASS 38/38') && pill.includes('CASE 100%'), pill);
  const cov = await pg.evaluate(() => { const e = document.querySelector('#tab_test .covbox'); return e ? e.innerText : ''; });
  ok('E12A-09 覆蓋率卡片:14/14(FB_Axis 9 個狀態、Lift4 5 個狀態)', cov.includes('14/14') && cov.includes('FB_Axis') && cov.includes('Lift4'), cov.replace(/\n/g, ' ').slice(0, 160));
  await clearToasts();
  await pg.evaluate(() => { document.getElementById('drawer').style.visibility = 'hidden'; });
  await pg.evaluate(() => document.getElementById('tstout').scrollIntoView({ block: 'start' }));
  await pg.waitForTimeout(200);
  await pg.screenshot({ path: S + '01_test_coverage.png', fullPage: false });

  // ---- 4. 模擬頁:批次執行一次上升循環(設備回授由情境帶入)→ 游標停在上升途中,機架回放 ----
  await T('sim');
  await pg.evaluate(ev => { document.getElementById('batchbox').open = true; document.getElementById('events').value = ev; document.getElementById('cycles').value = '110';
    document.getElementById('scan').value = '100'; document.getElementById('dur').value = ''; longUi(); }, EVENTS);  // 掃描週期 100 ms(同情境)
  await pg.click('#batchbtn');
  await pg.waitForFunction(() => sim.mode === 'replay' && lastWave && lastWave.rows.length === 110, null, { timeout: 20000 });
  await pg.waitForTimeout(150);
  const fbsim = await pg.textContent('#fbsim');
  ok('E12A-10 批次執行 110 週期(11 s):套用情境的 21 條設備回授規則', fbsim.includes('21'), fbsim);
  const lastOn = await ledsOn();
  ok('E12A-11 最後一個週期:四軸都到上極限(插槽 2 DI.12–15 亮)、輸出全部 OFF(上鎖)', ['2:DI.12', '2:DI.13', '2:DI.14', '2:DI.15'].every(c => lastOn.includes(c)) &&
    !lastOn.some(c => c.startsWith('3:DQ')), lastOn.join(','));
  // 釘選第 1 / 第 3 軸的交握訊號與順序狀態,「釘選」檢視只畫這些(E9);第 3 軸行程慢 0.5 s
  const PINS = ['seq', 'I_RaisePB', 'Q_Ax1_Unlock', 'I_Ax1_Unlocked', 'Q_Ax1_ServoOn', 'I_Ax1_Ready', 'Q_Ax1_BrakeRel', 'I_Ax1_BrakeOpen',
    'Q_Ax1_Up', 'I_Ax1_BottomSw', 'I_Ax1_TopSw', 'Q_Ax3_Up', 'I_Ax3_TopSw', 'Q_RunLamp'];
  await pg.evaluate(ps => { wsig.pins = ps.map(x => x.toLowerCase()); wsig.view = 'pin'; wsigApply(); }, PINS);
  const lanes = await pg.evaluate(() => wv.lanes.map(l => l.nm));
  ok('E12A-12a 釘選 14 個訊號、「釘選」檢視:波形只畫順序狀態與第 1 / 3 軸交握', JSON.stringify(lanes) === JSON.stringify(PINS), lanes.join(','));
  // 截圖:機架 + 波形,游標停在上升途中(第 45 週期)
  const vp0 = pg.viewportSize();
  await pg.evaluate(() => { document.getElementById('batchbox').open = false; });
  const hh = await pg.evaluate(() => document.getElementById('wavebox').getBoundingClientRect().bottom - document.getElementById('rackcard').getBoundingClientRect().top);
  await pg.setViewportSize({ width: vp0.width, height: Math.min(2400, Math.ceil(hh + 300)) });
  await pg.evaluate(() => { document.getElementById('rackcard').scrollIntoView(); document.getElementById('wavebox').scrollTop = 0; }); await pg.waitForTimeout(300);
  const hover = async idx => { const r = await pg.evaluate(() => { const c = document.getElementById('wave').getBoundingClientRect(); return { x: c.left, y: c.top, w: c.width, span: wv.span, i0: wv.i0 }; });
    await pg.mouse.move(r.x + 132 + (idx - r.i0 + 0.5) * (r.w - 142) / r.span, r.y + 30); await pg.waitForTimeout(120); };
  await hover(45);
  const midOn = await ledsOn();
  const live = await pg.evaluate(() => (document.getElementById('rklive') || {}).textContent || '');
  ok('E12A-12 游標在上升途中:四軸鎖銷解除 / 伺服 ON / 放煞車 / 上升輸出(插槽 3 DQ.0–15)全亮,輸入燈顯示鎖銷 / 伺服 / 煞車回授',
    Array.from({ length: 16 }, (_, k) => `3:DQ.${k}`).every(c => midOn.includes(c)) && ['2:DI.0', '2:DI.4', '2:DI.8'].every(c => midOn.includes(c)), live + ' | ' + midOn.join(','));
  await clearToasts();
  const clip = await pg.evaluate(() => { const a = document.getElementById('rackcard').getBoundingClientRect(), w = document.getElementById('wavebox').getBoundingClientRect();
    return { x: a.left, y: a.top, width: a.width, height: w.bottom - a.top }; });
  await pg.screenshot({ path: S + '02_rack_replay.png', clip });
  await pg.evaluate(() => { document.getElementById('drawer').style.visibility = ''; }); await pg.setViewportSize(vp0);

  // ---- 5. 匯出頁:現場假設 6 項 ----
  await T('exp');
  await pg.waitForFunction(() => document.querySelectorAll('#expcards .xcard').length >= 6, null, { timeout: 10000 });
  const asm = await pg.evaluate(async () => { const r = await fetch('/api/assumptions', { method: 'POST', headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ code: document.getElementById('code').value }) }); return r.json(); });
  ok('E12A-13 現場電氣 / 接線假設 6 項(常閉停止鈕、急停 STO、光柵、彈簧鎖銷 / 煞車、伺服就緒、荷重 4–20 mA)', (asm.items || []).length === 6, String((asm.items || []).length));
  const cards = await pg.$$eval('#expcards .xcard', x => x.map(e => e.dataset.fmt + ':' + (e.classList.contains('ok') ? 'ok' : 'no')));
  ok('E12A-14 匯出卡片:PLCopen / SCL / ST 可匯出,L5X / GX Works3 / Sysmac 不支援(實例陣列下界、自訂 FB,附原因)',
    cards.join() === 'plcopen:ok,scl:ok,l5x:no,gxworks:no,sysmac:no,st:ok', cards.join());
  ok('E12A-15 沒有頁面錯誤', !errs.length, errs.join(' | '));

  await b.close();
  const n = res.filter(r => r.pass).length;
  console.log(`\n${n}/${res.length} passed`);
  process.exit(n === res.length ? 0 : 1);
})().catch(e => { console.error(e); process.exit(2); });

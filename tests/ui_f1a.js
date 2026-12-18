// F1a UI 測試:實機驗證清單新項目在 Web UI 上的「預期」實際操作一次。
// HV-S15(機架視圖燈號與實機對照):液位槽範例 → 單步 → 停止鈕常閉 / 急停正常 / 低液位 / 泵浦回授 = TRUE、AI_Level 12 mA、按一下啟動
//   → ①亮的燈 = CPU DI .1 / .2、SM 1221 DI .1 / .2、CPU DQ .0 / .1,SM 1222 DQ .0 不亮,閥開度 13824;③執行 RUN 綠 → 暫停 RUN 黃、輸出燈維持;
//   ④MAINT 燈不會亮(示意)。
// HV-S13 / HV-S14:多軸範例 lift4.st 的「匯出」頁 SCL 預覽 —— FB "Lift4_FB" 的多重背景陣列、RETAIN,BEGIN 之後第一段是 ASSUMPTIONS 區塊(6 項)。
// 先啟動 `python -m plc_st serve --port 8765`,再執行:NODE_PATH=$(npm root -g) node tests/ui_f1a.js [截圖資料夾]
const { chromium } = require('playwright');
const fs = require('fs');
const path = require('path');
const S = path.resolve(process.argv[2] || 'docs/screenshots/f1a') + '/';
const URL0 = process.env.PLC_URL || 'http://127.0.0.1:8765/';
const ROOT = path.resolve(__dirname, '..');
fs.mkdirSync(S, { recursive: true });
const LIFT4 = fs.readFileSync(path.join(ROOT, 'examples', 'multiaxis', 'lift4.st'), 'utf8');

(async () => {
  const b = await chromium.launch();
  const ctx = await b.newContext({ viewport: { width: 1440, height: 900 }, deviceScaleFactor: 2 });
  const pg = await ctx.newPage();
  const errs = []; pg.on('pageerror', e => errs.push(String(e)));
  pg.on('dialog', d => d.accept());
  const res = []; const ok = (n, c, d = '') => { res.push({ name: n, pass: !!c, detail: d }); console.log((c ? 'PASS ' : 'FAIL ') + n + (d ? '  [' + d + ']' : '')); };
  const clearToasts = () => pg.evaluate(() => { document.getElementById('toasts').innerHTML = ''; });
  const T = async t => { await pg.click(`#nav button[data-t=${t}]`); };
  const ready = () => pg.waitForFunction("document.querySelectorAll('#profile option').length>3");
  const led = ch => `#rkstage .rkled[data-ch="${ch}"]`;
  const inView = async sel => { await pg.$eval(sel, e => e.scrollIntoView({ block: 'center', inline: 'nearest' })); await pg.waitForTimeout(120); };
  const clickLed = async ch => { await clearToasts(); await inView(led(ch)); await pg.click(led(ch), { force: true }); };
  const step = async () => { await pg.click('#sim_step'); await pg.waitForFunction(() => !sim.busy); await pg.waitForTimeout(60); };
  const st = () => pg.evaluate(() => {
    const q = s => [...document.querySelectorAll(s)], id = e => e.dataset.ch || e.dataset.place + ':' + e.dataset.led, lab = document.getElementById('rklive');
    const one = l => q(`#rkstage .rkled[data-led="${l}"]`).map(e => e.classList.contains('on') ? 'on' : e.classList.contains('alt') ? 'alt' : '-').join('');
    return { on: q('#rkstage .rkled.on[data-ch]').map(id).sort(), pend: q('#rkstage .rkled.pend').map(id),  // 只看 I/O 通道燈(RUN / DIAG 等狀態燈另外看)
      av: q('#rkstage .rkav').map(e => e.dataset.ch + '=' + e.querySelector('i').textContent), run: one('RUN'), err: one('ERROR'), maint: one('MAINT'),
      live: lab.hidden ? '' : lab.innerText, mode: sim.mode };
  });

  await pg.goto(URL0); await ready();
  await pg.evaluate(() => { try { localStorage.clear(); } catch (e) {} });
  await pg.reload(); await ready();
  await pg.evaluate(() => setSplit(30));
  await T('sim');
  await pg.waitForFunction("document.querySelectorAll('#rk_cpu option').length>10");

  // ---- HV-S15 ①:液位槽範例,清單步驟的輸入 ----
  await pg.click('#rkempty button:has-text("試用:液位槽範例")');
  await pg.waitForFunction("document.getElementById('rkbadge').textContent.startsWith('已綁定 12')");
  await pg.waitForFunction("[...document.querySelectorAll('#rkstage img')].every(i=>i.complete&&i.naturalWidth>0)");
  let s = await st();
  ok('F1AUI-01 試用:液位槽範例 → 示範機架(CPU 1214C + SM 1221 / 1222 / 1231 / 1232)與液位槽程式,MAINT 燈不亮', s.maint === '-' && s.run === 'alt', JSON.stringify(s));
  await step();
  for (const ch of ['cpu:DI.1', 'cpu:DI.2', '2:DI.1', '2:DI.2']) await clickLed(ch);  // I_StopOk、I_EStopOk、I_LevelLow、I_PumpFb
  await pg.fill('#io input[aria-label="AI_Level"]', '13824'); await pg.dispatchEvent('#io input[aria-label="AI_Level"]', 'change');  // 12 mA
  await step();
  await clickLed('cpu:DI.0'); await step();   // 按一下 I_StartPB
  await clickLed('cpu:DI.0'); await step();   // 放開
  s = await st();
  const LIT = ['2:DI.1', '2:DI.2', '4:AI.0', '5:AQ.0', 'cpu:DI.1', 'cpu:DI.2', 'cpu:DQ.0', 'cpu:DQ.1'];
  ok('F1AUI-02 HV-S15 ①:亮 CPU DI .1 / .2、SM 1221 DI .1 / .2、CPU DQ .0(Q_Pump)/ .1(Q_Valve),SM 1222 DQ .0(Q_AlarmLamp)不亮(類比通道有模擬值為綠)',
    JSON.stringify(s.on) === JSON.stringify(LIT) && !s.pend.length, JSON.stringify(s.on));
  ok('F1AUI-03 HV-S15 ①:AI_Level 讀值 13824(12 mA)、閥開度 AQ_ValvePos = 13824(12 mA)', s.av.includes('4:AI.0=13824') && s.av.includes('5:AQ.0=13824'), JSON.stringify(s.av));
  ok('F1AUI-04 暫停中(單步):RUN/STOP 黃、ERROR 不亮、MAINT 不亮', s.mode === 'pause' && s.run === 'alt' && s.err === '-' && s.maint === '-', JSON.stringify(s));

  // ---- HV-S15 ③:執行 → RUN 綠;泵浦有回授,3 s 後也不會警報 → 暫停:RUN 黃、輸出燈維持最後的值 ----
  await pg.click('#sim_run');
  await pg.waitForFunction(() => /執行中/.test(document.getElementById('rklive').innerText));
  await pg.waitForFunction(() => { const m = /週期 ([\d,]+)/.exec(document.getElementById('rklive').innerText); return m && +m[1].replace(/,/g, '') >= 350; }, null, { timeout: 30000 });
  s = await st();
  ok('F1AUI-05 HV-S15 ③ 執行中:RUN/STOP 綠、3.5 s 後輸出燈不變(有接觸器回授 → 不警報)、MAINT 不亮', s.mode === 'run' && s.run === 'on' &&
    JSON.stringify(s.on) === JSON.stringify(LIT) && s.maint === '-', s.live + ' ' + JSON.stringify(s.on));
  await pg.click('#sim_pause');
  await pg.waitForFunction(() => sim.mode === 'pause');
  await pg.waitForTimeout(150);
  s = await st();
  ok('F1AUI-06 HV-S15 ③ 暫停:RUN/STOP 黃,輸出燈 CPU DQ .0 / .1 維持最後的值(實機 STOP 時改為替代值 → 待實機對照)', s.run === 'alt' &&
    s.on.includes('cpu:DQ.0') && s.on.includes('cpu:DQ.1') && !s.on.includes('3:DQ.0'), s.live + ' ' + JSON.stringify(s.on));
  ok('F1AUI-07 HV-S15 ④:整個過程 MAINT 燈都不亮(示意;實機強制 I/O 時 MAINT 黃燈 → 待實機對照)', s.maint === '-', s.maint);
  await clearToasts(); await pg.mouse.move(2, 2);
  await pg.$eval('#rackcard', e => e.scrollIntoView({ block: 'start' })); await pg.waitForTimeout(250);
  const rc = await pg.evaluate(() => { const r = document.getElementById('rackcard').getBoundingClientRect(); return { x: r.left, y: r.top, width: r.width, height: Math.min(r.height, 760) }; });
  await pg.screenshot({ path: S + '01_hv_s15_rack_paused.png', clip: rc });

  // ---- HV-S13 / HV-S14:多軸範例的 SCL 預覽(Lift4_FB 本體開頭的現場假設區塊)----
  await pg.evaluate(src => { document.getElementById('code').value = src; document.getElementById('code').dispatchEvent(new Event('input')); }, LIFT4);
  await T('exp');
  await pg.waitForFunction(() => document.querySelectorAll('#expcards .xcard').length >= 6, null, { timeout: 10000 });
  const cards = await pg.$$eval('#expcards .xcard', x => x.map(e => e.dataset.fmt + ':' + (e.classList.contains('ok') ? 'ok' : 'no')));
  ok('F1AUI-08 多軸範例:SCL / PLCopen / ST 可匯出(L5X 陣列下界、GX / Sysmac 自訂 FB 不支援;HV-S13 只用 SCL)', cards.join() === 'plcopen:ok,scl:ok,l5x:no,gxworks:no,sysmac:no,st:ok', cards.join());
  await pg.click('.xcard[data-fmt=scl] button:has-text("預覽")');
  await pg.waitForFunction(() => !document.getElementById('exppvbox').hidden && document.getElementById('exppv').textContent.includes('"Lift4_DB"();'), null, { timeout: 10000 });
  const pv = await pg.textContent('#exppv');
  const lift = (pv.split('FUNCTION_BLOCK "Lift4_FB"')[1] || '').split('END_FUNCTION_BLOCK')[0];
  const body = (lift.split('\nBEGIN\n')[1] || '');
  ok('F1AUI-09 HV-S13:SCL 預覽有 FB "FB_Axis"、FB "Lift4_FB"(多重背景陣列 ax、VAR RETAIN nLifts / nLube)、DATA_BLOCK "Lift4_DB"、OB "Lift4"',
    ['FUNCTION_BLOCK "FB_Axis"', 'DATA_BLOCK "Lift4_DB"', 'ORGANIZATION_BLOCK "Lift4"'].every(x => pv.includes(x)) &&
    lift.includes('ax : ARRAY[1..4] OF "FB_Axis";') && /VAR RETAIN\s+nLifts : UDINT;/.test(lift), await pg.textContent('#exppvt'));
  const asm = (body.split('*)')[0] || '').split('\n').filter(l => l.startsWith('   - '));
  ok('F1AUI-10 HV-S14:Lift4_FB 的 BEGIN 之後第一段就是 (* ASSUMPTIONS (field wiring …) *) 區塊,6 項(與「匯出」頁檢核卡相同)',
    body.startsWith('(* ASSUMPTIONS (field wiring / electrical; confirm on site before commissioning):') && asm.length === 6 &&
    await pg.waitForFunction(() => document.querySelectorAll('#expasm input[data-asmk]').length === 6, null, { timeout: 5000 }).then(() => true, () => false),
    asm.length + ' / ' + body.slice(0, 90));
  // 截圖:預覽從「// PROGRAM Lift4 → FB …」說明行到 ASSUMPTIONS 區塊結尾(以文字範圍量位置;長行會換行,不能用行數 × 行高)
  await clearToasts();
  const vp = pg.viewportSize();
  await pg.setViewportSize({ width: vp.width, height: 1800 });
  const span = await pg.evaluate(() => {
    document.getElementById('drawer').style.visibility = 'hidden';
    const pre = document.getElementById('exppv'), txt = pre.firstChild, s = pre.textContent;
    const a = s.indexOf('// PROGRAM Lift4'), e = s.indexOf('*)', s.indexOf('(* ASSUMPTIONS', a)) + 2;
    pre.style.maxHeight = 'none';
    const rng = document.createRange(), top0 = pre.getBoundingClientRect().top;
    rng.setStart(txt, a); rng.setEnd(txt, a + 1); const y0 = rng.getBoundingClientRect().top - top0;
    rng.setStart(txt, e - 1); rng.setEnd(txt, e); const y1 = rng.getBoundingClientRect().bottom - top0;
    pre.style.maxHeight = Math.ceil(y1 - y0 + 24) + 'px';
    document.getElementById('exppvbox').scrollIntoView({ block: 'start' });
    pre.scrollTop = Math.max(0, y0 - 10);
    return { a, e, y0, y1 };
  });
  await pg.waitForTimeout(300);
  const pc = await pg.evaluate(() => { const r = document.getElementById('exppvbox').getBoundingClientRect(); return { x: r.left - 6, y: Math.max(0, r.top - 6), width: r.width + 12, height: r.height + 12 }; });
  await pg.screenshot({ path: S + '02_hv_s13_s14_scl_preview.png', clip: pc });
  const vis = await pg.evaluate(() => { const pre = document.getElementById('exppv'); return pre.scrollTop > 0 && pre.scrollHeight > pre.clientHeight; });
  ok('F1AUI-11 截圖時預覽已捲到 Lift4_FB(說明行、宣告、BEGIN 與整個假設區塊)', vis && span.a > 0 && span.y1 > span.y0, JSON.stringify(span));
  await pg.evaluate(() => { document.getElementById('drawer').style.visibility = ''; document.getElementById('exppv').style.maxHeight = ''; });
  await pg.setViewportSize(vp);

  ok('F1AUI-12 沒有 JavaScript 錯誤', errs.length === 0, errs.join(' | '));
  await b.close();
  const pass = res.filter(r => r.pass).length;
  console.log(`\n${pass}/${res.length} passed`);
  fs.writeFileSync(S + 'results.json', JSON.stringify(res, null, 1));
  process.exit(pass === res.length ? 0 : 1);
})();

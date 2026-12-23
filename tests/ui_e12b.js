// E12b UI 測試:大型多軸範例(examples/multiaxis/ 四柱同步升降平台)從「產生」頁多 POU 工作區開始,在 Web UI 完整走一遍 ——
//  範例選單「四柱同步升降平台」→ 三個 POU 分頁,點位表 52 點與 S7-1200 原型機架一併套用(會取代的內容先列出確認,取消則不變)
//  → 逐一產生 / 驗證(三個都是既有程式碼,只驗證、不需 LLM):TYPE、FB_Axis 單元情境 14 步 CASE 9/9 回授 5 條、
//    Lift4 整合情境 38 步 CASE 14/14 回授 21 條 ⏩ 模擬 5 h → 自動合併 = examples/multiaxis/lift4.st(逐字相同)
//  → 「測試」頁(整合情境已帶入)PASS 38/38、CASE 100%、長時程快轉
//  → 「模擬」頁機架(已綁定 52 / 62)批次執行一次上升循環(套用 21 條設備回授)→ 釘選波形、游標回放機架燈號
//  → 「匯出」頁 SCL 預覽(FB + 背景 DB + OB、多重背景陣列)、現場假設檢核卡 6 項全部確認 → 再載入儲槽轉送站(機架與點位表保留)→ 手機版。
// 先啟動 `python -m plc_st serve --port 8765`,再執行:NODE_PATH=$(npm root -g) node tests/ui_e12b.js [截圖資料夾]
const { chromium, devices } = require('playwright');
const fs = require('fs');
const path = require('path');
const S = path.resolve(process.argv[2] || 'docs/screenshots/e12b') + '/';
const URL0 = process.env.PLC_URL || 'http://127.0.0.1:8765/';
const EX = path.join(path.resolve(__dirname, '..'), 'examples', 'multiaxis') + '/';
fs.mkdirSync(S, { recursive: true });
const LIFT4 = fs.readFileSync(EX + 'lift4.st', 'utf8');
const NTAGS = fs.readFileSync(EX + 'lift4.csv', 'utf8').trim().split('\n').length - 1;
// 一次上升循環:現場輸入正常、荷重 5 t(4–20 mA 原始值 6912)、第 5 週期按上升鈕 0.2 s;其餘輸入由設備回授規則跟隨(同 ui_e12a.js)
const EVENTS = ['0:I_EStopOk=TRUE', '0:I_GuardOk=TRUE', '0:I_StopOk=TRUE', '0:AI_Load=6912', '5:I_RaisePB=TRUE', '7:I_RaisePB=FALSE'].join('\n');
const PINS = ['seq', 'I_RaisePB', 'Q_Ax1_Unlock', 'I_Ax1_Unlocked', 'Q_Ax1_ServoOn', 'I_Ax1_Ready', 'Q_Ax1_BrakeRel', 'I_Ax1_BrakeOpen',
  'Q_Ax1_Up', 'I_Ax1_TopSw', 'Q_Ax3_Up', 'I_Ax3_TopSw', 'Q_RunLamp'];

(async () => {
  const b = await chromium.launch();
  const ctx = await b.newContext({ viewport: { width: 1440, height: 900 }, deviceScaleFactor: 2 });
  const pg = await ctx.newPage();
  const errs = []; pg.on('pageerror', e => errs.push(String(e)));
  let dlgMode = 'accept'; const dlgs = [];
  pg.on('dialog', d => { dlgs.push(d.message()); if (dlgMode === 'dismiss') d.dismiss(); else d.accept(); });
  const res = []; const ok = (n, c, d = '') => { res.push({ name: n, pass: !!c, detail: d }); console.log((c ? 'PASS ' : 'FAIL ') + n + (d ? '  [' + d + ']' : '')); };
  const clearToasts = (p = pg) => p.evaluate(() => { document.getElementById('toasts').innerHTML = ''; });
  const T = async (t, p = pg) => { await p.click(`#nav button[data-t=${t}]`); };
  const ready = (p = pg) => p.waitForFunction("document.querySelectorAll('#profile option').length>3");
  const tabs = () => pg.evaluate(() => [...document.querySelectorAll('#wstabs button')].map(b => b.querySelector('.k').textContent + ' ' + b.querySelector('.nm').textContent + ' ' + b.querySelector('.stt').firstChild.textContent));
  const toasts = () => pg.evaluate(() => [...document.querySelectorAll('#toasts .toast')].map(t => t.textContent).join(' | '));
  const genDone = (t = 90000) => pg.waitForFunction("document.getElementById('genstop').hidden && /✔|✘|已停止/.test(document.getElementById('genst').textContent)", null, { timeout: t });
  const badge = () => pg.evaluate(() => { const e = document.getElementById('rkbadge'); return { text: e.textContent, cls: e.className }; });
  const ledsOn = () => pg.evaluate(() => [...document.querySelectorAll('#rkstage .rkled.on')].map(e => e.dataset.ch).filter(Boolean).sort());
  const clipOf = (sel, pad = 8) => pg.evaluate(([s, p]) => { const r = document.querySelector(s).getBoundingClientRect();
    return { x: Math.max(0, r.left - p), y: Math.max(0, r.top - p), width: r.width + 2 * p, height: r.height + 2 * p }; }, [sel, pad]);

  await pg.goto(URL0); await ready();
  await pg.evaluate(() => { try { localStorage.clear(); } catch (e) {} });
  await pg.reload(); await ready();
  await pg.evaluate(() => setSplit(30));

  // ---- 1. 範例選單 ----
  await pg.click('#genmode_w');
  const opts = await pg.$$eval('#wsexsel option', x => x.map(o => o.value + ':' + o.textContent));
  ok('E12B-01 多 POU 工作區「載入範例」選單:儲槽轉送站(預設)/ 四柱同步升降平台 / 小型地熱輔機(E17)', opts.length === 3 && opts[2].startsWith('geothermal:小型地熱輔機') && opts[0].startsWith('tank:儲槽轉送站') && opts[1].startsWith('lift4:四柱同步升降平台')
    && (await pg.inputValue('#wsexsel')) === 'tank', opts.join(' | '));
  const apiList = await pg.evaluate(async () => (await (await fetch('/api/workspace/examples')).json()).map(e => e.id + ':' + e.pous.length + ':' + e.rack + ':' + e.tags));
  ok('E12B-02 選單選項與 GET /api/workspace/examples 一致(lift4、geothermal 附機架組態與點位表)', JSON.stringify(apiList) === JSON.stringify(['tank:3:false:false', 'lift4:3:true:true', 'geothermal:5:true:true'])
    && opts.map(o => o.split(':')[0]).join() === 'tank,lift4,geothermal', apiList.join(' | '));

  // ---- 2. 載入四柱同步升降平台:會取代的內容先確認(取消 → 不變),確定 → 工作區 + 點位表 + 機架 ----
  const MYTAGS = 'name,type,direction\nmyStart,BOOL,IN\n';
  await pg.fill('#tags', MYTAGS);
  await pg.evaluate(() => rackDemo()); await pg.waitForFunction(() => rk.cfg && rk.res, null, { timeout: 10000 });
  await pg.selectOption('#wsexsel', 'lift4');
  dlgMode = 'dismiss'; dlgs.length = 0;
  await pg.click('#wsexbtn'); await pg.waitForTimeout(400);
  const msg = dlgs[0] || '';
  ok('E12B-03 已有工作區 / 自己的點位表 / 不同機架時先確認(列出三項),按取消 → 全部不變',
    msg.includes('四柱同步升降平台') && msg.includes('工作區') && msg.includes('「產生」頁點位表') && msg.includes('「模擬」頁機架組態')
    && JSON.stringify(await tabs()) === JSON.stringify(['PRG Main ○']) && (await pg.inputValue('#tags')) === MYTAGS
    && (await pg.evaluate(() => Object.keys(rk.cfg.slots).length)) === 4, msg);
  dlgMode = 'accept';
  await pg.click('#wsexbtn'); await pg.waitForFunction("document.querySelectorAll('#wstabs button').length===3");
  await pg.waitForFunction(() => rk.cfg && rk.cfg.slots && Object.keys(rk.cfg.slots).length === 3 && rk.res, null, { timeout: 10000 });
  // 載入完成的提示在機架組態送伺服器檢查(rkSetCfg)之後才出現;rk.res 此時可能還是先前示範機架的結果,所以等提示本身(CI 較慢時會先讀到舊提示)
  await pg.waitForFunction(() => [...document.querySelectorAll('#toasts .toast')].some(t => t.textContent.includes('已載入範例「四柱同步升降平台」')), null, { timeout: 10000 }).catch(() => {});
  const tg = await pg.inputValue('#tags');
  const t3 = await toasts();
  ok('E12B-04 確定 → TYPE / FB / PRG 三個分頁皆未驗證、Profile siemens-s7-1200', JSON.stringify(await tabs()) === JSON.stringify(['TYPE E_AxisState ○', 'FB FB_Axis ○', 'PRG Lift4 ○'])
    && (await pg.inputValue('#profile')) === 'siemens-s7-1200', JSON.stringify(await tabs()));
  ok(`E12B-05 一併套用「產生」頁點位表 ${NTAGS} 點與 S7-1200 原型機架(CPU 1214C + 3 個模組),提示列出套用內容`,
    NTAGS === 52 && tg.trim().split('\n').length === 53 && tg.includes('AI_Load') && (await pg.evaluate(() => rk.cfg.cpu)) === 'CPU 1214C DC/DC/DC'
    && t3.includes('也已套用點位表 52 點、機架 CPU 1214C DC/DC/DC + 3 個模組'), t3);
  await pg.click('#wst1');
  const chips = await pg.locator('#wsvars button').allInnerTexts();
  ok('E12B-06 FB 分頁:既有程式碼(只驗證)、單元情境「14 步 · 回授 5 條」、參數晶片 = FB 介面 23 個(11 個輸入 + 12 個輸出,不含內部變數)',
    (await pg.inputValue('#wscode')).includes('FUNCTION_BLOCK FB_Axis') && (await pg.getAttribute('#wssrc button[data-src=code]', 'aria-pressed')) === 'true'
    && (await pg.innerText('#wsscnn')) === '14 步 · 回授 5 條' && chips.length === 23 && chips[0] === 'Enable' && chips[22] === 'State' && chips.includes('Faulted') && !chips.includes('tWd'), chips.join(','));
  await pg.click('#wst2');
  ok('E12B-07 PRG 分頁:整合情境「38 步 · 回授 21 條」', (await pg.innerText('#wsscnt')) === '整合情境' && (await pg.innerText('#wsscnn')) === '38 步 · 回授 21 條', await pg.innerText('#wsscnn'));
  await pg.click('#wst1'); await pg.evaluate(() => { document.getElementById('wsscnbox').open = true; });
  await clearToasts();
  await pg.evaluate(() => document.getElementById('wsbox').scrollIntoView({ block: 'start' })); await pg.waitForTimeout(200);
  await pg.screenshot({ path: S + '01_ws_lift4_loaded.png' });

  // ---- 3. 逐一產生 / 驗證 → 合併 ----
  const t0 = Date.now();
  await pg.click('#genbtn'); await genDone();
  const secs = (Date.now() - t0) / 1000;
  const g = await pg.innerText('#genst');
  ok('E12B-08 逐一產生 / 驗證:三個 POU 皆 ✔(不需 LLM)、合併 360 行放進編輯器、數秒內完成',
    JSON.stringify(await tabs()) === JSON.stringify(['TYPE E_AxisState ✔', 'FB FB_Axis ✔', 'PRG Lift4 ✔']) && g.includes('工作區完成') && g.includes('合併 360 行') && secs < 30, `${secs.toFixed(1)} s · ${g}`);
  const code = await pg.inputValue('#code');
  ok('E12B-09 編輯器內容與 examples/multiaxis/lift4.st 逐字相同(工作區合併 = CLI plc-st workspace)', code === LIFT4, `${code.length} / ${LIFT4.length} 字元`);
  await pg.click('#wst1');
  const r1 = await pg.innerText('#wsres');
  ok('E12B-10 FB_Axis 結果:check 0 錯、單元情境 PASS 14/14、CASE 9/9、🔌 回授 5 條(短情境不顯示長時程)',
    r1.includes('check 0 錯') && r1.includes('單元情境 PASS 14/14') && r1.includes('CASE 9/9') && r1.includes('🔌 回授 5 條') && !r1.includes('⏩'), r1.replace(/\n/g, ' '));
  await pg.click('#wst2');
  const r2 = await pg.innerText('#wsres');
  const fft = await pg.getAttribute('#wsffres', 'title');
  ok('E12B-11 Lift4 結果:整合情境 PASS 38/38、CASE 14/14(FB 9 + 主程式 5)、🔌 回授 21 條、⏩ 模擬 5 h 1 min 49 s(滑過看週期數與快轉)',
    r2.includes('整合情境 PASS 38/38') && r2.includes('CASE 14/14') && r2.includes('🔌 回授 21 條') && r2.includes('⏩ 模擬 5 h 1 min 49 s') && /181,091 個掃描週期,快轉跳過 18\d,\d{3} 個/.test(fft || ''), r2.replace(/\n/g, ' ') + ' · ' + fft);
  ok('E12B-12 時間軸標頭:POU 3/3 · PROGRAM Lift4、驗證通過', (await pg.innerText('#tlpou')) === 'POU 3/3 · PROGRAM Lift4' && (await pg.innerText('#gentl .tlhead')).includes('驗證通過'), await pg.innerText('#tlpou'));
  const mg = await pg.innerText('#wsmerge');
  const fbLine = LIFT4.split('\n').findIndex(l => l.startsWith('FUNCTION_BLOCK FB_Axis')) + 1, prgLine = LIFT4.split('\n').findIndex(l => l.startsWith('PROGRAM Lift4')) + 1;
  ok('E12B-13 合併預覽:已合併 360 行、check 0 錯、POU 位置晶片(FB / PRG 起始行)、整合情境已放到「測試」頁',
    mg.includes('已合併 360 行') && mg.includes('check 0 錯') && mg.includes(`FB FB_Axis · 第 ${fbLine} 行`) && mg.includes(`PRG Lift4 · 第 ${prgLine} 行`) && mg.includes('Lift4 的整合情境已放到「測試」頁'), mg.replace(/\n/g, ' '));
  await pg.click(`#wsmerge button[data-line="${prgLine}"]`);
  ok('E12B-14 點 PRG 位置晶片 → 編輯器跳到 PROGRAM Lift4', (await pg.innerText('#curpos')).startsWith('行 ' + prgLine), await pg.innerText('#curpos'));
  await pg.waitForFunction("document.getElementById('st_chk').textContent.includes('0 錯')", null, { timeout: 10000 }).catch(() => {});
  await clearToasts();
  await pg.evaluate(() => { document.getElementById('wsscnbox').open = false; document.getElementById('wsbox').scrollIntoView({ block: 'start' }); }); await pg.waitForTimeout(200);
  await pg.screenshot({ path: S + '02_ws_lift4_verified.png' });

  // ---- 4. 「測試」頁:整合情境已帶入 → PASS 38/38、CASE 100%、長時程 ----
  await T('test');
  ok('E12B-15 「測試」頁已帶入 Lift4 整合情境:設備回授規則 21 條', (await pg.inputValue('#scn')).includes('Q_Ax4_Up') && (await pg.textContent('#fbn')).trim() === '21 條', await pg.textContent('#fbn'));
  const t1 = Date.now();
  await pg.click('#tstbtn');
  await pg.waitForFunction(() => /^(PASS|FAIL|STError)/.test(document.getElementById('tstout').textContent), null, { timeout: 60000 });
  const out = await pg.innerText('#tstout'), pill = await pg.textContent('#st_tst');
  ok('E12B-16 情境測試 PASS 38/38、狀態列 CASE 100%、⏩ 長時程模擬 5 h 快轉(數秒內)', out.startsWith('PASS · 38/38 步驟') && pill.includes('PASS 38/38') && pill.includes('CASE 100%')
    && /⏩ 長時程:模擬 5 h/.test(out) && (Date.now() - t1) < 20000, pill + ' · ' + (out.split('\n').find(l => l.startsWith('⏩')) || ''));

  // ---- 5. 「模擬」頁:機架(範例帶入)已綁定 52 / 62 → 批次一次上升循環 → 釘選波形、游標回放 ----
  await T('sim');
  await pg.waitForFunction(() => document.getElementById('rkbadge').textContent.startsWith('已綁定'), null, { timeout: 10000 }).catch(() => {});
  const bd = await badge();
  const mods = await pg.$$eval('#rkstage .rkmod', x => x.map(e => e.dataset.place));
  ok('E12B-17 機架卡片:範例機架 CPU + 插槽 2 / 3 / 4,點位表與合併後程式的 52 個 I/O 全部綁定、沒有警告', bd.text === '已綁定 52 / 62' && bd.cls === 'badge ok' && mods.join() === 'cpu,2,3,4', JSON.stringify(bd) + ' ' + mods.join());
  await pg.evaluate(ev => { document.getElementById('batchbox').open = true; document.getElementById('events').value = ev; document.getElementById('cycles').value = '110';
    document.getElementById('scan').value = '100'; document.getElementById('dur').value = ''; longUi(); }, EVENTS);
  await pg.click('#batchbtn');
  await pg.waitForFunction(() => sim.mode === 'replay' && lastWave && lastWave.rows.length === 110, null, { timeout: 20000 });
  await pg.waitForTimeout(150);
  const fbsim = await pg.textContent('#fbsim'), lastOn = await ledsOn();
  ok('E12B-18 批次 110 週期套用 21 條設備回授:最後一個週期四軸都在上極限(插槽 2 DI.12–15)、輸出全部 OFF(已上鎖)',
    fbsim.includes('21') && ['2:DI.12', '2:DI.13', '2:DI.14', '2:DI.15'].every(c => lastOn.includes(c)) && !lastOn.some(c => c.startsWith('3:DQ')), fbsim + ' · ' + lastOn.join(','));
  await pg.evaluate(ps => { wsig.pins = ps.map(x => x.toLowerCase()); wsig.view = 'pin'; wsigApply(); }, PINS);
  const lanes = await pg.evaluate(() => wv.lanes.map(l => l.nm));
  ok('E12B-19 釘選 13 個訊號(「釘選」檢視):波形只畫順序狀態、第 1 軸交握與第 1 / 3 軸行程', JSON.stringify(lanes) === JSON.stringify(PINS), lanes.join(','));
  const vp0 = pg.viewportSize();
  await pg.evaluate(() => { document.getElementById('batchbox').open = false; });
  const hh = await pg.evaluate(() => document.getElementById('wavebox').getBoundingClientRect().bottom - document.getElementById('rackcard').getBoundingClientRect().top);
  await pg.setViewportSize({ width: vp0.width, height: Math.min(2400, Math.ceil(hh + 300)) });
  await pg.evaluate(() => { document.getElementById('rackcard').scrollIntoView(); document.getElementById('wavebox').scrollTop = 0; }); await pg.waitForTimeout(300);
  const hover = async idx => { const r = await pg.evaluate(() => { const c = document.getElementById('wave').getBoundingClientRect(); return { x: c.left, y: c.top, w: c.width, span: wv.span, i0: wv.i0 }; });
    await pg.mouse.move(r.x + 132 + (idx - r.i0 + 0.5) * (r.w - 142) / r.span, r.y + 30); await pg.waitForTimeout(120); };
  await hover(45);
  const midOn = await ledsOn();
  ok('E12B-20 游標在上升途中(第 45 週期):插槽 3 DQ.0–15(四軸鎖銷 / 伺服 / 煞車 / 上升)全亮、鎖銷 / 伺服 / 煞車回授燈亮',
    Array.from({ length: 16 }, (_, k) => `3:DQ.${k}`).every(c => midOn.includes(c)) && ['2:DI.0', '2:DI.4', '2:DI.8'].every(c => midOn.includes(c)), midOn.join(','));
  await clearToasts();
  await pg.evaluate(() => { document.getElementById('drawer').style.visibility = 'hidden'; });
  const clip = await pg.evaluate(() => { const a = document.getElementById('rackcard').getBoundingClientRect(), w = document.getElementById('wavebox').getBoundingClientRect();
    return { x: a.left, y: a.top, width: a.width, height: w.bottom - a.top }; });
  await pg.screenshot({ path: S + '03_sim_rack_replay.png', clip });
  await pg.evaluate(() => { document.getElementById('drawer').style.visibility = ''; }); await pg.setViewportSize(vp0);

  // ---- 6. 「匯出」頁:SCL 預覽 + 現場假設檢核卡 ----
  await T('exp');
  await pg.waitForFunction(() => document.querySelectorAll('#expcards .xcard').length >= 6, null, { timeout: 10000 });
  const cards = await pg.$$eval('#expcards .xcard', x => x.map(e => e.dataset.fmt + ':' + (e.classList.contains('ok') ? 'ok' : 'no')));
  ok('E12B-21 匯出卡片:PLCopen / SCL / ST 可匯出,L5X / GX Works3 / Sysmac 不支援(附原因)', cards.join() === 'plcopen:ok,scl:ok,l5x:no,gxworks:no,sysmac:no,st:ok', cards.join());
  await pg.click('.xcard[data-fmt=scl] button:has-text("預覽")');
  await pg.waitForFunction(() => !document.getElementById('exppvbox').hidden && document.getElementById('exppv').textContent.includes('ORGANIZATION_BLOCK'), null, { timeout: 10000 });
  const pv = await pg.textContent('#exppv');
  ok('E12B-22 SCL 預覽:FUNCTION_BLOCK "FB_Axis"、PROGRAM → FUNCTION_BLOCK "Lift4_FB" + DATA_BLOCK "Lift4_DB" + ORGANIZATION_BLOCK "Lift4"、多重背景陣列、TON_TIME',
    ['FUNCTION_BLOCK "FB_Axis"', 'FUNCTION_BLOCK "Lift4_FB"', 'ax : ARRAY[1..4] OF "FB_Axis";', 'DATA_BLOCK "Lift4_DB"', 'ORGANIZATION_BLOCK "Lift4"', 'tWd : TON_TIME;'].every(s => pv.includes(s)),
    await pg.textContent('#exppvt'));
  const asm0 = await pg.innerText('#expasm [data-asmn]');
  const nbox = await pg.locator('#expasm input[data-asmk]').count();
  for (let i = 0; i < nbox; i++) await pg.locator('#expasm input[data-asmk]').nth(i).check();  // 每勾一項卡片重新繪製 → 每次重新查詢
  const asm1 = await pg.innerText('#expasm [data-asmn]'), asmCls = await pg.getAttribute('#expasm', 'class');
  ok('E12B-23 現場假設檢核卡:6 項(0 / 6 已確認)→ 逐項勾選 → 6 / 6、卡片變綠', asm0 === '0 / 6 已確認' && nbox === 6 && asm1 === '6 / 6 已確認' && /\bdone\b/.test(asmCls), `${asm0} → ${asm1} · ${asmCls}`);
  await clearToasts();
  await pg.evaluate(() => { document.getElementById('drawer').style.visibility = 'hidden'; document.getElementById('expasm').scrollIntoView({ block: 'start' }); });
  await pg.waitForTimeout(200);
  const vp1 = pg.viewportSize();
  const eh = await pg.evaluate(() => document.getElementById('exppvbox').getBoundingClientRect().top - document.getElementById('expasm').getBoundingClientRect().top + 420);
  await pg.setViewportSize({ width: vp1.width, height: Math.min(2400, Math.ceil(eh + 120)) });
  await pg.evaluate(() => document.getElementById('expasm').scrollIntoView({ block: 'start' })); await pg.waitForTimeout(250);
  const eclip = await pg.evaluate(() => { const a = document.getElementById('expasm').getBoundingClientRect(), w = document.getElementById('exppvbox').getBoundingClientRect();
    return { x: a.left - 8, y: Math.max(0, a.top - 8), width: a.width + 16, height: Math.min(w.bottom, w.top + 420) - a.top + 16 }; });
  await pg.screenshot({ path: S + '04_export_scl_assumptions.png', clip: eclip });
  await pg.evaluate(() => { document.getElementById('drawer').style.visibility = ''; }); await pg.setViewportSize(vp1);

  // ---- 7. 再載入儲槽轉送站:沒有機架 / 點位表的範例不動它們 ----
  await T('gen');
  await pg.selectOption('#wsexsel', 'tank'); dlgs.length = 0;
  await pg.click('#wsexbtn'); await pg.waitForFunction(() => document.querySelector('#wstabs .nm') && document.querySelector('#wstabs .nm').textContent === 'E_Tank');
  ok('E12B-24 改載入儲槽轉送站:只確認工作區,點位表與機架組態保留(該範例沒有附)', dlgs.length === 1 && !dlgs[0].includes('點位表') && !dlgs[0].includes('機架')
    && (await pg.inputValue('#tags')).includes('AI_Load') && (await pg.evaluate(() => rk.cfg && rk.cfg.cpu)) === 'CPU 1214C DC/DC/DC'
    && JSON.stringify(await tabs()) === JSON.stringify(['TYPE E_Tank ○', 'FB FB_Valve ○', 'PRG Main ○']), dlgs.join(' | '));
  ok('E12B-25 全程沒有 JS 例外', !errs.length, errs.join(' | '));

  // ---- 8. 手機版(390 px):範例選單與按鈕在畫面內、頁面不水平捲動 ----
  const mctx = await b.newContext({ ...devices['iPhone 13'] });
  const mp = await mctx.newPage(); const merrs = []; mp.on('pageerror', e => merrs.push(String(e))); mp.on('dialog', d => d.accept());
  await mp.goto(URL0); await ready(mp);
  await mp.evaluate(() => { try { localStorage.clear(); } catch (e) {} }); await mp.reload(); await ready(mp);
  await mp.click('#genmode_w'); await mp.selectOption('#wsexsel', 'lift4'); await mp.click('#wsexbtn');
  await mp.waitForFunction("document.querySelectorAll('#wstabs button').length===3");
  const m = await mp.evaluate(() => { const vw = document.documentElement.clientWidth, s = document.getElementById('wsexsel').getBoundingClientRect(), bt = document.getElementById('wsexbtn').getBoundingClientRect();
    return { vw, sw: document.documentElement.scrollWidth, selR: Math.round(s.right), btnR: Math.round(bt.right) }; });
  ok('E12B-26 手機版(390 px):載入多軸範例後分頁 3 個,範例選單與按鈕在畫面內、頁面不水平捲動', m.sw <= m.vw && m.selR <= m.vw && m.btnR <= m.vw && !merrs.length, JSON.stringify(m));
  await mp.evaluate(() => { document.getElementById('toasts').innerHTML = ''; document.querySelector('.wsfoot').scrollIntoView({ block: 'center' }); }); await mp.waitForTimeout(200);
  await mp.screenshot({ path: S + '05_mobile_ws.png' });
  await mctx.close();

  await b.close();
  const n = res.filter(r => r.pass).length;
  console.log(`\n${n}/${res.length} passed`);
  process.exit(n === res.length ? 0 : 1);
})().catch(e => { console.error(e); process.exit(2); });

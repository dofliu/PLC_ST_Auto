// E9 UI 測試:U6 波形訊號篩選 / 釘選 + U3b「文件」頁一鍵載入範例廠內 SOP。
// 波形:20 個訊號的輸送線程式,檢視(全部 / 輸入 / 輸出 / 釘選)、名稱搜尋(多個關鍵字)、勾選隱藏、釘選排最上面、
// 點波形左側名稱釘選、重新整理後記住、互動模擬與長時程批次共用、清除記憶、手機版與深色主題。
// 文件:載入範例廠內 SOP → 已索引文件清單、範例查詢晶片與聚焦片段、重複載入不重複、試用需求填入(含覆蓋確認)、
// mock 產生取回 RAG 片段、參考解在「測試」頁通過 SOP 情境、清空、手機版。
// 先啟動 `python -m plc_st serve --port 8765`,再執行:NODE_PATH=$(npm root -g) node tests/ui_e9.js [截圖資料夾]
const { chromium } = require('playwright');
const fs = require('fs');
const path = require('path');
const S = path.resolve(process.argv[2] || 'docs/screenshots/e9') + '/';
const URL0 = process.env.PLC_URL || 'http://127.0.0.1:8765/';
const ROOT = path.resolve(__dirname, '..');
fs.mkdirSync(S, { recursive: true });

const CONV = fs.readFileSync(path.join(ROOT, 'examples/sop_conveyor.st'), 'utf8');
const INS = ['I_StartPB', 'I_StopOk', 'I_ResetPB', 'I_EStopOk', 'I_CV1OlOk', 'I_CV2OlOk', 'I_CV3OlOk', 'I_JamPE'];
const OUTS = ['Q_CV1', 'Q_CV2', 'Q_CV3', 'Q_Horn', 'Q_RunLamp', 'Q_AlarmLamp'];
const EVENTS = ['0:I_EStopOk=true', '0:I_CV1OlOk=true', '0:I_CV2OlOk=true', '0:I_CV3OlOk=true', '0:I_StopOk=true',
  '5:I_StartPB=true', '8:I_StartPB=false', '140:I_StopOk=false', '143:I_StopOk=true'].join('\n');

(async () => {
  const b = await chromium.launch();
  const ctx = await b.newContext({ viewport: { width: 1440, height: 900 }, deviceScaleFactor: 2 });
  const pg = await ctx.newPage();
  const errs = []; pg.on('pageerror', e => errs.push(String(e)));
  const res = []; const ok = (n, c, d = '') => { res.push({ name: n, pass: !!c, detail: d }); console.log((c ? 'PASS ' : 'FAIL ') + n + (d ? '  [' + d + ']' : '')); };
  const shot = async (f, p = pg) => { await p.evaluate(() => { document.getElementById('toasts').innerHTML = ''; }); await p.waitForTimeout(150); await p.screenshot({ path: S + f }); };
  const T = async (t, p = pg) => { await p.click(`#nav button[data-t=${t}]`); };
  const ready = (p = pg) => p.waitForFunction("document.querySelectorAll('#profile option').length>3");
  await pg.goto(URL0); await ready();
  await pg.evaluate(() => { try { localStorage.clear(); } catch (e) {} });
  await pg.reload(); await ready();
  const lanes = (p = pg) => p.evaluate(() => wv.lanes.map(l => l.nm));
  const pinned = (p = pg) => p.evaluate(() => wv.lanes.filter(l => l.pin).map(l => l.nm));
  const cnt = (p = pg) => p.textContent('#wsign');
  const view = async (v, p = pg) => { await p.click(`#wsigbar [data-wv=${v}]`); };
  const runBatch = async (p = pg) => {
    await p.evaluate(() => { document.getElementById('runst').textContent = ''; });
    await p.click('#batchbtn');
    await p.waitForFunction("document.getElementById('runst').textContent.trim().length>0", null, { timeout: 30000 });
  };

  // ---- 1. 20 個訊號的批次波形:訊號列出現、全部顯示 ----
  await T('gen'); await pg.fill('#code', CONV);
  await T('sim');
  ok('E9UI-01 尚未執行模擬時不顯示訊號列', await pg.evaluate(() => document.getElementById('wsigbar').hidden && document.getElementById('wsigsel').hidden));
  await pg.fill('#scan', '100'); await pg.fill('#cycles', '260');
  await pg.evaluate(() => { document.getElementById('batchbox').open = true; });
  await pg.fill('#events', EVENTS);
  await runBatch();
  let L = await lanes();
  ok('E9UI-02 批次執行後顯示訊號列:「顯示 20 / 20 條」、20 個訊號晶片、預設依宣告順序全部畫出',
    !(await pg.evaluate(() => document.getElementById('wsigbar').hidden)) && (await cnt()) === '顯示 20 / 20 條' &&
    (await pg.locator('#wsiglist .wsig').count()) === 20 && L.length === 20 && L[0] === 'I_StartPB', `${await cnt()} / ${L.slice(0, 3)}`);
  await pg.evaluate(() => document.getElementById('wavebox').scrollIntoView({ block: 'start' }));
  const tall = await pg.evaluate(() => ({ canvas: document.getElementById('wave').getBoundingClientRect().height, box: document.getElementById('wavebox').clientHeight }));
  ok('E9UI-03 20 條訊號時波形高於框(要上下捲動才看得到最下面的輸出 — U6 實測問題)', tall.canvas > tall.box, JSON.stringify(tall));
  await pg.evaluate(() => document.querySelector('#tab_sim .card:nth-of-type(2)').scrollIntoView({ block: 'start' }));
  await shot('01_wave_all_signals.png');

  // ---- 2. 檢視:輸入 / 輸出 ----
  await view('in'); L = await lanes();
  ok('E9UI-04「輸入」只畫 8 個 VAR_INPUT', JSON.stringify(L) === JSON.stringify(INS) && (await cnt()) === '顯示 8 / 20 條', L.join(','));
  await view('out'); L = await lanes();
  ok('E9UI-05「輸出」只畫 6 個 VAR_OUTPUT', JSON.stringify(L) === JSON.stringify(OUTS) && (await cnt()) === '顯示 6 / 20 條', L.join(','));
  const segOn = await pg.evaluate(() => [...document.querySelectorAll('#wsigbar [data-wv]')].map(b => b.getAttribute('aria-pressed')).join(','));
  ok('E9UI-06 檢視按鈕 aria-pressed 同步', segOn === 'false,false,true,false', segOn);

  // ---- 3. 釘選:排最上面、跨檢視保留 ----
  await view('all');
  await pg.evaluate(() => { document.getElementById('wsigsel').open = true; });
  await pg.click('#wsiglist .wpin[aria-label="釘選 Q_CV1"]');
  await pg.click('#wsiglist .wpin[aria-label="釘選 I_StartPB"]');
  L = await lanes();
  ok('E9UI-07 釘選 Q_CV1、I_StartPB → 依釘選順序畫在最上面,其餘依原順序且不重複',
    L[0] === 'Q_CV1' && L[1] === 'I_StartPB' && L.length === 20 && L.filter(x => x === 'I_StartPB').length === 1 && JSON.stringify(await pinned()) === '["Q_CV1","I_StartPB"]' &&
    (await cnt()) === '顯示 20 / 20 條 · 釘選 2', `${L.slice(0, 4)} / ${await cnt()}`);
  const chip = await pg.evaluate(() => ({ cls: document.querySelector('#wsiglist .wsig[data-k] .wpin[aria-label="釘選 Q_CV1"]').closest('.wsig').className,
    pressed: document.querySelector('#wsiglist .wpin[aria-label="釘選 Q_CV1"]').getAttribute('aria-pressed') }));
  ok('E9UI-08 釘選的晶片標示(.pin、aria-pressed=true)', chip.cls.includes('pin') && chip.pressed === 'true', JSON.stringify(chip));
  await view('in'); L = await lanes();
  ok('E9UI-09「輸入」檢視:釘選的 Q_CV1 仍在最上面,接著其餘 7 個輸入', L[0] === 'Q_CV1' && L[1] === 'I_StartPB' && L.length === 9 && L.slice(2).every(n => n.startsWith('I_')), L.join(','));
  await view('pin'); L = await lanes();
  ok('E9UI-10「釘選」檢視只畫釘選的訊號', JSON.stringify(L) === '["Q_CV1","I_StartPB"]' && (await cnt()) === '顯示 2 / 20 條 · 釘選 2', L.join(','));

  // ---- 4. 搜尋(多個關鍵字 OR、不分大小寫)----
  await view('all');
  await pg.fill('#wsigq', 'cv');
  L = await lanes();
  ok('E9UI-11 搜尋「cv」:釘選的 2 條 + 名稱含 cv 的 5 條(Q_CV1 已釘選不重複)',
    JSON.stringify(L) === JSON.stringify(['Q_CV1', 'I_StartPB', 'I_CV1OlOk', 'I_CV2OlOk', 'I_CV3OlOk', 'Q_CV2', 'Q_CV3']), L.join(','));
  const chipsQ = await pg.$$eval('#wsiglist .wsig label', es => es.map(e => e.textContent));
  ok('E9UI-12 訊號晶片清單也依搜尋篩選(釘選的保留)', chipsQ.length === 7 && chipsQ.includes('I_StartPB'), chipsQ.join(','));
  await pg.fill('#wsigq', 'HORN, lamp');
  L = await lanes();
  ok('E9UI-13 多個關鍵字(逗號 / 空白分隔)為「或」:Q_Horn、Q_RunLamp、Q_AlarmLamp', JSON.stringify(L.slice(2)) === '["Q_Horn","Q_RunLamp","Q_AlarmLamp"]', L.join(','));
  await pg.fill('#wsigq', 'Q_CV2 I_JamPE');
  await view('out'); L = await lanes();
  ok('E9UI-14 檢視與搜尋同時作用:「輸出」+「Q_CV2 I_JamPE」→ 只剩 Q_CV2', JSON.stringify(L) === '["Q_CV1","I_StartPB","Q_CV2"]', L.join(','));
  await view('all');
  await pg.fill('#wsigq', 'zzz');
  const none = await pg.evaluate(() => ({ n: document.getElementById('wsign').textContent, cls: document.getElementById('wsign').className, lanes: wv.lanes.length }));
  ok('E9UI-15 沒有符合的訊號:只剩釘選的 2 條,晶片清單提示「沒有名稱符合」', none.lanes === 2 && none.n === '顯示 2 / 20 條 · 釘選 2' &&
    (await pg.textContent('#wsiglist')).includes('沒有名稱符合「zzz」的訊號(釘選的照常顯示)'), JSON.stringify(none));
  await pg.click('#wsigsel .wsigfoot button:has-text("清除釘選")');
  const none2 = await pg.evaluate(() => ({ n: document.getElementById('wsign').textContent, cls: document.getElementById('wsign').className, lanes: wv.lanes.length, lbl: document.getElementById('wave').getAttribute('aria-label') }));
  ok('E9UI-16 清除釘選後 0 條:「顯示 0 / 20 條」警告色、波形提示(不出錯)', none2.lanes === 0 && none2.n === '顯示 0 / 20 條' && none2.cls === 'wn' && none2.lbl.startsWith('變數時序波形:0 條'), JSON.stringify(none2));
  await pg.fill('#wsigq', '');

  // ---- 5. 勾選隱藏;取消勾選釘選的訊號 = 取消釘選 ----
  await pg.uncheck('#wsiglist input[aria-label="顯示 I_JamPE"]');
  await pg.uncheck('#wsiglist input[aria-label="顯示 stepPT"]');
  L = await lanes();
  ok('E9UI-17 取消勾選 I_JamPE、stepPT → 不畫(其餘 18 條),晶片變淡', L.length === 18 && !L.includes('I_JamPE') && !L.includes('stepPT') &&
    (await pg.evaluate(() => document.querySelector('#wsiglist input[aria-label="顯示 I_JamPE"]').closest('.wsig').classList.contains('off'))), `${L.length}`);
  await pg.click('#wsiglist .wpin[aria-label="釘選 Q_Horn"]');
  ok('E9UI-18 釘選 Q_Horn', (await lanes())[0] === 'Q_Horn');
  await pg.uncheck('#wsiglist input[aria-label="顯示 Q_Horn"]');
  L = await lanes();
  ok('E9UI-19 取消勾選已釘選的 Q_Horn → 取消釘選並隱藏', !L.includes('Q_Horn') && (await pinned()).length === 0, L.slice(0, 3).join(','));
  await pg.check('#wsiglist input[aria-label="顯示 Q_Horn"]');

  // ---- 6. 點波形左側名稱釘選 / 取消釘選 ----
  const clickName = async (name) => {
    const box = await pg.evaluate(n => { const l = wv.lanes.find(x => x.nm == n), r = document.getElementById('wave').getBoundingClientRect(); return { x: r.left + 30, y: r.top + l.y + l.h / 2 }; }, name);
    await pg.mouse.click(box.x, box.y);
  };
  await pg.evaluate(() => { const b = document.getElementById('wavebox'); b.scrollIntoView({ block: 'center' }); b.scrollTop = 1e6; });
  await clickName('Q_AlarmLamp');
  L = await lanes();
  ok('E9UI-20 在波形左側點最下方輸出的名稱 Q_AlarmLamp → 釘選到最上面', L[0] === 'Q_AlarmLamp' && (await pinned()).join() === 'Q_AlarmLamp', L.slice(0, 3).join(','));
  await pg.evaluate(() => { document.getElementById('wavebox').scrollTop = 0; });
  await clickName('Q_AlarmLamp');
  ok('E9UI-21 再點一次取消釘選', (await pinned()).length === 0 && (await lanes())[0] === 'I_StartPB');
  // 拖曳平移後放開不算點擊
  const r0 = await pg.evaluate(() => { const r = document.getElementById('wave').getBoundingClientRect(); return { x: r.left + 60, y: r.top + 20 }; });
  await pg.mouse.move(r0.x, r0.y); await pg.mouse.down(); await pg.mouse.move(r0.x + 300, r0.y, { steps: 5 }); await pg.mouse.up();
  ok('E9UI-22 從名稱區拖曳(平移)放開不會誤釘選', (await pinned()).length === 0);
  await pg.evaluate(() => wvFit());

  // ---- 7. 記住選擇:重新整理後還原 ----
  await pg.click('#wsiglist .wpin[aria-label="釘選 I_StartPB"]');
  await pg.click('#wsiglist .wpin[aria-label="釘選 Q_CV3"]');
  await pg.click('#wsiglist .wpin[aria-label="釘選 Q_CV2"]');
  await pg.click('#wsiglist .wpin[aria-label="釘選 Q_CV1"]');
  await view('pin');
  const memv = await pg.evaluate(() => JSON.parse(localStorage.getItem('plcst.wvsig')));
  ok('E9UI-23 選擇存在 localStorage plcst.wvsig(名稱小寫、檢視、隱藏;搜尋字不存)',
    memv.view === 'pin' && JSON.stringify(memv.pins) === '["i_startpb","q_cv3","q_cv2","q_cv1"]' && JSON.stringify(memv.hide.sort()) === '["i_jampe","steppt"]' && !('q' in memv), JSON.stringify(memv));
  await pg.evaluate(() => document.querySelector('#tab_sim .card:nth-of-type(2)').scrollIntoView({ block: 'start' }));
  await shot('02_wave_pinned_inputs_outputs.png');
  await pg.reload(); await ready();
  await T('gen'); await pg.fill('#code', CONV); await T('sim');
  await pg.evaluate(() => { document.getElementById('batchbox').open = true; });
  await pg.fill('#scan', '100'); await pg.fill('#cycles', '260'); await pg.fill('#events', EVENTS);
  await runBatch();
  L = await lanes();
  ok('E9UI-24 重新整理後再執行:還原「釘選」檢視與 4 條釘選(依釘選順序)', JSON.stringify(L) === '["I_StartPB","Q_CV3","Q_CV2","Q_CV1"]' &&
    (await pg.getAttribute('#wsigbar [data-wv=pin]', 'aria-pressed')) === 'true', L.join(','));
  const seq = await pg.evaluate(() => { const c = lastWave.columns, r = lastWave.rows, at = n => r.findIndex(x => x[c.indexOf(n)]); return { cv3: at('Q_CV3'), cv2: at('Q_CV2'), cv1: at('Q_CV1') }; });
  ok('E9UI-25 4 條同屏對照:按啟動後 CV3 → CV2 → CV1 依序啟動(下游先啟動)', seq.cv3 > 0 && seq.cv3 < seq.cv2 && seq.cv2 < seq.cv1, JSON.stringify(seq));
  await view('all');
  L = await lanes();
  ok('E9UI-26 隱藏的 I_JamPE、stepPT 也還原(全部檢視 18 條)', L.length === 18 && !L.includes('I_JamPE'), String(L.length));
  await pg.click('#wsigall');
  L = await lanes();
  ok('E9UI-27「全部顯示」:清除搜尋與隱藏、回到全部(釘選保留)', L.length === 20 && L[0] === 'I_StartPB' && L[1] === 'Q_CV3' && (await pg.inputValue('#wsigq')) === '', L.slice(0, 4).join(','));

  // ---- 8. 互動模擬與長時程批次共用同一份選擇 ----
  await pg.click('#sim_reset'); await pg.waitForSelector('#io .ior');
  L = await lanes();
  ok('E9UI-28 互動模擬的波形也依釘選排序', L[0] === 'I_StartPB' && L[3] === 'Q_CV1' && L.length === 20, L.slice(0, 4).join(','));
  await pg.click('#sim_step');
  await pg.waitForFunction(() => sim.rows.length >= 2);
  ok('E9UI-29 互動模擬單步後仍維持(每次重畫不重建清單)', (await lanes())[0] === 'I_StartPB');
  await pg.fill('#dur', '2h'); await pg.dispatchEvent('#dur', 'input');
  if (!(await pg.isChecked('#longmode'))) await pg.click('#longmode');
  await view('pin');
  await runBatch();
  const lg = await pg.evaluate(() => ({ long: !!lastWave.long, lanes: wv.lanes.map(l => l.nm) }));
  ok('E9UI-30 長時程批次(2 h、計時器快轉)套用同一份選擇', lg.long && JSON.stringify(lg.lanes) === '["I_StartPB","Q_CV3","Q_CV2","Q_CV1"]', JSON.stringify(lg));
  await pg.fill('#dur', ''); await pg.dispatchEvent('#dur', 'input');
  if (await pg.isChecked('#longmode')) await pg.click('#longmode');

  // ---- 9. 深色主題 ----
  await pg.evaluate(() => setTheme('dark'));
  await pg.evaluate(() => { document.getElementById('wsigsel').open = true; });
  await pg.evaluate(() => document.querySelector('#tab_sim .card:nth-of-type(2)').scrollIntoView({ block: 'start' }));
  const dk = await pg.$eval('#wsiglist .wsig', e => getComputedStyle(e).backgroundColor);
  ok('E9UI-31 深色主題訊號晶片', !/255, 255, 255/.test(dk), dk);
  await shot('03_wave_chips_dark.png');
  await pg.evaluate(() => setTheme('auto'));

  // ---- 10. 清除介面記憶也重設波形選擇 ----
  await pg.evaluate(() => clearMem());
  L = await lanes();
  ok('E9UI-32「設定 → 清除記憶」重設檢視與釘選', L.length === 20 && L[0] === 'I_StartPB' && L[1] === 'I_StopOk' && (await pinned()).length === 0 &&
    (await pg.evaluate(() => localStorage.getItem('plcst.wvsig'))) === null, L.slice(0, 2).join(','));

  // ---- 11. 文件頁:載入範例廠內 SOP ----
  await pg.evaluate(() => fetch('/api/rag/clear', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: '{}' }));
  await T('rag');
  await pg.waitForFunction(() => document.getElementById('ragdocs').textContent.includes('索引是空的'));
  ok('E9UI-33 文件頁顯示索引狀態(空)、範例查詢與試用卡片隱藏', await pg.evaluate(() => document.getElementById('ragqs').hidden && document.getElementById('ragdemo').hidden));
  await pg.click('#ragsamplebtn');
  await pg.waitForFunction(() => !document.getElementById('ragout').hidden && document.getElementById('ragdocs').textContent.includes('SOP-CV-02'));
  const docs = await pg.$$eval('#ragdocs li', es => es.map(e => e.textContent));
  ok('E9UI-34 一鍵載入:已索引文件清單列出 2 份範例文件(5 + 3 個片段,標「範例」)',
    JSON.stringify(docs) === JSON.stringify(['SOP-PLC-01_程式撰寫規範.md5 個片段範例', 'SOP-CV-02_二號輸送線啟停.md3 個片段範例']) &&
    (await pg.textContent('#ragdocs .hint')).startsWith('索引共 8 個片段 · TF-IDF(離線)'), docs.join(' | '));
  const qs = await pg.$$eval('#ragqs button', es => es.map(e => e.textContent));
  ok('E9UI-35 範例查詢晶片 6 個', qs.length === 6 && qs[0] === '急停解除後可以自動再啟動嗎?', qs.join(' | '));
  let out = await pg.innerText('#ragout');
  ok('E9UI-36 自動帶出第一個範例查詢的結果,片段聚焦在命中的規定(含「自動再啟動」)',
    (await pg.inputValue('#ragq')) === qs[0] && out.split('---')[0].includes('自動再啟動'), out.split('\n').slice(0, 3).join(' / '));
  await shot('04_rag_sample_loaded.png');
  await pg.click('#ragqs button[data-q="4"]');
  await pg.waitForFunction(q => document.getElementById('ragq').value === q, qs[4]);
  await pg.waitForFunction(() => document.getElementById('ragout').textContent.includes('連續遮斷'));
  out = await pg.innerText('#ragout');
  ok('E9UI-37 點範例查詢「堵料光電遮斷多久要停機?」→ 第一名 SOP-CV-02、片段含「連續遮斷 5 s」',
    out.split('---')[0].includes('SOP-CV-02_二號輸送線啟停.md') && /連續遮斷 \*\*5 s\*\*/.test(out.split('---')[0]), out.split('\n').slice(0, 2).join(' / '));
  await pg.evaluate(() => document.getElementById('ragout').scrollIntoView({ block: 'center' }));
  await shot('05_rag_query_chip.png');
  await pg.click('#ragsamplebtn');
  await pg.waitForFunction(() => document.getElementById('ragst').textContent.includes('範例已在索引中'));
  ok('E9UI-38 再按一次不重複加入(仍 8 個片段)', (await pg.textContent('#ragdocs .hint')).startsWith('索引共 8 個片段'));

  // ---- 12. 試用:填入範例需求、點位表與情境 ----
  await T('gen'); await pg.fill('#tags', 'x,BOOL,IN,,我的點位'); await T('rag');
  let dlg = null; pg.once('dialog', d => { dlg = d.message(); d.dismiss(); });
  await pg.click('#ragdemobtn'); await pg.waitForTimeout(200);
  ok('E9UI-39 會覆蓋使用者改過的點位表時先確認;取消則不變', dlg && dlg.includes('點位表') && (await pg.inputValue('#tags')) === 'x,BOOL,IN,,我的點位', String(dlg));
  pg.once('dialog', d => d.accept());
  await pg.click('#ragdemobtn');
  await pg.waitForFunction(() => document.getElementById('req').value.includes('SOP-CV-02'));
  await pg.waitForFunction(() => document.getElementById('tagpv').textContent.includes('輸入 8'));
  const demo = await pg.evaluate(() => ({ tab: document.querySelector('#tab_gen').classList.contains('on'), rag: document.getElementById('userag').checked, scn: document.getElementById('usescn').checked,
    steps: JSON.parse(document.getElementById('scn').value).steps.length, pv: document.getElementById('tagpv').textContent }));
  ok('E9UI-40 確認後填入:需求(只寫依 SOP)、點位表(輸入 8 / 輸出 6)、「測試」頁情境 27 步,勾選 RAG 與情境驗證,切到產生頁',
    demo.tab && demo.rag && demo.scn && demo.steps === 27 && demo.pv.includes('輸出 6'), JSON.stringify({ ...demo, pv: demo.pv.slice(0, 40) }));
  await shot('06_rag_demo_filled.png');
  // mock provider(離線):只確認 RAG 片段確實送進產生流程;不是 LLM 評測
  await T('set'); await pg.selectOption('#prov', 'mock'); await pg.fill('#key', ''); await T('gen');
  await pg.uncheck('#usescn');
  await pg.click('#genbtn');
  await pg.waitForFunction("document.getElementById('genst').textContent.includes('完成(') && !document.querySelector('#gentl li.pend')", null, { timeout: 20000 });
  const gst = await pg.textContent('#genst');
  ok('E9UI-41 勾選 RAG 產生(mock 離線)→ 取回 4 個範例 SOP 片段', gst.includes('RAG 片段 4'), gst);
  await pg.check('#usescn');

  // ---- 13. 參考解在「測試」頁通過 SOP 情境 ----
  await T('gen'); await pg.fill('#code', CONV);
  await T('test');
  await pg.evaluate(() => { document.getElementById('tstout').textContent = ''; });
  await pg.click('#tstbtn');
  await pg.waitForFunction("document.getElementById('tstout').textContent.length>0", null, { timeout: 20000 });
  const tout = await pg.textContent('#tstout'), pill = await pg.textContent('#st_tst');
  ok('E9UI-42 依 SOP 撰寫的參考解 examples/sop_conveyor.st 通過 SOP 情境 27/27、CASE 100%', tout.startsWith('PASS · 27/27 步驟') && pill === '✔ 情境 PASS 27/27 · CASE 100%', `${tout.split('\n')[0]} / ${pill}`);
  await pg.evaluate(() => document.querySelector('#tab_test .card').scrollIntoView({ block: 'start' }));
  await shot('07_sop_scenario_pass.png');

  // ---- 14. 重新整理後清單仍在(伺服器端索引);清空 ----
  await pg.reload(); await ready();
  await T('rag');
  await pg.waitForFunction(() => document.getElementById('ragdocs').textContent.includes('SOP-PLC-01'));
  ok('E9UI-43 重新整理後「文件」頁從伺服器讀回已索引文件、範例查詢與試用卡片', await pg.evaluate(() => !document.getElementById('ragqs').hidden && !document.getElementById('ragdemo').hidden));
  await pg.click('#tab_rag button.s:has-text("清空")');
  await pg.waitForFunction(() => document.getElementById('ragdocs').textContent.includes('索引是空的'));
  ok('E9UI-44 清空後清單顯示空、範例查詢與試用卡片隱藏', await pg.evaluate(() => document.getElementById('ragqs').hidden && document.getElementById('ragdemo').hidden && document.getElementById('ragout').hidden));

  // ---- 15. 手機版 ----
  const mctx = await b.newContext({ viewport: { width: 390, height: 844 }, deviceScaleFactor: 2, isMobile: true, hasTouch: true });
  const mp = await mctx.newPage(); mp.on('pageerror', e => errs.push(String(e)));
  await mp.goto(URL0); await ready(mp);
  await mp.evaluate(src => { document.getElementById('code').value = src; document.getElementById('code').dispatchEvent(new Event('input')); }, CONV);
  await mp.evaluate(() => { if (typeof mview === 'function') mview('panel'); });
  await T('sim', mp);
  await mp.evaluate(() => { document.getElementById('batchbox').open = true; });
  await mp.fill('#scan', '100'); await mp.fill('#cycles', '260'); await mp.fill('#events', EVENTS);
  await runBatch(mp);
  await mp.click('#wsigbar [data-wv=out]');
  await mp.evaluate(() => { document.getElementById('wsigsel').open = true; document.getElementById('wsigbar').scrollIntoView({ block: 'start' }); });
  const mo = await mp.evaluate(() => ({ sw: document.documentElement.scrollWidth, cw: document.documentElement.clientWidth, lanes: wv.lanes.length,
    q: document.getElementById('wsigq').getBoundingClientRect().width }));
  ok('E9UI-45 手機版(390 px):訊號列換行、搜尋框可用、頁面不水平捲動、「輸出」6 條', mo.sw <= mo.cw + 1 && mo.lanes === 6 && mo.q >= 110, JSON.stringify(mo));
  await shot('08_wave_filter_mobile.png', mp);
  await T('rag', mp);
  await mp.click('#ragsamplebtn');
  await mp.waitForFunction(() => !document.getElementById('ragout').hidden);
  await mp.evaluate(() => document.getElementById('ragdocs').scrollIntoView({ block: 'start' }));
  const mr = await mp.evaluate(() => ({ sw: document.documentElement.scrollWidth, cw: document.documentElement.clientWidth, n: document.querySelectorAll('#ragdocs li').length }));
  ok('E9UI-46 手機版文件頁:載入範例後清單 2 份、頁面不水平捲動', mr.n === 2 && mr.sw <= mr.cw + 1, JSON.stringify(mr));
  await shot('09_rag_sample_mobile.png', mp);
  await mctx.close();
  await pg.evaluate(() => fetch('/api/rag/clear', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: '{}' }));

  ok('E9UI-47 全程無 JS 例外', errs.length === 0, errs.join(' | ').slice(0, 200));
  await b.close();
  const fail = res.filter(r => !r.pass).length;
  console.log(`\n${res.length - fail}/${res.length} PASS`);
  fs.writeFileSync(S + 'results.json', JSON.stringify(res, null, 1));
  process.exit(fail ? 1 : 0);
})().catch(e => { console.error(e); process.exit(1); });

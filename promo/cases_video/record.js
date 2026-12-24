// 「五個實際案例」影片的場景腳本:每個場景真實操作 Web UI,✔ 都是檢查過畫面狀態才記錄;LLM 沒寫對時字幕照實說明。
//
//   python -m plc_st serve --port 8765 &          # 需要 OPENAI_API_KEY、GEMINI_API_KEY(標示「真實 LLM」的場景會呼叫;金鑰只在伺服器端)
//   NODE_PATH=$(npm root -g) node promo/cases_video/record.js <工作資料夾> [--only c1,c3]
//   cp promo/cases_video/order.json <工作資料夾>/ && python promo/test_video/compose.py <工作資料夾> --states --out x.mp4
//   NODE_PATH=$(npm root -g) CARDS=promo/cases_video/cards.json node promo/test_video/cards.js <工作資料夾>
//   python promo/test_video/compose.py <工作資料夾> --out cases_video.mp4
// 重播的程式(冷凍庫、取出手臂的錯誤)是 docs/eval_cases_20261224/ 裡真實 LLM 的輸出,沒有改寫。
const { Recorder } = require('../test_video/recorder.js');
const fs = require('fs');
const path = require('path');
const ROOT = path.resolve(__dirname, '..', '..') + '/', read = p => fs.readFileSync(ROOT + p, 'utf8');
const C = 'examples/cases/', EV = 'docs/eval_cases_20261224/', WORK = path.resolve(process.argv[2] || '.');
const setTab = (R, t) => R.pg.click(`#nav button[data-t=${t}]`), tab = (R, t) => R.click(`#nav button[data-t=${t}]`, { post: 350 });
const split = (R, p) => R.pg.evaluate(x => setSplit(x), p);
const code = (R, s) => R.pg.evaluate(x => { document.getElementById('code').value = x; document.getElementById('code').dispatchEvent(new Event('input', { bubbles: true })); }, s);
const scn = (R, s) => R.pg.evaluate(x => { document.getElementById('scn').value = x; scnFromJson(true); document.getElementById('tstout').textContent = ''; }, s);
const prof = (R, p) => R.pg.selectOption('#profile', p);
const genIdle = R => R.pg.waitForFunction(() => genCtl === null && document.getElementById('genstop').hidden, null, { timeout: 1200000 });
const testDone = () => /PASS|FAIL|✘/.test(document.getElementById('tstout').textContent);
const fill = async (R, c, o = {}) => { await setTab(R, 'gen'); await R.pg.fill('#req', read(`${C}${c}/${c}.req.txt`)); await R.pg.fill('#tags', read(`${C}${c}/${c}.csv`)); await scn(R, read(`${C}${c}/${c}.scenario.json`)); await prof(R, o.profile); await R.pg.waitForTimeout(500); await R.pg.evaluate(() => { document.activeElement.blur(); ['req', 'tags'].forEach(i => { document.getElementById(i).scrollTop = 0; }); }); };
const tl = R => R.pg.evaluate(() => ({ ok: genTL.length > 0 && genTL[genTL.length - 1].errors === 0, n: genTL.length - 1 }));
const save = async (R, n) => fs.writeFileSync(path.join(WORK, n + '.st'), await R.pg.inputValue('#code'));
const saved = n => { const f = path.join(WORK, n + '.st'); return fs.existsSync(f) ? fs.readFileSync(f, 'utf8') : null; };
// 執行情境,等結果(長時程的等待在成片加速)
const runTest = async (R, max = 2.2) => { await R.click('#tstbtn', { post: 60 }); await R.fast('虛擬 PLC 執行', max, () => R.pg.waitForFunction(testDone, null, { timeout: 60000 })); };
const pass = () => document.getElementById('tstout').innerText.trim().startsWith('PASS');

const SCENES = [
  { id: 'c1', title: '隧道通風:LLM 產生', title_en: 'Tunnel ventilation: generation',
    setup: async R => { await R.reset({ settings: { prov: 'gemini', model: 'gemini-2.5-pro', rounds: '3', userag: false, usescn: true } }); await split(R, 40); await fill(R, 'tunnel', { profile: 'siemens-s7-1200' }); await R.pg.evaluate(() => document.getElementById('req').scrollIntoView({ block: 'center' })); },
    run: async R => {
      R.tc('案例 1', '公路隧道通風', 'Road tunnel ventilation'); await R.cap('CO 濃度決定開幾台風機,每台相隔 5 秒啟動,火警時全開', 'CO level sets the number of fans; starts are 5 s apart; all run on fire alarm'); await R.zoom('#req', { max: 1.5 }); await R.hold(2700); await R.zoom(null);
      await R.scroll('#genbtn', { at: 0.12 }); await R.click('#genbtn'); await R.cap('真實 LLM(gemini-2.5-pro)寫程式,每一輪都用虛擬 PLC 測試', 'A real LLM (gemini-2.5-pro) writes the code; every round is tested on the virtual PLC');
      await R.fast('LLM 產生與修正', 5, () => genIdle(R)); await R.check('產生完整程式', () => /END_PROGRAM/.test(document.getElementById('code').value)); await R.scroll('#gentl'); const r = await tl(R);
      await R.cap(r.ok ? (r.n ? `初稿有錯,自動修正 ${r.n} 輪後 21 步情境通過` : '第一次就通過 21 步情境') : `修正 ${r.n} 輪後仍不通過,照實標示`, r.ok ? (r.n ? `Draft failed; passes all 21 steps after ${r.n} repair round(s)` : 'All 21 steps pass on the first try') : `Still failing after ${r.n} rounds – flagged, not hidden`);
      await R.check(r.ok ? '21 步情境通過' : '未通過照實標示', () => genTL.length > 0); await R.zoom('#gentl', { max: 1.45 }); await R.hold(2600); await R.zoom(null); if (r.ok) await save(R, 'tunnel');
    } },
  { id: 'c1h', title: '隧道通風:保留情境', title_en: 'Tunnel: hold-out scenario',
    setup: async R => { await R.reset({}); await split(R, 34); await prof(R, 'siemens-s7-1200'); await code(R, saved('tunnel') || read(EV + 'tunnel__gemini-2.5-pro.st')); await setTab(R, 'test'); await scn(R, read(C + 'tunnel/tunnel.holdout.json')); await R.pg.waitForTimeout(500); },
    run: async R => {
      R.tc('案例 1', '沒給 AI 看過的測試', 'Hold-out test'); await R.cap('再用一份沒有給 AI 看過的情境測一次,避免只是背答案', 'Test again with a scenario the AI never saw, so it cannot just fit the test'); await R.hold(1500); await runTest(R);
      const ok = await R.pg.evaluate(pass); await R.check(ok ? '保留情境 13 步通過' : '保留情境抓到錯誤', testDone); await R.pg.evaluate(() => document.getElementById('tstout').scrollIntoView({ block: 'center' })); await R.zoom('#tstout', { max: 1.5 }); await R.hold(2600); await R.zoom(null);
    } },
  { id: 'c1r', title: '隧道通風:機架模擬', title_en: 'Tunnel: rack simulation',
    setup: async R => {
      await R.reset({}); await split(R, 25); await prof(R, 'siemens-s7-1200'); await setTab(R, 'gen'); await R.pg.fill('#tags', read(C + 'tunnel/tunnel.csv')); await code(R, saved('tunnel') || read(EV + 'tunnel__gemini-2.5-pro.st')); await setTab(R, 'sim');
      await R.pg.evaluate(async c => { await rkInit(); await rkSetCfg(c); }, JSON.parse(read(C + 'tunnel/rack.json'))); await R.pg.waitForFunction(() => document.getElementById('rkbadge').textContent.startsWith('已綁定')); await R.pg.waitForFunction(() => [...document.querySelectorAll('#rkstage img')].every(i => i.complete && i.naturalWidth > 0)); await R.pg.evaluate(() => { document.getElementById('rkcfgbox').open = false; });
      await R.pg.click('#sim_step'); await R.pg.waitForFunction(() => !sim.busy); for (const n of ['auto_mode', 'fire_ok', 'fan1_ok', 'fan2_ok', 'fan3_ok']) await R.pg.evaluate(x => document.querySelector(`#io .sw[aria-label="${x}"]`).click(), n); await R.ai(10); for (let i = 0; i < 2; i++) await R.pg.evaluate(() => rackZoom(-1)); await R.pg.click('#sim_run');
      const rst = () => R.pg.evaluate(() => document.querySelector('#io .sw[aria-label="reset_pb"]').click()); await R.pg.waitForTimeout(500); await rst(); await R.pg.waitForTimeout(400); await rst(); await R.pg.waitForTimeout(6000);   // 上電時火警接點還沒接通 → 火警模式鎖定,復歸後才回自動
      await R.pg.waitForFunction(() => { const r = sim.rows[sim.rows.length - 1]; return r[sim.cols.indexOf('fire_mode')] === false && r[sim.cols.indexOf('fan1')] === false; });
      await R.pg.evaluate(() => document.getElementById('rackcard').scrollIntoView({ block: 'start' })); await R.pg.waitForTimeout(300); },
    run: async R => {
      const on = i => R.pg.waitForFunction(k => document.querySelector(`#rkstage .rkled[data-ch="cpu:DQ.${k}"]`).classList.contains('on'), i, { timeout: 20000 });
      R.tc('案例 1', 'S7-1200 機架模擬', 'S7-1200 rack simulation'); await R.scroll('#rkwrap', { at: 0.02 }); await R.cap('把 CO 濃度拉到 160 ppm,看輸出燈', 'Drag CO up to 160 ppm and watch the output LEDs'); await R.move('#rkais input[type=range]', { dx: 0.1 }); await R.pg.mouse.down(); for (let i = 1; i <= 14; i++) await R.move('#rkais input[type=range]', { dx: 0.1 + 0.42 * i / 14, ms: 60 }); await R.pg.mouse.up(); await R.ai(160);
      await on(0); await R.check('1 號風機啟動', true); await R.cap('三台風機每 5 秒啟動一台,不會同時起動', 'Three fans start one by one, 5 s apart'); await R.fast('等待分段啟動', 2.4, () => on(1)); await R.check('2 號風機啟動', true); await R.fast('等待分段啟動', 2.4, () => on(2)); await R.check('3 號風機啟動', true); await R.zoom('#rkwrap', { max: 1.3 }); await R.hold(1500); await R.zoom(null);
      await R.cap('拔掉濃度計的線:亮紅燈、故障燈亮,改為固定 2 台', 'Unplug the sensor: red channel, fault lamp, falls back to 2 fans'); await R.click('#rkais button:has-text("斷線")', { post: 300 }); await R.until('斷線 → 固定 2 台', () => { const r = sim.rows[sim.rows.length - 1], v = n => r[sim.cols.indexOf(n)]; return v('fault_lamp') === true && [v('fan1'), v('fan2'), v('fan3')].filter(x => x === true).length === 2; }); await R.zoom('#rkwrap', { max: 1.3 }); await R.hold(2700); await R.zoom(null); await R.pg.evaluate(() => simPause());
    } },
  { id: 'c2', title: '食品殺菌釜', title_en: 'Retort steriliser',
    setup: async R => { await R.reset({}); await split(R, 34); await prof(R, 'rockwell'); await code(R, read(EV + 'retort__gemini-2.5-pro.st')); await setTab(R, 'test'); await scn(R, read(C + 'retort/retort.scenario.json')); await R.pg.waitForTimeout(500); },
    run: async R => {
      R.tc('案例 2', '食品殺菌釜', 'Food retort steriliser'); await R.cap('121 °C 殺菌 15 分鐘,溫度掉下來就暫停累計(程式:gemini-2.5-pro)', '15 min at 121 °C, paused whenever the temperature drops (code by gemini-2.5-pro)'); await R.hold(1500); await runTest(R); await R.check('24 步、52 分鐘批次通過', pass);
      await R.pg.evaluate(() => { const e = [...document.querySelectorAll('#tab_test input')].filter(x => x.offsetParent && x.value.includes('殺菌中斷電')).pop(); e.scrollIntoView({ block: 'center' }); }); await R.cap('殺菌中斷電:重新上電後一定進警報,這一批不能接著做', 'Power loss during sterilising: after restart it must alarm – the batch cannot continue'); await R.hold(3000);
      await R.pg.evaluate(() => document.getElementById('tstcov').scrollIntoView({ block: 'end' })); await R.check('有 CASE 的狀態都走過', () => /100%/.test(document.getElementById('tstcov').innerText) || !/CASE/.test(document.getElementById('tstcov').innerText)); await R.hold(1500);
    } },
  { id: 'c3', title: '冷凍庫:24 小時才看得到的錯誤', title_en: 'Cold room: a bug only 24 h reveals',
    setup: async R => { await R.reset({}); await split(R, 40); await prof(R, 'codesys'); await code(R, read(EV + 'coldroom__gemini-2.5-flash.st')); await setTab(R, 'test'); await scn(R, read(C + 'coldroom/coldroom.scenario.json')); await R.pg.waitForTimeout(500); },
    run: async R => {
      R.tc('案例 3', '冷凍庫除霜', 'Cold room defrost'); await R.cap('規定:壓縮機每累計運轉 6 小時除霜一次(程式:gemini-2.5-flash)', 'Rule: defrost after every 6 h of compressor run time (code by gemini-2.5-flash)'); await R.hold(1800); await runTest(R, 3);
      await R.check('模擬 24 小時,抓到錯誤', () => /FAIL|✘/.test(document.getElementById('tstout').innerText) && /defrost_count/.test(document.getElementById('tab_test').innerText)); await R.pg.evaluate(() => { const e = [...document.querySelectorAll('#tab_test input')].filter(x => x.offsetParent && x.value.includes('自動運轉 24 小時')).pop(); e.scrollIntoView({ block: 'center' }); });
      await R.cap('前 12 步都對,模擬 24 小時才發現只除霜 1 次', 'The first 12 steps pass; only the 24 h run shows a single defrost instead of two'); await R.hold(3400);
      await R.cap('原因:每秒自動重設的計時器會多花掃描週期,6 小時變成 12 小時', 'Cause: a self-restarting 1-s timer loses scans every second – 6 h became 12 h'); await R.pg.evaluate(() => { const c = document.getElementById('code'), i = c.value.search(/t_sec\w*\(|sec\w*\(IN/i); c.scrollTop = Math.max(0, (c.value.slice(0, i).split('\n').length - 8) * parseFloat(getComputedStyle(c).lineHeight)); }); await R.zoom('#editor', { max: 1.6 }); await R.hold(3600); await R.zoom(null);
    } },
  { id: 'c3b', title: '冷凍庫:正確的程式', title_en: 'Cold room: correct program',
    setup: async R => { await R.reset({}); await split(R, 34); await prof(R, 'codesys'); await code(R, read(EV + 'coldroom__gemini-2.5-pro.st')); await setTab(R, 'test'); await scn(R, read(C + 'coldroom/coldroom.scenario.json')); await R.pg.waitForTimeout(500); },
    run: async R => {
      R.tc('案例 3', '冷凍庫除霜', 'Cold room defrost'); await R.cap('換 gemini-2.5-pro 寫的程式,同一份情境再測一次', 'Same scenario, this time with the program written by gemini-2.5-pro'); await R.hold(600); await runTest(R, 3); await R.check('24 小時除霜 2 次,全部通過', pass); await R.pg.evaluate(() => document.getElementById('tstout').scrollIntoView({ block: 'center' })); await R.zoom('#tstout', { max: 1.5 }); await R.hold(2800); await R.zoom(null);
    } },
  { id: 'c4', title: '取出手臂:廠內 SOP', title_en: 'Take-out robot: plant SOP',
    setup: async R => { await R.reset({}); await split(R, 25); await setTab(R, 'rag'); await R.pg.evaluate(() => ragClear()); await R.pg.waitForTimeout(400); await R.pg.evaluate(() => { document.getElementById('toasts').innerHTML = ''; }); },
    run: async R => {
      R.tc('案例 4', '射出機取出手臂', 'Moulding take-out robot'); await R.cap('動作時間、逾時、警報處理都只寫在廠內 SOP,需求裡沒有', 'Timing, timeouts and alarm handling exist only in the plant SOP'); await R.move('#ragfile'); await R.pg.setInputFiles('#ragfile', ROOT + C + 'takeout/SOP-IM-07.md'); await R.hold(700); await R.click('button:has-text("加入索引")'); await R.until('SOP 已加入索引', () => document.getElementById('ragdocs').innerText.includes('SOP-IM-07'));
      await R.type('#ragq', '真空多久沒確認算失敗', { cps: 14 }); await R.click('button:has-text("搜尋")', { post: 200 }); await R.until('查到 1.5 秒與出處', () => /1\.5\s*秒/.test(document.getElementById('ragout').innerText)); await R.zoom('#ragout', { max: 1.45 }); await R.hold(2800); await R.zoom(null);
    } },
  { id: 'c4g', title: '取出手臂:依 SOP 產生', title_en: 'Take-out robot: generation with SOP',
    setup: async R => { await R.reset({ settings: { prov: 'gemini', model: 'gemini-2.5-pro', rounds: '3', userag: true, usescn: true } }); await split(R, 40); await fill(R, 'takeout', { profile: 'mitsubishi' }); const n = await R.pg.evaluate(async () => (await api('/api/rag/status')).total); if (!n) throw new Error('RAG 索引是空的(先錄 c4)'); await R.pg.check('#userag'); await R.pg.evaluate(() => document.getElementById('req').scrollIntoView({ block: 'center' })); },
    run: async R => {
      R.tc('案例 4', '依 SOP 寫程式', 'Code that follows the SOP'); await R.cap('需求只說「依 SOP-IM-07」,其他由文件檢索補上(gemini-2.5-pro)', 'The request only says "follow SOP-IM-07"; retrieval supplies the rest (gemini-2.5-pro)'); await R.hold(2200); await R.scroll('#genbtn', { at: 0.12 }); await R.click('#genbtn'); await R.fast('LLM 產生與修正', 5, () => genIdle(R));
      await R.scroll('#gentl'); const r = await tl(R); await R.cap(r.ok ? (r.n ? `修正 ${r.n} 輪後 19 步情境通過,含真空重試與動作逾時` : '第一次就通過 19 步情境,含真空重試與動作逾時') : `這次修正 ${r.n} 輪仍不通過,照實標示`, r.ok ? (r.n ? `Passes all 19 steps after ${r.n} repair round(s), incl. retry and timeouts` : 'All 19 steps pass on the first try, incl. retry and timeouts') : `Still failing after ${r.n} rounds this time – flagged, not hidden`); await R.check(r.ok ? '19 步情境通過' : '未通過照實標示', () => genTL.length > 0); await R.zoom('#gentl', { max: 1.45 }); await R.hold(2800); await R.zoom(null);
    } },
  { id: 'c4h', title: '取出手臂:保留情境抓到安全錯誤', title_en: 'Take-out robot: hold-out finds a safety bug',
    setup: async R => { await R.reset({}); await split(R, 34); await prof(R, 'mitsubishi'); await code(R, read(EV + 'found/takeout__gemini-2.5-flash__estop.st')); await setTab(R, 'test'); await scn(R, read(C + 'takeout/takeout.scenario.json')); await R.pg.waitForTimeout(500); },
    run: async R => {
      R.tc('案例 4', '保留情境抓到安全錯誤', 'Hold-out finds a safety bug'); await R.cap('另一個模型(gemini-2.5-flash)的程式,給它看過的情境全部通過', 'Another model (gemini-2.5-flash) passes every step it was shown'); await runTest(R, 1.6); await R.check('看過的情境通過', pass); await R.hold(1500); await R.cap('換成沒看過的情境:手臂橫移中按急停', 'Now the unseen scenario: E-stop while the arm is moving'); await scn(R, read(C + 'takeout/takeout.holdout.json')); await R.hold(1100); await runTest(R, 1.6);
      await R.check('抓到:急停時沒有撤銷允許合模', () => /急停時撤銷允許合模/.test(document.getElementById('tab_test').innerText) && !document.getElementById('tstout').innerText.trim().startsWith('PASS')); await R.pg.evaluate(() => document.getElementById('tstout').scrollIntoView({ block: 'center' })); await R.cap('急停按下,程式卻還允許模具合上 —— 這種錯誤不能上機', 'E-stop pressed, yet the mould may still close – this must never reach a machine'); await R.zoom('#tstout', { max: 1.5 }); await R.hold(3200); await R.zoom(null);
    } },
  { id: 'c5', title: '廢水處理:客戶需求 → AI 草稿', title_en: 'Wastewater: request to draft',
    setup: async R => { await R.reset({ settings: { prov: 'openai', model: 'gpt-5.4' } }); await split(R, 25); await setTab(R, 'spec'); await R.pg.waitForFunction(() => document.querySelectorAll('#spreqsel option').length > 1); await R.pg.evaluate(() => { document.getElementById('toasts').innerHTML = ''; }); },
    run: async R => {
      R.tc('案例 5', '食品廠廢水處理', 'Food-plant wastewater'); await R.cap('從客戶寫的六段需求開始,AI 先拆成單元並列出問題', 'Start from six paragraphs by the customer; the AI splits it into units and asks questions'); await R.paste('#spreq', read(C + 'wastewater/request.txt')); await R.pg.evaluate(() => { document.getElementById('spreq').scrollTop = 0; }); await R.zoom('#spreq', { max: 1.5 }); await R.hold(2300); await R.zoom(null); await R.click('#spdraftbtn'); await R.fast('LLM 回應', 2.6, () => R.pg.waitForFunction(() => /草稿完成|✘/.test(document.getElementById('spst').textContent), null, { timeout: 200000 }));
      await R.check('草稿完成', () => document.getElementById('spst').textContent.includes('草稿完成') && sp.res.units.length >= 1); const n = await R.pg.evaluate(() => [sp.res.units.length, document.querySelectorAll('#spqs .spq').length]); await R.scroll('#spqcard', { at: 0.02 }); await R.cap(`拆成 ${n[0]} 個單元,提出 ${n[1]} 個需求沒寫清楚的問題`, `${n[0]} units and ${n[1]} questions about what the request leaves open`); await R.check('列出待確認問題', () => document.querySelectorAll('#spqs .spq').length > 5); await R.hold(2600);
    } },
  { id: 'c5g', title: '廢水處理:簽核後逐一產生', title_en: 'Wastewater: generate from the signed spec',
    setup: async R => {
      await R.reset({ settings: { prov: 'openai', model: 'gpt-5.4', rounds: '3', usescn: true, userag: false } }); await split(R, 25); await prof(R, 'siemens-s7-1200'); await setTab(R, 'spec'); await R.pg.waitForFunction(() => document.querySelectorAll('#spreqsel option').length > 1); await R.pg.evaluate(async s => { await spLoad(s, ''); }, JSON.parse(read(C + 'wastewater/03_final.spec.json'))); await R.pg.waitForFunction(() => sp.res && sp.res.units.length === 4 && sp.chk === sp.rev);
      await R.pg.evaluate(() => document.getElementById('spcheck').scrollIntoView({ block: 'start' })); },
    run: async R => {
      R.tc('案例 5', '簽核後才寫程式', 'Code only after sign-off'); await R.cap('工程師回答 40 題、整理規格並簽核,才開始寫程式', 'The engineer answers 40 questions and signs the spec before any code is written'); await R.check('完整度 100 %、已簽核', () => document.getElementById('sppct').textContent.startsWith('100%') && sp.res.check.signoff.state === 'valid'); await R.hold(2300);
      await R.scroll('#spwsbtn', { at: 0.6 }); await R.click('#spwsbtn', { post: 500 }); await R.pg.waitForFunction(() => wsOn() && ws.pous.length === 5 && document.getElementById('wsbox').offsetParent);
      const U = JSON.parse(read(C + 'wastewater/wastewater_ws.json')).pous; await R.pg.evaluate(s => { s.forEach(([n, t]) => { const p = ws.pous.find(x => x.name === n) || ws.pous[ws.pous.length - 1]; p.scn = t; }); wsRender(); }, U.map(p => [p.name, read(C + 'wastewater/' + p.scenario)]));
      await R.pg.evaluate(() => document.getElementById('wsbox').scrollIntoView({ block: 'start' })); await R.cap('四個單元由 gpt-5.4 逐一寫成功能塊,各自通過測試才繼續', 'gpt-5.4 writes the four units one by one; each must pass its own test'); await R.hold(1500); await R.click('#genbtn');
      await R.fast('LLM 逐一產生與修正', 7, () => R.pg.waitForFunction(() => genCtl === null && !ws.pous.some(p => p.st === 'run'), null, { timeout: 600000 })); const ok = await R.pg.evaluate(() => ws.pous.filter(p => p.st === 'ok').length); await R.scroll('#wsbox');
      await R.cap(ok === 5 ? '四個功能塊與整廠程式全部通過' : `這次 ${ok} / 5 個通過,未通過的停在那一步`, ok === 5 ? 'All four blocks and the complete plant program pass' : `${ok} of 5 pass this time; it stops at the failing one`); await R.check(ok === 5 ? '5 / 5 通過' : '未通過照實標示', () => ws.pous.some(p => p.st !== 'none')); if (ok === 5) await save(R, 'wastewater'); await R.hold(3000);
    } },
  { id: 'c5t', title: '廢水處理:整廠情境與匯出', title_en: 'Wastewater: plant test and export',
    setup: async R => { await R.reset({}); await split(R, 34); await prof(R, 'siemens-s7-1200'); await code(R, saved('wastewater') || read(EV + 'wastewater__gpt-5.4.st')); await setTab(R, 'test'); await scn(R, read(C + 'wastewater/wastewater.scenario.json')); await R.pg.waitForTimeout(500); },
    run: async R => {
      R.tc('案例 5', '整廠情境與匯出', 'Plant test and export'); await R.cap('整廠 20 步:換泵、急停、pH 計斷線、加藥逾時、夜間 8 小時', '20 plant steps: pump changeover, E-stop, broken pH sensor, dosing timeout, 8 h night'); await R.hold(1200); await runTest(R); await R.check('整廠 20 步通過', pass); await R.pg.evaluate(() => document.getElementById('tstout').scrollIntoView({ block: 'center' })); await R.zoom('#tstout', { max: 1.5 }); await R.hold(2300); await R.zoom(null);
      await split(R, 25); await tab(R, 'exp'); await R.pg.waitForFunction(() => document.querySelectorAll('#expcards .xcard').length === 6); await R.scroll('#expcards'); await R.cap('匯出成 TIA Portal 可匯入的 SCL(實機匯入仍要在現場確認)', 'Export SCL for TIA Portal (import on real software still to be confirmed on site)'); await R.click('#expcards .xcard[data-fmt="scl"] button[aria-label^="預覽"]', { post: 300 }); await R.until('SCL 含 FB、DB、OB', () => { const t = document.getElementById('exppv').textContent; return /FUNCTION_BLOCK/.test(t) && /DATA_BLOCK/.test(t) && /ORGANIZATION_BLOCK/.test(t); }); await R.scroll('#exppvbox', { at: 0.3 }); await R.zoom('#exppvbox', { max: 1.45 }); await R.hold(2800); await R.zoom(null);
    } },
];

(async () => {
  const k = process.argv.indexOf('--only'), only = k > 0 ? process.argv[k + 1].split(',') : [];
  if (!process.argv[2]) throw new Error('用法:record.js <工作資料夾> [--only c1,c2]');
  const R = new Recorder({ out: WORK, url: process.env.PLC_URL || 'http://127.0.0.1:8765/', display: process.env.XDISP || ':95' }); await R.start();
  R.ai = v => R.pg.evaluate(x => { const e = [...document.querySelectorAll('#rkais input[type=range]')][0]; e.value = String(x); e.dispatchEvent(new Event('input', { bubbles: true })); e.dispatchEvent(new Event('change', { bubbles: true })); }, v);
  let bad = 0;
  for (const s of SCENES) { if (only.length && !only.includes(s.id)) continue; try { await R.scene(s); } catch (e) { bad++; console.log(`✘ ${s.id} ${String(e.message || e).split('\n')[0]}`); } }
  if (R.errs.length) { console.log('頁面 JS 錯誤:' + R.errs.join(' | ')); bad++; }
  await R.stop(); process.exit(bad ? 1 : 0);
})().catch(e => { console.error(e); process.exit(1); });

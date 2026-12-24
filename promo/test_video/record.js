// 三分鐘功能測試影片:場景腳本。每個場景真實操作 Web UI,✔ 都是檢查過畫面狀態才記錄。
//
//   python -m plc_st serve --port 8765 &          # 需要 OPENAI_API_KEY(TC-01、TC-03 是真實 LLM 呼叫;金鑰只在伺服器端)
//   NODE_PATH=$(npm root -g) node promo/test_video/record.js <工作資料夾> [--only s03,s05]
//   python promo/test_video/compose.py <工作資料夾> --states --out x.mp4 && NODE_PATH=$(npm root -g) node promo/test_video/cards.js <工作資料夾>
//   python promo/test_video/compose.py <工作資料夾> --out test_video.mp4
const { Recorder, sleep } = require('./recorder.js');
const fs = require('fs');
const path = require('path');
const ROOT = path.resolve(__dirname, '..', '..') + '/', read = p => fs.readFileSync(ROOT + p, 'utf8');
const BM = 'plc_st/benchmark_tasks/02_fwd_rev_interlock/', GEO = 'examples/geothermal/';
const ANS = Object.fromEntries(read(GEO + '02_answers.txt').split('\n').map(l => /^(Q\d+): (.*)$/.exec(l)).filter(Boolean).map(m => [m[1], m[2]]));
const tab = (R, t) => R.click(`#nav button[data-t=${t}]`, { post: 350 });
const setTab = (R, t) => R.pg.click(`#nav button[data-t=${t}]`);
const split = (R, p) => R.pg.evaluate(x => setSplit(x), p);
const spec = async (R, id, n) => { await setTab(R, 'spec'); await R.pg.waitForFunction(() => document.querySelectorAll('#spexsel option').length > 1); await R.pg.selectOption('#spexsel', id); await R.pg.click('text=載入範例規格'); await R.pg.waitForFunction(k => sp.res && sp.res.units.length === k && sp.chk === sp.rev, n); };
const ws = async (R, id, last) => { await setTab(R, 'gen'); await R.pg.click('#genmode_w'); await R.pg.waitForFunction(() => document.querySelectorAll('#wsexsel option').length === 3); await R.pg.selectOption('#wsexsel', id); await R.pg.click('#wsexbtn'); await R.pg.waitForFunction(n => ws.pous.length && ws.pous[ws.pous.length - 1].name === n, last); await R.pg.waitForTimeout(500); };
const code = (R, s) => R.pg.evaluate(x => { document.getElementById('code').value = x; }, s);
const genIdle = R => R.pg.waitForFunction(() => genCtl === null && document.getElementById('genstop').hidden, null, { timeout: 120000 });

const SCENES = [
  { id: 's01', title: '客戶需求 → AI 規格草稿', title_en: 'Request to AI draft spec',
    setup: async R => { await R.reset({ settings: { prov: 'openai', model: 'gpt-5.4-mini' } }); await split(R, 25); await setTab(R, 'spec'); await R.pg.waitForFunction(() => document.querySelectorAll('#spreqsel option').length === 2); await R.pg.selectOption('#spreqsel', 'geothermal'); },
    run: async R => {
      R.tc('TC-01', '客戶需求 → 規格草稿', 'Request → draft spec'); await R.cap('從客戶的一段需求文字開始:小型地熱發電機組的輔機', 'Start from plain customer text: auxiliaries of a small geothermal unit'); await R.hold(700);
      await R.click('text=載入範例需求'); await R.until('需求文字已載入', () => document.getElementById('spreq').value.includes('汽水分離器')); await R.zoom('#spreq', { max: 1.55 }); await R.hold(2300); await R.zoom(null);
      await R.cap('AI 拆解單元、列出點位與待確認問題(真實 LLM:gpt-5.4-mini)', 'A real LLM splits it into units and lists open questions'); await R.click('#spdraftbtn');
      await R.fast('LLM 回應', 2.6, () => R.pg.waitForFunction(() => /草稿完成|✘/.test(document.getElementById('spst').textContent), null, { timeout: 120000 }));
      await R.check('草稿完成', () => document.getElementById('spst').textContent.includes('草稿完成') && sp.res.units.length >= 2); await R.scroll('#spsum'); await R.hold(1500);
      await R.cap('沒有寫在需求裡的數值、極性、安全責任,一律改回「待確認」', 'Values not found in the request are reset to TBD – the AI may not invent them'); await R.scroll('#spqcard', { at: 0.02 }); await R.check('列出待確認問題', () => document.querySelectorAll('#spqs .spq').length > 5); await R.hold(2600);
    } },
  { id: 's02', title: '回答問題 → 簽核', title_en: 'Answers and sign-off',
    setup: async R => { await R.reset({}); await split(R, 25); await spec(R, 'geothermal_draft', 4); await R.pg.evaluate(a => { for (const [q, x] of Object.entries(a)) if (q !== 'Q4') { const e = document.getElementById('spq_' + q); e.value = x; e.dispatchEvent(new Event('input', { bubbles: true })); } }, ANS); await R.pg.evaluate(() => document.getElementById('spqcard').scrollIntoView({ block: 'start' })); },
    run: async R => {
      R.tc('TC-02', '回答問題、人工確認', 'Answers and human sign-off'); await R.cap('工程師逐題回答:設定值、接點極性、安全責任', 'The engineer answers: setpoints, contact polarity, safety responsibility'); await R.hold(500);
      await R.type('#spq_Q4', ANS.Q4, { cps: 15 }); await R.hold(500); await R.scroll('#sprefbtn', { at: 0.8 }); await R.click('#sprefbtn'); await R.until('37 題寫回規格', () => /寫回/.test(document.getElementById('sprefst').textContent)); await R.scroll('#spcheck'); await R.hold(700);
      await R.cap('完整度清單指出還缺什麼:例如同一個閥由兩個單元控制', 'The checklist shows what is still wrong, e.g. one valve driven by two units'); await R.zoom('#spcheck', { max: 1.5 }); await R.hold(2700); await R.zoom(null);
      await spec(R, 'geothermal', 4); await R.pg.evaluate(() => document.getElementById('spcheck').scrollIntoView({ block: 'start' })); await R.cap('整理後 100 % 完整;簽核後只要內容改變,簽核立即失效', 'At 100 % it is signed off – any later change invalidates the signature'); await R.check('完整度 100 %', () => document.getElementById('sppct').textContent.startsWith('100%')); await R.hold(1200);
      await R.scroll('#spsign', { at: 0.3 }); await R.check('已簽核', () => sp.res.check.signoff.state === 'valid'); await R.hold(2200);
    } },
  { id: 's03', title: '真實 LLM 產生 + 自動修正', title_en: 'Real LLM with auto-repair',
    setup: async R => { await R.reset({ settings: { prov: 'openai', model: 'gpt-5.4-mini', rounds: '3', userag: false, usescn: true } }); await split(R, 40); await setTab(R, 'gen'); await R.pg.fill('#req', read(BM + 'requirement.md')); await R.pg.fill('#tags', read(BM + 'points.csv')); await R.pg.evaluate(s => { document.getElementById('scn').value = s; scnFromJson(true); }, read(BM + 'scenario.json')); await R.pg.waitForTimeout(500); await R.pg.evaluate(() => document.getElementById('req').scrollIntoView({ block: 'center' })); },
    run: async R => {
      R.tc('TC-03', 'LLM 產生 ST 並自動修正', 'LLM generates and repairs ST'); await R.cap('馬達正逆轉互鎖:需求 + 點位表 + 測試情境', 'Motor forward / reverse interlock: requirement, I/O list and test scenario'); await R.hold(2600);
      await R.scroll('#genbtn', { at: 0.12 }); await R.click('#genbtn'); await R.cap('每一輪都經過靜態檢查與虛擬 PLC 測試,不通過就把錯誤回饋給 LLM', 'Every round is checked and run on the virtual PLC; failures go back to the LLM');
      await R.fast('LLM 產生與修正', 7, () => genIdle(R)); await R.check('產生完整程式', () => /END_PROGRAM/.test(document.getElementById('code').value)); await R.scroll('#gentl'); await R.hold(600);
      const ok = await R.pg.evaluate(() => genTL[genTL.length - 1].errors === 0), n = await R.pg.evaluate(() => genTL.length - 1);
      await R.cap(ok ? (n ? `這次初稿有錯,經 ${n} 輪修正後 14 步情境全部通過` : '這次第一輪就通過 14 步情境') : `這次修正 ${n} 輪後仍有情境不通過`, ok ? (n ? `This time the draft failed; after ${n} repair round(s) all 14 steps pass` : 'This time all 14 scenario steps pass on the first try') : `This time some steps still fail after ${n} repair rounds`); await R.check(ok ? '情境通過' : '未通過照實標示', () => genTL.length > 0); await R.zoom('#gentl', { max: 1.45 }); await R.hold(3200); await R.zoom(null);
      await R.cap('LLM 不保證寫對:沒有通過的程式會照實標示,不會當成完成', 'LLMs are not always right – a failing program is flagged, never reported as done'); await R.hold(3000);
    } },
  { id: 's04', title: '廠內文件檢索(RAG)', title_en: 'Plant documents (RAG)',
    setup: async R => { await R.reset({}); await split(R, 25); await setTab(R, 'rag'); await R.pg.evaluate(() => ragClear()); await R.pg.waitForTimeout(500); },
    run: async R => {
      R.tc('TC-04', '依廠內文件寫程式', 'Code that follows plant SOPs'); await R.cap('把廠內 SOP 與手冊放進索引,產生時 LLM 會照著文件寫', 'Index plant SOPs and manuals – the LLM then writes code that follows them'); await R.hold(700);
      await R.click('#ragsamplebtn'); await R.until('範例 SOP 已建立索引', () => document.querySelectorAll('#ragdocs .ragdl li').length === 2 && !document.getElementById('ragout').hidden); await R.hold(1200);
      await R.cap('查「堵料多久要停機」:找到 SOP 寫的規定與出處', 'Ask how long a jam may last: the rule and its source are found'); await R.pg.evaluate(() => { document.getElementById('ragout').textContent = ''; }); await R.click('#ragqs button:has-text("堵料")');
      await R.until('檢索到停機時間', () => /5\s*(s|秒)/.test(document.getElementById('ragout').innerText)); await R.scroll('#ragq', { at: 0.06 }); await R.zoom('#ragout', { max: 1.5 }); await R.hold(2600); await R.zoom(null);
    } },
  { id: 's05', title: '依規格建立多 POU 工作區', title_en: 'Workspace from the spec',
    setup: async R => { await R.reset({}); await split(R, 30); await ws(R, 'geothermal', 'GeoAux'); await R.pg.evaluate(() => document.getElementById('wsbox').scrollIntoView({ block: 'start' })); },
    run: async R => {
      R.tc('TC-05', '多 POU 逐一驗證', 'Verify each POU'); await R.cap('每個單元一個功能塊,主程式由規格自動接線', 'One function block per unit; the main program is wired from the spec'); await R.hold(3300); await R.click('#genbtn');
      await R.until('5 個 POU 全部通過', () => ws.pous.every(p => p.st === 'ok'), 60000); await R.scroll('#wsbox'); await R.hold(600); await R.cap('單元情境 107 步、整合情境 67 步,模擬 8 小時以上,數秒完成', '107 unit steps and 67 integration steps covering 8 h, done in seconds'); await R.check('單元情境 107 步、整合情境 67 / 67', () => ws.pous[4].res.scenario.passed && ws.pous[4].res.scenario.steps === 67 && ws.pous.slice(0, 4).reduce((n, p) => n + p.res.scenario.steps, 0) === 107); await R.scroll('#wsres', { at: 0.5 }); await R.zoom('#wsres', { max: 1.55 }); await R.hold(3600); await R.zoom(null);
    } },
  { id: 's06', title: '靜態檢查與工控安全規則', title_en: 'Static check and safety rules',
    setup: async R => { await R.reset({}); await split(R, 52); await setTab(R, 'gen'); await code(R, 'PROGRAM Lift\nVAR_INPUT\n  I_EStop : BOOL := TRUE;   // 急停\n  go : BOOL;\nEND_VAR\nVAR st : INT; tMove : TON; unlock : BOOL; END_VAR\nCASE st OF\n  40: tMove(IN := TRUE, PT := T#5s);\n      IF st = 110 THEN unlock := TRUE; END_IF;\n      IF tMove.Q THEN st := 110; END_IF;\n  110: unlock := FALSE;\nEND_CASE;\nEND_PROGRAM\n'); await R.pg.waitForTimeout(1200); },
    run: async R => {
      R.tc('TC-06', '檢查抓出危險寫法', 'Checks catch risky code'); await R.cap('這支程式編譯得過,但上機會出事', 'This program compiles – and would fail on the machine'); await R.zoom('#editor', { max: 1.45 }); await R.hold(2600); await R.zoom(null); await R.click('button:has-text("靜態檢查")'); await R.until('列出安全問題', () => /safety/.test(document.getElementById('chkout').innerText));
      await R.pg.evaluate(() => { document.getElementById('chkout').hidden = false; }); await R.cap('永遠不成立的條件、停不下來的計時器、斷線時當成正常的急停', 'Unreachable condition, stuck timer, E-stop that reads OK when the wire breaks'); await R.hold(700); await R.click('#chkout button.iss', { post: 500 }); await R.check('跳到問題所在行', () => /行 9/.test(document.getElementById('curpos').textContent)); await R.zoom('#chkout', { max: 1.45 }); await R.hold(4200); await R.zoom(null);
    } },
  { id: 's07', title: '虛擬 PLC 互動模擬', title_en: 'Interactive simulation',
    setup: async R => { await R.reset({}); await split(R, 30); await code(R, read(BM + 'reference.st')); await setTab(R, 'sim'); await R.pg.click('#sim_step'); await R.pg.waitForFunction(() => !sim.busy && document.querySelectorAll('#io .sw').length > 2); await R.pg.waitForTimeout(300); },
    run: async R => {
      const sw = n => `#io .sw[aria-label="${n}"]`, last = n => { const r = sim.rows[sim.rows.length - 1]; return r[sim.cols.indexOf(n)]; };
      R.tc('TC-07', '虛擬 PLC 互動模擬', 'Interactive virtual PLC'); await R.cap('不用實機:在虛擬 PLC 上按按鈕、看輸出', 'No hardware needed: press buttons on the virtual PLC and watch the outputs'); await R.hold(500); await R.click('#sim_run', { post: 700 });
      await R.click(sw('fwd_btn'), { post: 300 }); await R.until('正轉輸出 ON', () => sim.rows[sim.rows.length - 1][sim.cols.indexOf('fwd')] === true); await R.hold(500); await R.click(sw('fwd_btn'), { post: 500 });
      await R.cap('正轉中按逆轉:互鎖擋下,兩個接觸器不會同時吸合', 'Press reverse while running forward: the interlock blocks it'); await R.click(sw('rev_btn'), { post: 1200 }); await R.check('逆轉被互鎖擋下', () => { const r = sim.rows[sim.rows.length - 1]; return r[sim.cols.indexOf('rev_btn')] === true && r[sim.cols.indexOf('rev')] === false && r[sim.cols.indexOf('fwd')] === true; }); await R.click(sw('rev_btn'), { post: 300 });
      await R.scroll('#wavebox', { at: 0.22 }); await R.cap('波形記錄每一個掃描週期,可以回放、篩選與釘選訊號', 'The waveform records every scan – replay it, filter and pin signals'); await R.check('波形持續更新', () => sim.run && sim.rows.length > 100); await R.pg.evaluate(() => simPause()); await R.click('button[aria-label="全覽"]', { post: 400 }); await R.hold(2800);
    } },
  { id: 's08', title: '情境測試:互鎖寫錯會被抓到', title_en: 'Scenario test',
    setup: async R => { await R.reset({}); await split(R, 34); await code(R, read(BM + 'reference.st')); await setTab(R, 'test'); await R.pg.evaluate(s => { document.getElementById('scn').value = s; scnFromJson(true); }, read(BM + 'scenario.json')); await R.pg.waitForTimeout(400); },
    run: async R => {
      R.tc('TC-08', '情境測試', 'Scenario test'); await R.cap('設定輸入 → 等待 → 比對輸出;互鎖條件每個掃描週期都檢查', 'Set inputs, wait, compare outputs – interlocks are checked every scan'); await R.hold(900); await R.click('#tstbtn'); await R.until('14 步全部通過', () => document.getElementById('tstout').innerText.trim().startsWith('PASS')); await R.hold(2600);
      await R.cap('把互鎖條件拿掉再測一次', 'Now remove the interlock and test again'); await R.move('#code'); await code(R, read(BM + 'reference.st').replace(/ELSIF NOT fwd AND NOT rev AND NOT wait_lamp THEN/, 'ELSE').replace(/IF fwd_btn AND NOT rev_btn THEN/, 'IF fwd_btn THEN').replace(/ELSIF rev_btn AND NOT fwd_btn THEN/, 'END_IF;\n  IF rev_btn THEN')); await R.pg.evaluate(() => { document.getElementById('code').scrollTop = 160; }); await R.hold(2000); await R.click('#tstbtn');
      await R.until('違反互鎖被抓到', () => document.getElementById('tstout').innerText.includes('正逆轉互鎖')); await R.pg.evaluate(() => document.getElementById('tstout').scrollIntoView({ block: 'center' })); await R.cap('正轉與逆轉同時輸出 —— 指出是第幾個掃描週期', 'Forward and reverse on together – the exact scan is reported'); await R.zoom('#tstout', { max: 1.6 }); await R.hold(3300); await R.zoom(null);
    } },
  { id: 's09', title: 'S7-1200 機架模擬', title_en: 'S7-1200 rack simulation',
    setup: async R => { await R.reset({}); await split(R, 25); await setTab(R, 'sim'); await R.pg.waitForFunction(() => document.querySelectorAll('#rk_cpu option').length > 10); await R.pg.click('#rkempty button:has-text("試用:液位槽範例")'); await R.pg.waitForFunction(() => document.getElementById('rkbadge').textContent.startsWith('已綁定 12')); await R.pg.waitForFunction(() => [...document.querySelectorAll('#rkstage img')].every(i => i.complete && i.naturalWidth > 0)); await R.pg.evaluate(() => { document.getElementById('rkcfgbox').open = false; }); await R.pg.click('#sim_step'); await R.pg.waitForFunction(() => !sim.busy); for (const n of ['I_StopOk', 'I_EStopOk', 'I_LevelLow']) await R.pg.evaluate(x => document.querySelector(`#io .sw[aria-label="${x}"]`).click(), n); await R.pg.click('#sim_run'); await R.pg.waitForTimeout(400); await R.pg.evaluate(() => document.getElementById('rackcard').scrollIntoView({ block: 'start' })); await R.pg.waitForTimeout(300); },
    run: async R => {
      const led = c => `#rkstage .rkled[data-ch="${c}"]`; const ai = async v => { await R.pg.evaluate(x => { const e = [...document.querySelectorAll('#rkais input[type=range]')].pop(); e.value = String(x); e.dispatchEvent(new Event('input', { bubbles: true })); e.dispatchEvent(new Event('change', { bubbles: true })); }, v); };
      R.tc('TC-09', 'S7-1200 機架模擬', 'S7-1200 rack simulation'); await R.cap('燈號就是實際模組的通道:點輸入燈 = 按下按鈕', 'LEDs are the real module channels – click an input LED to press the button'); await R.hold(1000); await R.click(led('cpu:DI.0'), { post: 500 }); await R.until('進料泵輸出燈亮', () => document.querySelector('#rkstage .rkled[data-ch="cpu:DQ.0"]').classList.contains('on')); await R.cap('接觸器回授也由使用者模擬:3 秒內沒有回授就會跳脫', 'Contactor feedback is simulated too – no feedback within 3 s would trip'); await R.click(led('2:DI.2'), { post: 300 }); await R.click(led('cpu:DI.0'), { post: 300 }); await R.check('回授燈亮、沒有警報', () => { const r = sim.rows[sim.rows.length - 1]; return r[sim.cols.indexOf('Q_AlarmLamp')] === false && document.querySelector('#rkstage .rkled[data-ch="2:DI.2"]').classList.contains('on'); }); await R.hold(1500);
      await R.scroll('#rkwrap', { at: 0.02 }); await R.cap('拖曳類比輸入:液位 50 % = 原始值 13824,出料閥跟著開', 'Drag the analog input: 50 % = raw 13824, and the outlet valve opens'); await R.move('#rkais input[type=range] >> nth=-1', { dx: 0.15 }); await R.pg.mouse.down(); for (let i = 1; i <= 16; i++) { await R.move('#rkais input[type=range] >> nth=-1', { dx: 0.15 + (0.5 - 0.15) * i / 16, ms: 60 }); } await R.pg.mouse.up(); await ai(50); await R.hold(500);
      await R.until('50 % → 13824,閥門開', () => { const r = sim.rows[sim.rows.length - 1]; return r[sim.cols.indexOf('AI_Level')] === 13824 && r[sim.cols.indexOf('Q_Valve')] === true; }); await R.hold(2200);
      await R.cap('模擬感測器斷線:通道亮紅燈,程式立即停泵並報警', 'Simulate a broken wire: channel turns red, the pump stops, alarm on'); await R.click('#rkais button:has-text("斷線") >> nth=-1', { post: 300 }); await R.until('斷線 → 停泵、警報', () => { const r = sim.rows[sim.rows.length - 1]; return r[sim.cols.indexOf('Q_Pump')] === false && r[sim.cols.indexOf('Q_AlarmLamp')] === true; }); await R.zoom('#rkwrap', { max: 1.35 }); await R.hold(3000); await R.zoom(null); await R.pg.evaluate(() => simPause());
    } },
  { id: 's10', title: '長時程與多軸', title_en: 'Long runs and multi-axis',
    setup: async R => { await R.reset({}); await split(R, 25); await ws(R, 'lift4', 'Lift4'); await R.pg.click('#genbtn'); await R.pg.waitForFunction(() => ws.pous.every(p => p.st === 'ok'), null, { timeout: 60000 }); await setTab(R, 'test'); await R.pg.waitForTimeout(500); },
    run: async R => {
      R.tc('TC-10', '四柱升降平台、長時程', 'Four-axis lift, long run'); await R.cap('四軸同步升降:38 步情境、21 條設備回授,含 5 小時運轉', 'Four synchronized axes: 38 steps, 21 feedback rules, 5 h of operation'); await R.hold(900); await R.click('#tstbtn'); await R.until('38 / 38 步通過', () => /PASS · 38\/38/.test(document.getElementById('tstout').innerText), 40000); await R.pg.evaluate(() => document.getElementById('tstcov').scrollIntoView({ block: 'end' })); await R.check('狀態覆蓋率 100 %', () => /100%/.test(document.getElementById('tstcov').innerText)); await R.cap('計時器快轉:結果與逐週期執行相同,狀態全部走過', 'Timers are fast-forwarded with identical results; every state is covered'); await R.zoom('#tstout', { max: 1.6 }); await R.hold(2700); await R.zoom(null);
    } },
  { id: 's11', title: '匯出 TIA Portal SCL', title_en: 'Export',
    setup: async R => { await R.reset({}); await split(R, 25); await code(R, read(GEO + 'geothermal.st')); await setTab(R, 'exp'); await R.pg.waitForFunction(() => document.querySelectorAll('#expcards .xcard').length === 6 && document.querySelectorAll('#expasm [data-asmk]').length > 5); await R.pg.waitForTimeout(300); },
    run: async R => {
      R.tc('TC-11', '匯出到廠牌軟體', 'Export to vendor tools'); await R.cap('匯出前逐項確認現場接線與安全責任', 'Confirm wiring and safety responsibilities before export'); await R.hold(700); await R.click('#expasm [data-asmk] >> nth=0', { post: 250 }); await R.click('#expasm [data-asmk] >> nth=1', { post: 250 }); await R.check('檢核卡記錄確認數', () => /^2 \//.test(document.querySelector('#expasm .badge').textContent.trim())); await R.hold(700);
      await R.scroll('#expcards'); await R.cap('五種廠牌格式 ＋ 純 ST;不支援的語法直接說明原因', 'Five vendor formats plus plain ST – unsupported syntax is explained, not hidden'); await R.hold(3200); await R.click('#expcards .xcard[data-fmt="scl"] button[aria-label^="預覽"]', { post: 300 }); await R.until('SCL 含 FB、DB、OB', () => { const t = document.getElementById('exppv').textContent; return /FUNCTION_BLOCK/.test(t) && /DATA_BLOCK/.test(t) && /ORGANIZATION_BLOCK/.test(t); }); await R.scroll('#exppvbox', { at: 0.4 }); await R.cap('轉成 TIA Portal 可匯入的 FB、資料塊與主程式', 'Converted to FB, data blocks and OB for TIA Portal import'); await R.zoom('#exppvbox', { max: 1.5 }); await R.hold(900);
      await R.pg.evaluate(() => { const e = document.getElementById('exppv'), t0 = performance.now(), y = e.scrollHeight - e.clientHeight, f = () => { const t = Math.min(1, (performance.now() - t0) / 1300); e.scrollTop = y * (t < .5 ? 2 * t * t : 1 - 2 * (1 - t) * (1 - t)); if (t < 1) requestAnimationFrame(f); }; f(); }); await R.hold(3300); await R.zoom(null);
    } },
];

(async () => {
  const out = process.argv[2], k = process.argv.indexOf('--only'), only = k > 0 ? process.argv[k + 1].split(',') : [];
  if (!out) throw new Error('用法:record.js <工作資料夾> [--only s01,s02]');
  const R = new Recorder({ out, url: process.env.PLC_URL || 'http://127.0.0.1:8765/' }); await R.start();
  let bad = 0;
  for (const s of SCENES) { if (only.length && !only.includes(s.id)) continue; try { await R.scene(s); } catch (e) { bad++; console.log(`✘ ${s.id} ${String(e.message || e).split('\n')[0]}`); } }
  if (R.errs.length) { console.log('頁面 JS 錯誤:' + R.errs.join(' | ')); bad++; }
  await R.stop(); process.exit(bad ? 1 : 0);
})().catch(e => { console.error(e); process.exit(1); });
module.exports = { SCENES, sleep };

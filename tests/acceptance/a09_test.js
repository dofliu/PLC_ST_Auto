// 第 9 章 情境測試、不變式、覆蓋率、設備回授(手冊 8、8.1 – 8.4)
const { split, code, scenario, runScenario, toasts } = require('./_h.js');
const BM = 'plc_st/benchmark_tasks/02_fwd_rev_interlock/';

module.exports = { area: '情境測試與覆蓋率', order: 9, cases: [
  { id: 'AT-9.1', title: '題庫 BM-02:情境全部通過,互鎖在每個週期檢查', ref: '手冊 8、14',
    steps: ['載入正逆轉互鎖參考程式與情境', '按「執行情境」'], expect: ['PASS,顯示步驟數與檢查數', '不變式(fwd 與 rev 不可同時)每個掃描週期檢查'],
    run: async t => {
      await split(t, 38); await code(t, t.read(BM + 'reference.st')); await scenario(t, t.read(BM + 'scenario.json')); const r = await runScenario(t); t.check('PASS', r.trim().startsWith('PASS')); const inv = (await t.text('#scninv')).trim(); t.check('有全域不變式', /不變式 \d+ 條/.test(inv)); t.actual(`${r.trim().split('\n')[0]};${inv}`);
      await t.shot('09_1_pass', { marks: [['#scntbl', '步驟:設定 → 等待 → 預期'], ['#tstout', '測試結果'], ['#scninv', '每個週期都檢查的不變式']], caption: '情境測試通過' });
    } },
  { id: 'AT-9.2', title: '互鎖寫錯:指出哪個不變式、第幾個週期', ref: '手冊 8',
    steps: ['把參考程式的互鎖條件拿掉(正轉中可直接逆轉)', '執行同一份情境'], expect: ['FAIL,指出違反的不變式與週期、不符的步驟'],
    run: async t => {
      await split(t, 38); const src = t.read(BM + 'reference.st'), bad = src.replace(/ELSIF NOT fwd AND NOT rev AND NOT wait_lamp THEN/, 'ELSE').replace(/IF fwd_btn AND NOT rev_btn THEN/, 'IF fwd_btn THEN').replace(/ELSIF rev_btn AND NOT fwd_btn THEN/, 'END_IF;\n  IF rev_btn THEN'); t.check('已改錯', bad !== src);
      await code(t, bad); await scenario(t, t.read(BM + 'scenario.json')); const r = await runScenario(t); t.actual(r.replace(/\s+/g, ' ').slice(0, 260)); t.check('FAIL', r.includes('FAIL')); t.check('指出違反的不變式與週期', /正逆轉互鎖/.test(r) && /週期/.test(r));
      await t.pg.evaluate(() => document.getElementById('tstout').scrollIntoView({ block: 'center' })); await t.shot('09_2_fail', { marks: [['#tstout', '違反的不變式與不符的步驟']], caption: '互鎖寫錯被抓到' });
    } },
  { id: 'AT-9.3', title: '表格編輯與 JSON 來回,內容不遺失', ref: '手冊 8',
    steps: ['表格新增一步並填寫', '切到 JSON,再切回表格'], expect: ['JSON 出現新步驟,其他欄位(不變式、回授)保留'],
    run: async t => {
      await split(t, 38); await code(t, t.read('examples/brake_lift.st')); await scenario(t, t.read('examples/brake_lift.scenario.json')); const a = await t.pg.evaluate(() => JSON.parse(document.getElementById('scn').value)); await t.pg.click('text=新增步驟'); const n = a.steps.length;
      await t.pg.evaluate(i => { const r = document.querySelectorAll('#scnbody tr')[i].querySelectorAll('input,textarea'); const f = (e, v) => { e.value = v; e.dispatchEvent(new Event('input', { bubbles: true })); e.dispatchEvent(new Event('change', { bubbles: true })); }; f(r[0], '驗收新增'); }, n);
      await t.pg.click('#scnmode_j'); const b = await t.pg.evaluate(() => JSON.parse(document.getElementById('scn').value)); t.check('多一步', b.steps.length === n + 1 && b.steps[n].name === '驗收新增'); t.check('回授規則保留', JSON.stringify(b.feedback) === JSON.stringify(a.feedback)); const canon = o => JSON.stringify(o, (k, v) => v && typeof v === 'object' && !Array.isArray(v) ? Object.fromEntries(Object.entries(v).sort()) : v); t.check('原有步驟內容不變', canon(b.steps.slice(0, n)) === canon(a.steps));
      await t.pg.click('#scnmode_t'); t.check('回到表格仍是 ' + (n + 1) + ' 步', await t.pg.$$eval('#scnbody tr', x => x.filter(r => r.querySelector('input,textarea')).length) >= n + 1); t.actual(`步驟 ${n} → ${b.steps.length};回授規則 ${(a.feedback || []).length} 條保留`);
    } },
  { id: 'AT-9.4', title: 'CASE 狀態覆蓋率:列出沒走到的狀態並可跳到該行', ref: '手冊 8.1',
    steps: ['夾具續作範例,只跑正常流程的情境', '看覆蓋率卡片,點未覆蓋的狀態'], expect: ['情境 PASS 但覆蓋率只有 5/7,列出 RESUME、ALARM', '點一下跳到該分支'],
    run: async t => {
      await split(t, 40); await code(t, t.read('examples/clamp_resume.st')); await scenario(t, t.read('examples/clamp_resume.happy.json')); const r = await runScenario(t), c = (await t.text('#tstcov')).replace(/\s+/g, ' '); t.check('情境 PASS', r.trim().startsWith('PASS')); t.check('覆蓋率 5/7', /5\/7 個標籤 · 71\.4%/.test(c)); t.check('列出 RESUME 與 ALARM', /RESUME/.test(c) && /ALARM/.test(c));
      await t.pg.evaluate(() => { [...document.querySelectorAll('#tstcov button')].find(b => /RESUME/.test(b.textContent)).click(); }); const pos = (await t.text('#curpos')).trim(); t.check('跳到 RESUME 分支', /行 \d+/.test(pos)); t.actual(`${r.trim().split('\n')[0]};${c.slice(0, 150)};${pos}`);
      await t.pg.evaluate(() => document.getElementById('tstcov').scrollIntoView({ block: 'end' })); await t.shot('09_4_coverage', { marks: [['#tstcov', '沒走到的狀態'], ['#editor', '點狀態跳到該分支']], caption: 'CASE 狀態覆蓋率' });
    } },
  { id: 'AT-9.5', title: '設備回授:煞車打開回授由規則模擬,停用規則 = 模擬故障', ref: '手冊 8.2',
    steps: ['升降機煞車範例:Q_Brake → 延遲 → 回授輸入', '執行情境(含停用回授的故障步驟)'], expect: ['回授自動出現,情境通過', '停用回授後程式逾時報警'],
    run: async t => {
      await split(t, 38); await code(t, t.read('examples/brake_lift.st')); await scenario(t, t.read('examples/brake_lift.scenario.json')); const r = await runScenario(t), n = await t.text('#fbn'); t.check('PASS', r.trim().startsWith('PASS')); t.check('回授規則有觸發', /回授 \d+ 條/.test(r) || /設備回授/.test(r)); t.actual(`${r.trim().split('\n').slice(0, 3).join(';').slice(0, 220)};規則 ${n}`);
      await t.pg.evaluate(() => { document.getElementById('fbbox').open = true; document.getElementById('fbbox').scrollIntoView({ block: 'center' }); }); await t.shot('09_5_feedback', { marks: [['#fbtbl', 'PLC 輸出 → 延遲 → 寫回輸入'], ['#fbn', '規則數']], caption: '設備回授規則' });
    } },
  { id: 'AT-9.6', title: '指令列:--require-coverage 讓覆蓋率不足時失敗', ref: '手冊 8.1、13',
    steps: ['同一支程式分別跑正常流程與完整情境'], expect: ['正常流程 exit 1、完整情境 exit 0'],
    run: async t => { const a = t.cli(['test', 'examples/clamp_resume.st', 'examples/clamp_resume.happy.json', '--require-coverage'], { ok: false, lines: 8 }), b = t.cli(['test', 'examples/clamp_resume.st', 'examples/clamp_resume.scenario.json', '--require-coverage'], { lines: 6 }); t.check('正常流程 exit 1', a.code === 1); t.check('完整情境 exit 0', b.code === 0); t.actual(`${a.out.trim().split('\n').slice(-2).join(' ')};${b.out.trim().split('\n').slice(-1)}`); } },
  { id: 'AT-9.7', title: '情境寫錯時先擋下,不會變成沒有檢查的 PASS', ref: '手冊 8.1、18.2',
    steps: ['情境 JSON 把 `expect` 拼成 `expected`', '表格欄位用了全形分號,按「執行情境」與「JSON」'], expect: ['指出不認得的欄位並提示正確名稱', '欄位標紅框、不執行、不切換,原本的內容不變'],
    run: async t => {
      await split(t, 30); await code(t, t.read('examples/motor.st'));
      await scenario(t, { scan_ms: 100, steps: [{ name: '啟動', set: { start: true }, expected: { motor: false } }] }); const m = await runScenario(t); t.check('提示正確欄位名稱', /unknown field 'expected' \(did you mean 'expect'\?\)/.test(m)); t.actual(`① ${m.slice(0, 90)}`);
      await scenario(t, t.read('examples/motor_scenario.json')); const before = await t.pg.inputValue('#scn'); await t.pg.fill('#scnbody input[data-i="1"][data-k="expect"]', 'motor=TRUE；cnt=0'); await t.pg.click('#tstbtn'); await t.pg.click('#scnmode_j'); await t.pg.waitForTimeout(150);
      t.check('仍在表格模式、內容不變、沒有執行', await t.pg.evaluate(b => scn.mode === 'table' && document.getElementById('scn').value === b, before)); const x = await toasts(t); t.check('說明有欄位格式錯誤', /1 個欄位格式錯誤/.test(x)); t.actual(`② ${x.split(' | ')[0]}`);
      await t.shot('09_7_invalid', { scroll: '#scntbl', marks: [['#scnbody input.bad', '紅框:分號要用半形']], caption: '情境表格' });
    } },
  { id: 'AT-9.8', title: '改了程式之後,舊的 PASS 會標示過期', ref: '手冊 8.1',
    steps: ['情境通過後修改程式', '再執行一次'], expect: ['狀態列改為「結果已過期」', '重跑後顯示新的結果'],
    run: async t => {
      await split(t, 34); await code(t, t.read('examples/motor.st')); await scenario(t, t.read('examples/motor_scenario.json')); await runScenario(t); const a = (await t.text('#st_tst')).trim(); t.check('先通過', /PASS/.test(a));
      await code(t, t.read('examples/motor.st').replace('IF stop THEN', 'IF FALSE THEN')); await t.pg.waitForTimeout(150); const b = (await t.text('#st_tst')).trim(); t.check('標示過期', /已過期/.test(b));
      await t.shot('09_8_stale', { marks: [['#st_tst', '狀態列:結果已過期'], ['#tstout', '舊結果變淡並註明']], caption: '改程式之後' }); await runScenario(t); const c = (await t.text('#st_tst')).trim(); t.check('重跑後不通過', /FAIL/.test(c)); t.actual(`${a} → ${b} → ${c}`);
    } },
] };

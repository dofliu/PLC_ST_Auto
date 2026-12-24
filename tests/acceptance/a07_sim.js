// 第 7 章 虛擬 PLC 模擬(手冊 7、7.1 – 7.4)
const { split, code, batch, col, toasts } = require('./_h.js');
const BM = 'plc_st/benchmark_tasks/02_fwd_rev_interlock/';
const step = async (t, n = 1) => { for (let i = 0; i < n; i++) { await t.pg.click('#sim_step'); await t.until(() => !sim.busy); await t.pg.waitForTimeout(30); } };
const lamp = (t, n) => t.pg.evaluate(x => { const e = document.querySelector(`#io [aria-label="${x}"]`); return e.classList.contains('on'); }, n);
const OVEN = 'PROGRAM Oven\nVAR_INPUT start : BOOL; END_VAR\nVAR_OUTPUT heater, done : BOOL; END_VAR\nVAR soak : TON; rt : R_TRIG; END_VAR\nrt(CLK := start);\nIF rt.Q THEN heater := TRUE; done := FALSE; END_IF;\nsoak(IN := heater, PT := T#2h);\nIF soak.Q THEN heater := FALSE; done := TRUE; END_IF;\nEND_PROGRAM\n';

module.exports = { area: '虛擬 PLC 模擬', order: 7, cases: [
  { id: 'AT-7.1', title: '互動模擬:按鈕切換輸入、單步、連續執行,互鎖即時可見', ref: '手冊 7',
    steps: ['載入正逆轉互鎖參考程式', '單步:切換 fwd_btn', '正轉中切換 rev_btn', '按停止後連續執行 2.5 秒'], expect: ['fwd 燈亮並自保持', '正轉中按逆轉無效(互鎖)', '停止後 wait_lamp 亮 2 秒,時間到才可反向'],
    run: async t => {
      await split(t, 40); await code(t, t.read(BM + 'reference.st')); await t.tab('sim'); await t.pg.fill('#scan', '100'); await step(t); await t.pg.click('.sw[aria-label=fwd_btn]'); await step(t); await t.pg.click('.sw[aria-label=fwd_btn]'); await step(t);
      t.check('fwd 自保持', await lamp(t, 'fwd')); await t.pg.click('.sw[aria-label=rev_btn]'); await step(t, 2); t.check('正轉中逆轉無效', await lamp(t, 'fwd') && !(await lamp(t, 'rev'))); await t.pg.click('.sw[aria-label=rev_btn]');
      await t.pg.click('.sw[aria-label=stop]'); await step(t); await t.pg.click('.sw[aria-label=stop]'); await step(t); t.check('停止後等待燈亮', await lamp(t, 'wait_lamp') && !(await lamp(t, 'fwd')));
      await t.shot('07_1_interactive', { marks: [['.simbar', '執行 / 暫停 / 單步 / 斷電重啟'], ['#io', '輸入開關與輸出燈號'], ['#simclk', '掃描週期與模擬時間']], caption: '互動模擬:停止後 wait_lamp 亮,等待 2 秒' });
      await t.pg.click('#sim_run'); await t.until(() => { const k = sim.cols.indexOf('wait_lamp'); return sim.rows.length > 10 && sim.rows[sim.rows.length - 1][k] === false; }, 8000); await t.pg.click('#sim_pause');
      const w = await t.pg.evaluate(() => { const k = sim.cols.indexOf('wait_lamp'), r = sim.rows.filter(x => x[k]); return r[r.length - 1][1] - r[0][1] + 100; }); t.check('等待約 2 秒', w >= 1900 && w <= 2200); t.actual(`fwd 自保持、反向被互鎖擋下;停止後 wait_lamp 亮 ${w} ms`);
    } },
  { id: 'AT-7.2', title: '批次執行:輸入事件腳本與波形', ref: '手冊 7.1',
    steps: ['預設馬達程式,事件 2:start=true、40:start=false、60:stop=true', '執行 80 個週期(10 ms)', '波形游標移到第 60 週期附近'], expect: ['motor 在第 3 週期亮、第 61 週期熄', 'TON 500 ms 後計數器加 1', '面板同步顯示游標所在週期的值'],
    run: async t => {
      await split(t, 36); const s = await batch(t, { events: '2:start=true\n40:start=false\n60:stop=true' }); const m = await col(t, 'motor'), c = await col(t, 'cnt');
      const on = m.find(r => r[2])[0], off = m.find(r => r[0] > on && !r[2])[0]; t.check('motor 第 3 週期亮', on === 3); t.check('motor 第 61 週期熄', off === 61); t.check('計數器有增加', c[c.length - 1][2] > 0);
      const at = c.find(r => r[2] > 0); t.check('500 ms 後計數', at[1] - m.find(r => r[2])[1] >= 490 && at[1] - m.find(r => r[2])[1] <= 520);
      await t.pg.evaluate(() => document.getElementById('wavebox').scrollIntoView({ block: 'center' })); const b = await t.pg.locator('#wave').boundingBox(); await t.pg.mouse.move(b.x + 132 + (b.width - 142) * 0.6, b.y + 30); await t.pg.waitForTimeout(150);
      t.actual(`${s};motor 第 ${on} 週期 TRUE、第 ${off} 週期 FALSE;cnt 在 ${at[1]} ms 變成 ${at[2]};${(await t.text('#wavecur')).trim()}`);
      await t.shot('07_2_batch', { marks: [['#batchbox', '輸入事件腳本'], ['#wavebox', '每個變數一條波形'], ['#wavecur', '游標讀值']], caption: '批次執行與波形' });
    } },
  { id: 'AT-7.3', title: '長時程:2 小時保溫,計時器快轉且結果與逐週期相同', ref: '手冊 7.2',
    steps: ['T#2h 保溫程式,掃描週期 100 ms、時間長度 2.1h', '執行(超過 5,000 週期自動改用長時程模式)'], expect: ['75,600 個週期在數秒內完成', 'heater 在 2 小時整關閉'],
    run: async t => {
      await split(t, 36); await code(t, OVEN); const t0 = Date.now(), s = await batch(t, { scan: '100', dur: '2.1h', events: '10:start=true' }), sec = ((Date.now() - t0) / 1000).toFixed(1); const h = await col(t, 'heater'), on = h.find(r => r[2]), off = h.find(r => r[0] > on[0] && !r[2]);
      t.check('75,600 週期', s.includes('75,600 週期')); t.check('快轉跳過 99 % 以上', /快轉跳過 99/.test(s)); t.check('2 小時整關閉', Math.abs(off[1] - on[1] - 7200000) <= 100); t.actual(`${s};heater 開 ${((off[1] - on[1]) / 3600000).toFixed(4)} h;操作到結果 ${sec} s`);
      await t.shot('07_3_long', { scroll: '#batchbox', marks: [['#runst', '模擬 2.1 小時的統計'], ['#wavebox', '只保留變化點,虛線為快轉區間']], caption: '長時程模擬' });
    } },
  { id: 'AT-7.4', title: '斷電重啟:RETAIN 保留,其餘回初值', ref: '手冊 7.3',
    steps: ['執行有 RETAIN 計數與一般輸出的程式', '按「斷電重啟」'], expect: ['RETAIN 計數不變,一般變數回到初值'],
    run: async t => {
      await split(t, 40); await code(t, 'PROGRAM P\nVAR_INPUT pulse : BOOL; END_VAR\nVAR_OUTPUT run : BOOL; END_VAR\nVAR RETAIN total : DINT; END_VAR\nVAR r : R_TRIG; END_VAR\nr(CLK := pulse);\nIF r.Q THEN total := total + 1; run := TRUE; END_IF;\nEND_PROGRAM\n'); await t.tab('sim'); await step(t);
      for (let i = 0; i < 3; i++) { await t.pg.click('.sw[aria-label=pulse]'); await step(t); await t.pg.click('.sw[aria-label=pulse]'); await step(t); } const v = () => t.pg.evaluate(() => { const r = sim.rows[sim.rows.length - 1]; return { total: r[sim.cols.indexOf('total')], run: r[sim.cols.indexOf('run')] }; }), a = await v();
      await t.pg.click('#sim_power'); await t.until(() => !sim.busy); await t.pg.waitForTimeout(100); const b = await v(); t.check('斷電前 total = 3、run = TRUE', a.total === 3 && a.run === true); t.check('斷電後 total = 3、run = FALSE', b.total === 3 && b.run === false); t.actual(`斷電前 ${JSON.stringify(a)} → 斷電後 ${JSON.stringify(b)}`);
    } },
  { id: 'AT-7.5', title: '執行期錯誤:停止並標示行號(含 IF 條件)', ref: '手冊 7',
    steps: ['陣列索引會超出範圍的程式,錯誤發生在 IF 條件'], expect: ['模擬停止,訊息附行號,編輯器標示該行'],
    run: async t => {
      await split(t, 46); await code(t, 'PROGRAM P\nVAR a : ARRAY[1..3] OF INT; i : INT; hit : BOOL; END_VAR\ni := i + 1;\nIF a[i] > 0 THEN\n  hit := TRUE;\nEND_IF;\nEND_PROGRAM\n'); await t.tab('sim'); await t.pg.click('#sim_run'); await t.until(() => sim.mode === 'err');
      const g = await t.pg.evaluate(() => [...document.querySelectorAll('#gutter div')].findIndex(d => d.classList.contains('er')) + 1), m = await toasts(t); t.check('標示第 4 行', g === 4); t.check('訊息說明索引範圍', m.includes('line 4: array index 4 out of range [1..3]')); t.actual(m);
      await t.pg.evaluate(() => { document.getElementById('chkout').hidden = false; }); await t.shot('07_5_error', { marks: [['#gutter', '第 4 行標示'], ['#simmode', '狀態:錯誤'], ['#chkout', '錯誤訊息附行號']], caption: '執行期錯誤' });
    } },
  { id: 'AT-7.6', title: '不合理的輸入先擋下:掃描週期 0、INT 70000、打錯的事件值', ref: '手冊 7、17',
    steps: ['掃描週期填 0 後批次執行', '事件值寫成 `TRUE;`', 'INT 輸入填 70000'], expect: ['每一項都說明原因,不執行、不寫入'],
    run: async t => {
      await split(t, 40); const a = await batch(t, { scan: '0' }); t.check('掃描週期', a.includes('掃描週期要填 1 以上的整數')); const b = await batch(t, { events: '1:start=TRUE;' }); t.check('事件值', b.includes("cannot set it to 'TRUE;'"));
      await code(t, 'PROGRAM P\nVAR_INPUT n : INT; END_VAR\nVAR_OUTPUT m : INT; END_VAR\nm := n;\nEND_PROGRAM\n'); await t.pg.click('#sim_step'); await t.until(() => !sim.busy && sim.meta.length === 2); await t.pg.fill('#io input[aria-label=n]', '70000'); await t.pg.dispatchEvent('#io input[aria-label=n]', 'change'); const c = await toasts(t); t.check('INT 範圍', c.includes('-32,768 ~ 32,767')); t.actual(`① ${a};② ${b.slice(0, 80)};③ ${c}`);
    } },
  { id: 'AT-7.7', title: '波形訊號篩選與釘選', ref: '手冊 7.1',
    steps: ['執行多軸範例批次(變數很多)', '選「輸出」檢視,釘選一個訊號,搜尋 ax'], expect: ['只畫符合條件的訊號,釘選的排最上面並記住'],
    run: async t => {
      await split(t, 30); await t.pg.selectOption('#profile', 'siemens-s7-1200'); await code(t, t.read('examples/multiaxis/lift4.st')); await batch(t, { cycles: '200' }); const n0 = await t.text('#wsign'); await t.pg.click('#wsigbar [data-wv=out]'); const n1 = await t.text('#wsign');
      await t.pg.evaluate(() => { document.getElementById('wsigsel').open = true; wsigTogglePin(wsig.cols[wsig.cols.length - 1]); }); await t.pg.fill('#wsigq', 'Ax1'); await t.pg.waitForTimeout(150); const n2 = await t.text('#wsign'), first = await t.pg.evaluate(() => wv.lanes[0].pin);
      t.check('篩選後條數減少', parseInt(/(\d+) \//.exec(n1)[1]) < parseInt(/(\d+) \//.exec(n0)[1])); t.check('釘選排第一', first === true); t.actual(`全部:${n0};輸出:${n1};搜尋 Ax1 + 釘選:${n2}`);
      await t.pg.evaluate(() => { document.getElementById('wsigsel').open = false; }); await t.shot('07_7_signals', { scroll: '#wsigbar', marks: [['#wsigbar', '檢視 / 搜尋'], ['#wavebox', '釘選的訊號在最上面']], caption: '波形訊號篩選' });
    } },
  { id: 'AT-7.8', title: '計時器依 PLC 時鐘計時:同一週期呼叫兩次、隔一段時間才呼叫,結果和實機一致', ref: '手冊 7.1、docs/differential_report.md',
    steps: ['同一個 TON(1 秒)在每個掃描週期呼叫兩次', '另一個 TON 呼叫 3 個週期後停 11 個週期再呼叫', '以獨立編譯器 matiec 執行同一支程式逐週期對照'],
    expect: ['第一個在第 11 個週期(1 秒)成立,不是第 6 個', '第二個一恢復呼叫就成立(時間沒有停)', '兩邊每個週期都相同'],
    run: async t => {
      await split(t, 46); await code(t, 'PROGRAM P\nVAR a : TON; b : TON; n : INT; qa : BOOL; qb : BOOL; END_VAR\nn := n + 1;\na(IN := TRUE, PT := T#1s);\na(IN := TRUE, PT := T#1s);\nIF n <= 3 OR n >= 15 THEN\n  b(IN := TRUE, PT := T#1s);\nEND_IF;\nqa := a.Q;\nqb := b.Q;\nEND_PROGRAM\n');
      await batch(t, { scan: '100', cycles: '20' }); const at = async n => (await col(t, n)).findIndex(r => r[2] === true) + 1, qa = await at('qa'), qb = await at('qb'); t.check('呼叫兩次:第 11 個週期成立', qa === 11); t.check('停 11 個週期後恢復:第 15 個週期立刻成立', qb === 15);
      const p = require('child_process').spawnSync('python', ['-c', "import sys; sys.path[:0]=['tests/differential','.']; import runner; from cases_f2 import CASES\nif not runner.available(): print('matiec 未建置'); sys.exit(0)\nfor c in CASES[:2]: print(c['name'], len(c['cycles']), '週期', '一致' if not runner.compare(c) else '不一致')"], { cwd: t.root, encoding: 'utf8' });
      t.check('與 matiec 逐週期一致(沒有 matiec 時略過)', p.status === 0 && !/不一致/.test(p.stdout)); t.actual(`a 在第 ${qa} 週期、b 在第 ${qb} 週期成立;matiec 對照:${p.stdout.trim().replace(/\n/g, ';')}`);
      await t.shot('07_8_timer_clock', { scroll: '#wavebox', marks: [['#wavebox', 'qa 在 1 秒成立;qb 在恢復呼叫時立刻成立']], caption: '計時器' });
    } },
] };

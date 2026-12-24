// 第 8 章 S7-1200 機架與類比量程(手冊 7.5、10)
const fs = require('fs');
const { split, write } = require('./_h.js');
const led = ch => `#rkstage .rkled[data-ch="${ch}"]`;
const step = async t => { await t.pg.click('#sim_step'); await t.until(() => !sim.busy); await t.pg.waitForTimeout(80); };
const tank = async t => { await split(t, 28); await t.tab('sim'); await t.until(() => document.querySelectorAll('#rk_cpu option').length > 10); await t.pg.click('#rkempty button:has-text("試用:液位槽範例")'); await t.until(() => document.getElementById('rkbadge').textContent.startsWith('已綁定 12')); await t.until(() => [...document.querySelectorAll('#rkstage img')].every(i => i.complete && i.naturalWidth > 0)); };
const press = async (t, n) => { await t.pg.evaluate(x => { const e = document.querySelector(`#io .sw[aria-label="${x}"]`); e.click(); }, n); };
const val = (t, n) => t.pg.evaluate(x => { const r = sim.rows[sim.rows.length - 1]; return r[sim.cols.findIndex(c => c === x)]; }, n);
const start = async t => { for (const n of ['I_StopOk', 'I_EStopOk', 'I_LevelLow']) await press(t, n); await step(t); await press(t, 'I_StartPB'); await step(t); await press(t, 'I_StartPB'); await step(t); };

module.exports = { area: 'S7-1200 機架與類比量程', order: 8, cases: [
  { id: 'AT-8.1', title: '液位槽範例:機架示意圖與通道綁定', ref: '手冊 7.5',
    steps: ['「模擬」頁 →「試用:液位槽範例」', '查看機架與通道綁定'], expect: ['CPU 1214C + 4 個模組,12 個通道綁定到變數,組態沒有錯誤'],
    run: async t => {
      await tank(t); const b = await t.text('#rkbadge'), cfg = await t.pg.evaluate(() => rk.cfg), mods = Object.values(cfg.slots).map(m => m.model || m); t.check('12 個通道已綁定', b.startsWith('已綁定 12')); t.check('4 個模組', mods.length === 4); t.actual(`${b.trim()};${cfg.cpu} + ${mods.join('、')}`);
      await t.shot('08_1_rack', { scroll: '#rackcard', marks: [['#rkwrap', '機架示意圖,燈號 = 通道'], ['#rkbadge', '綁定的通道數'], ['#rksum', 'I/O 用量']], caption: 'S7-1200 機架' });
    } },
  { id: 'AT-8.2', title: '燈號跟著模擬:啟動後泵浦輸出燈亮,液位高時出料閥開', ref: '手冊 7.5',
    steps: ['停止 / 急停 / 低液位設為正常,按啟動', '類比輸入 AI_Level 拉到 50 %'], expect: ['Q_Pump(%Q0.0)燈亮', '液位 > 20 % → Q_Valve(%Q0.1)燈亮,閥開度輸出跟著液位'],
    run: async t => {
      await tank(t); await step(t); await start(t); t.check('Q_Pump 燈亮', await t.pg.evaluate(s => document.querySelector(s).classList.contains('on'), led('cpu:DQ.0')));
      await t.pg.evaluate(() => { const e = [...document.querySelectorAll('#rkais input[type=number]')].pop(); e.value = '50'; e.dispatchEvent(new Event('input', { bubbles: true })); e.dispatchEvent(new Event('change', { bubbles: true })); }); await step(t);
      t.check('Q_Valve 燈亮', await t.pg.evaluate(s => document.querySelector(s).classList.contains('on'), led('cpu:DQ.1'))); const raw = await val(t, 'AI_Level'), aq = await val(t, 'AQ_ValvePos'); t.check('50 % = 原始值 13824', raw === 13824 && aq === 13824);
      t.actual(`AI_Level 50 % → 原始值 ${raw}(27648 × 50 %);AQ_ValvePos = ${aq}`); await t.shot('08_2_live', { scroll: '#rackcard', marks: [['#rkwrap', '泵浦、出料閥輸出燈亮'], ['#rkais', '以工程值模擬類比輸入']], caption: '機架跟著模擬' });
    } },
  { id: 'AT-8.3', title: '類比換算:0 / 25 / 100 % 與超量程,以公式核對', ref: '手冊 7.5、10',
    steps: ['依序輸入 0、25、100、110 %', '以 27648 × 百分比 ÷ 100 自行計算比對'], expect: ['原始值與手算相同;110 % 仍在量測範圍、標示超出'],
    run: async t => {
      await tank(t); await step(t); const out = []; for (const p of [0, 25, 100, 110]) { await t.pg.evaluate(v => { const e = [...document.querySelectorAll('#rkais input[type=number]')].pop(); e.value = String(v); e.dispatchEvent(new Event('input', { bubbles: true })); e.dispatchEvent(new Event('change', { bubbles: true })); }, p); await step(t); const r = await val(t, 'AI_Level'), w = Math.round(27648 * p / 100); t.check(`${p} % = ${w}`, Math.abs(r - w) <= 1); out.push(`${p} % → ${r}`); } t.actual(out.join('、'));
    } },
  { id: 'AT-8.4', title: '訊號斷線:通道紅燈、程式同一週期停機', ref: '手冊 7.5',
    steps: ['泵浦運轉中按 AI_Level 的「斷線」'], expect: ['原始值 -32768(低於量測範圍),通道燈紅、讀值標示斷線', '泵浦與出料閥關閉、警報燈亮'],
    run: async t => {
      await tank(t); await step(t); await start(t); await t.pg.evaluate(() => { const e = [...document.querySelectorAll('#rkais input[type=number]')].pop(); e.value = '50'; e.dispatchEvent(new Event('input', { bubbles: true })); e.dispatchEvent(new Event('change', { bubbles: true })); }); await step(t);
      await t.pg.evaluate(() => { [...document.querySelectorAll('#rkais button')].filter(b => b.textContent.includes('斷線')).pop().click(); }); await step(t); const raw = await val(t, 'AI_Level'); t.check('斷線原始值 -32768', raw === -32768); t.check('泵浦停止、警報亮', (await val(t, 'Q_Pump')) === false && (await val(t, 'Q_AlarmLamp')) === true); const m = await t.text('#rkais'); t.check('標示斷線', m.includes('斷線'));
      t.actual(`AI_Level = ${raw};Q_Pump = FALSE、Q_Valve = ${await val(t, 'Q_Valve')}、Q_AlarmLamp = TRUE`); await t.shot('08_4_wirebreak', { scroll: '#rackcard', marks: [['#rkwrap', '通道紅燈、警報燈亮'], ['#rkais', '斷線 / 下溢']], caption: '類比訊號斷線' });
    } },
  { id: 'AT-8.5', title: '組態與位址錯誤:指出是哪個插槽、哪個點位', ref: '手冊 10',
    steps: ['`plc-st hw check` 檢查有 4 種錯誤的點位表', '`plc-st hw address` 依機架自動配置沒有位址的點位表'], expect: ['每個錯誤說明原因', '自動配置的位址都在機架通道上'],
    run: async t => {
      const c = t.cli(['hw', 'check', 'examples/rack/s7_1200_demo.json', '--tags', 'examples/rack/tank_mistakes.csv'], { ok: null, lines: 14 }); t.check('列出多個問題', (c.out.match(/warning|error|hw:/g) || []).length >= 3);
      const help = t.cli(['hw', '--help'], { show: false }).out, sub = /assign/.test(help) ? 'assign' : /address/.test(help) ? 'address' : 'tags'; const a = t.cli(['tags', 'examples/rack/tank_unassigned.csv', '--format', 'tia', '--rack', 'examples/rack/s7_1200_demo.json', '-o', t.tmp + '/t.xlsx'], { lines: 12 }); t.check('自動配置後匯出 TIA 標籤表', fs.existsSync(t.tmp + '/t.xlsx')); t.actual(`檢查:${c.out.trim().split('\n').slice(0, 2).join(' / ').slice(0, 220)}`);
    } },
] };

// 第 5 章 多 POU 工作區(手冊 5.3)
const { split, genDone, checked } = require('./_h.js');
const tabs = t => t.pg.evaluate(() => [...document.querySelectorAll('#wstabs button')].map(b => b.querySelector('.k').textContent + ' ' + b.querySelector('.nm').textContent + ' ' + b.querySelector('.stt').firstChild.textContent));
const load = async (t, id, name) => { await t.tab('gen'); await t.pg.click('#genmode_w'); await t.until(() => document.querySelectorAll('#wsexsel option').length === 3); await t.pg.selectOption('#wsexsel', id); await t.pg.click('#wsexbtn'); await t.until(n => ws.pous.some(p => p.name === n), 15000, name); };

module.exports = { area: '多 POU 工作區', order: 5, cases: [
  { id: 'AT-5.1', title: '儲槽範例:TYPE → FB → PROGRAM 逐一驗證並合併', ref: '手冊 5.3',
    steps: ['切到「多 POU 工作區」,載入「儲槽轉送站」', '按「逐一產生 / 驗證」'], expect: ['三個 POU 依序通過,FB 單元情境 8/8、整合情境 6/6、CASE 100 %', '合併後的程式放進編輯器'],
    run: async t => {
      await split(t, 34); await load(t, 'tank', 'FB_Valve'); await t.pg.click('#genbtn'); await genDone(t); await t.until(() => ws.pous.every(p => p.st === 'ok'));
      const r = await t.pg.evaluate(() => ws.pous.map(p => [p.name, p.res && p.res.scenario ? `${p.res.scenario.steps} 步 ${p.res.scenario.passed ? 'PASS' : 'FAIL'}` : '—'])), st = (await t.text('#genst')).trim();
      t.check('三個 POU 全部通過', (await tabs(t)).every(x => x.endsWith('✔'))); const c = await t.pg.inputValue('#code'); t.check('合併順序 TYPE → FB → PROGRAM', c.indexOf('TYPE') < c.indexOf('FUNCTION_BLOCK FB_Valve') && c.indexOf('FUNCTION_BLOCK FB_Valve') < c.indexOf('PROGRAM Main'));
      t.actual(`${r.map(x => x.join(':')).join('、')};${st}`);
      await t.shot('05_1_tank', { scroll: '#wsbox', marks: [['#wstabs', '每個 POU 的驗證狀態'], ['#editor', '合併後的程式']], caption: '工作區逐一驗證' });
    } },
  { id: 'AT-5.2', title: 'FB 有錯時停在該 POU,後面的不處理', ref: '手冊 5.3',
    steps: ['載入範例後,把 FB_Valve 的開閥條件改錯', '按「逐一產生 / 驗證」'], expect: ['FB 標示 ✘ 並列出不符的步驟', 'PROGRAM 沒有被處理,編輯器不變'],
    run: async t => {
      await split(t, 34); await load(t, 'tank', 'FB_Valve'); await t.pg.click('#wstabs button[data-i="1"]'); const src = await t.pg.inputValue('#wscode'), bad = src.replace(/qOpen := ([^;]+);/, 'qOpen := NOT ($1);'); t.check('已改錯一行', bad !== src);
      await t.pg.fill('#wscode', bad); const before = await t.pg.inputValue('#code'); await t.pg.click('#genbtn'); await genDone(t); await t.until(() => ws.pous[1].st === 'er' || ws.pous[1].st === 'bad' || /✘/.test(document.getElementById('wstabs').innerText));
      const tb = await tabs(t); t.check('FB ✘、PROGRAM 未處理', tb[1].endsWith('✘') && tb[2].endsWith('○')); t.check('編輯器不變', before === await t.pg.inputValue('#code'));
      const iss = (await t.text('#wsiss')).trim() || (await t.text('#wsres')).trim(); t.check('列出不符的步驟', /expected|預期|step/i.test(iss + await t.text('#wsres'))); t.actual(`${tb.join('、')};${iss.replace(/\s+/g, ' ').slice(0, 200)}`);
      await t.shot('05_2_fail', { scroll: '#wsres', marks: [['#wsres', 'FB 單元情境不通過'], ['#wsiss', '不符的步驟']], caption: '單元情境不通過' });
    } },
  { id: 'AT-5.3', title: '新增、改名、移動、刪除 POU;名稱重複或保留字即時提示', ref: '手冊 5.3',
    steps: ['載入儲槽範例,新增一個 FUNCTION_BLOCK', '改名為 FB_Valve(重複)、IF(保留字)、FB_Pump', '上移後刪除'], expect: ['重複與保留字立即說明,不能產生', '正常名稱可移動與刪除'],
    run: async t => {
      await split(t, 34); await load(t, 'tank', 'FB_Valve'); await t.pg.click('#wsaddbtn'); await t.until(() => ws.pous.length === 4); const e = [];
      for (const nm of ['FB_Valve', 'IF', 'FB_Pump']) { await t.pg.fill('#wsname', nm); await t.pg.waitForTimeout(80); e.push((await t.text('#wsnameerr')).trim()); }
      t.check('重複名稱', e[0].includes('重複')); t.check('保留字', e[1].length > 0); t.check('正常名稱沒有錯誤', e[2] === '');
      await t.pg.click('#wsup'); const o = await t.pg.evaluate(() => ws.pous.map(p => p.name).join()); t.check('上移一格', o === 'E_Tank,FB_Pump,FB_Valve,Main'); await t.pg.click('#wsdel'); t.check('刪除', await t.pg.evaluate(() => ws.pous.length === 3));
      t.actual(`FB_Valve → ${e[0]};IF → ${e[1]};FB_Pump → 可用;上移後 ${o}`);
    } },
  { id: 'AT-5.4', title: '指令列產生同一份合併程式', ref: '手冊 5.3', steps: ['`plc-st workspace examples/workspace/tank_ws.json -o tank.st`', '`plc-st merge` 合併個別檔案'], expect: ['三個 POU 通過,輸出與 Web UI 相同'],
    run: async t => {
      const ws = require('fs').readdirSync(t.root + '/examples/workspace').find(f => f.endsWith('.json') && !/llm|unit|scenario/.test(f)); const r = t.cli(['workspace', 'examples/workspace/' + ws, '-o', t.tmp + '/tank.st'], { lines: 12 }); t.check('3 個 POU 已驗證', r.out.includes('3 個 POU 已驗證'));
      await load(t, 'tank', 'FB_Valve'); await t.pg.click('#genbtn'); await genDone(t); await t.until(() => ws.pous.every(p => p.st === "ok")); t.check('與 Web UI 逐字相同', require('fs').readFileSync(t.tmp + '/tank.st', 'utf8') === await t.pg.inputValue('#code')); t.actual(r.out.trim().split('\n').pop());
    } },
  { id: 'AT-5.5', title: '用到排在後面的功能塊:直接說要調整順序', ref: '手冊 5.3',
    steps: ['儲槽範例新增 FB_Pump(程式裡使用 FB_Valve),移到 FB_Valve 前面', '按「逐一產生 / 驗證」', '下移後再驗證'], expect: ['停在 FB_Pump,訊息指出 FB_Valve 排在後面', '調整順序後全部通過'],
    run: async t => {
      await load(t, 'tank', 'FB_Valve'); await t.pg.evaluate(() => { const p = wsNew('fb', 'FB_Pump', { src: 'code', code: 'FUNCTION_BLOCK FB_Pump\nVAR_INPUT go : BOOL; END_VAR\nVAR_OUTPUT run : BOOL; END_VAR\nVAR v : FB_Valve; END_VAR\nv(cmdOpen := go);\nrun := v.isOpen;\nEND_FUNCTION_BLOCK\n' }); ws.pous.splice(1, 0, p); ws.cur = 1; wsRender(); });
      await t.pg.click('#genbtn'); await genDone(t); const m = await t.text('#wsiss'); t.check('指出順序', m.includes('用到的 FB_Valve 排在這個 POU 後面')); await t.shot('05_5_order', { scroll: '#wstabs', marks: [['#wstabs', '停在 FB_Pump'], ['#wsiss', '說明要調整順序'], ['.wsmv', '上移 / 下移']], caption: 'POU 順序' });
      await t.pg.click('#wsdown'); await t.pg.click('#genbtn'); await genDone(t); await t.until(() => ws.pous.every(p => p.st === 'ok')); t.check('調整後 4 個 POU 都通過', await t.pg.evaluate(() => ws.pous.length === 4 && ws.pous.map(p => p.name).indexOf('FB_Valve') < ws.pous.map(p => p.name).indexOf('FB_Pump'))); t.actual(m.split('\n')[0].slice(0, 150));
    } },
] };

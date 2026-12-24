// 第 12 章 綜合範例(手冊 15、16)
const { split, genDone, runScenario } = require('./_h.js');
const load = async (t, id, last) => { await split(t, 28); await t.tab('gen'); await t.pg.click('#genmode_w'); await t.until(() => document.querySelectorAll('#wsexsel option').length === 3); await t.pg.selectOption('#wsexsel', id); await t.pg.click('#wsexbtn'); await t.until(n => ws.pous.length && ws.pous[ws.pous.length - 1].name === n, 15000, last); await t.pg.waitForTimeout(400); };

module.exports = { area: '綜合範例', order: 12, cases: [
  { id: 'AT-12.1', title: '四柱同步升降平台:三個 POU 驗證、38 步整合情境、機架與 SCL', ref: '手冊 15',
    steps: ['工作區範例「四柱同步升降平台」→ 逐一驗證', '「測試」頁再跑一次', '「匯出」頁看 SCL'], expect: ['單元 14/14、整合 38/38、CASE 14/14', '52 點點位表與機架一起套用'],
    run: async t => {
      await load(t, 'lift4', 'Lift4'); await t.pg.click('#genbtn'); await genDone(t, 60000); await t.until(() => ws.pous.every(p => p.st === 'ok')); const s = await t.pg.evaluate(() => ws.pous.map(p => p.res && p.res.scenario ? `${p.name} ${p.res.scenario.steps} 步 ${p.res.scenario.passed ? 'PASS' : 'FAIL'}` : p.name)); t.check('合併 = examples/multiaxis/lift4.st', (await t.pg.inputValue('#code')) === t.read('examples/multiaxis/lift4.st')); await t.shot('12_1_lift4', { scroll: '#wsbox', marks: [['#wstabs', 'TYPE / FB / PROGRAM 全部通過'], ['#wsres', '整合情境 38 步']], caption: '四柱升降平台' });
      await t.tab('test'); const r = await runScenario(t); t.check('整合情境 PASS 38/38', /PASS · 38\/38/.test(r)); await t.tab('sim'); await t.until(() => /已綁定/.test(document.getElementById('rkbadge').textContent)); const b = (await t.text('#rkbadge')).trim(); t.check('機架通道已綁定', /已綁定 52 \/ 62/.test(b)); t.actual(`${s.join('、')};${r.trim().split('\n').slice(0, 3).join(';').slice(0, 200)};機架 ${b}`);
    } },
  { id: 'AT-12.2', title: '地熱輔機:依控制規格驗證、模擬 8 小時、改錯的程式被抓到', ref: '手冊 16',
    steps: ['工作區範例「小型地熱輔機」→ 逐一驗證', '指令列對合併檔套用規格互鎖再測', '把「先停泵才關主汽閥」的錯誤版本拿來測'], expect: ['4 個 FB + 主程式全部通過,模擬 8 h 以上', '錯誤版本不通過'],
    run: async t => {
      await load(t, 'geothermal', 'GeoAux'); await t.pg.click('#genbtn'); await genDone(t, 60000); await t.until(() => ws.pous.every(p => p.st === 'ok')); const s = await t.pg.evaluate(() => ws.pous.map(p => `${p.name} ${p.res.scenario.steps} 步`)); t.check('合併 = geothermal.st', (await t.pg.inputValue('#code')) === t.read('examples/geothermal/geothermal.st')); await t.shot('12_2_geo', { scroll: '#wsbox', marks: [['#wstabs', '四個 FB + 自動接線主程式'], ['#wsres', '整合情境 67 步、模擬 8 小時']], caption: '地熱輔機工作區' });
      const G = 'examples/geothermal/', a = t.cli(['test', G + 'geothermal.st', G + 'geothermal.scenario.json', '--spec', G + '03_final.spec.json', '--require-coverage'], { lines: 9 }); t.check('含規格互鎖 PASS', a.code === 0); const bad = require('./_h.js').write(t, 'bad.st', t.read(G + 'geothermal.st').replace(/(SEP_LEVEL_HIGH_HIGH : \w+ := )85(\.0)?/, '$195$2')); const b = t.cli(['test', bad, G + 'geothermal.scenario.json', '--spec', G + '03_final.spec.json'], { ok: false, lines: 7 }); t.check('設定值 85 → 95 的版本不通過', b.code === 1); t.actual(`${s.join('、')};${a.out.split('\n').find(l => /模擬/.test(l)) || a.out.split('\n')[0]};錯誤版本 exit ${b.code}`);
    } },
] };

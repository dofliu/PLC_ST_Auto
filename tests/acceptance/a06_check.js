// 第 6 章 靜態檢查(手冊 6、6.1 – 6.4)
const { split, code, checked, write } = require('./_h.js');
const issues = t => t.pg.evaluate(() => [...document.querySelectorAll('#chkout .iss')].map(e => e.innerText.trim()));

module.exports = { area: '靜態檢查與廠牌 Profile', order: 6, cases: [
  { id: 'AT-6.1', title: '型別與未宣告變數:指出行號,點一下跳到該行', ref: '手冊 6',
    steps: ['貼上有三種問題的程式', '按「靜態檢查」', '點第一個問題'], expect: ['列出未宣告變數、型別不符(錯誤)與寫入 VAR_INPUT(警告)', '編輯器標示行號並跳到該行'],
    run: async t => {
      await split(t, 50); await code(t, 'PROGRAM P\nVAR_INPUT start : BOOL; END_VAR\nVAR n : INT; run : BOOL; END_VAR\nrun := start AND undefined_x;\nn := start;\nstart := TRUE;\nEND_PROGRAM\n'); const st = await checked(t); await t.pg.evaluate(() => { document.getElementById('chkout').hidden = false; });
      const l = await issues(t); t.check('2 個錯誤、1 個警告', st.includes('2 錯') && st.includes('1 警告')); for (const n of [4, 5, 6]) t.check(`第 ${n} 行有標示`, l.some(x => x.includes(`line ${n}`)));
      await t.pg.click('#chkout button.iss'); const pos = await t.text('#curpos'); t.check('跳到第 4 行', pos.includes('行 4')); t.actual(`${st};${l.slice(0, 3).join(' / ')}`);
      await t.shot('06_1_errors', { marks: [['#gutter', '錯誤行標示'], ['#chkout', '問題清單,點一下跳行']], caption: '靜態檢查' });
    } },
  { id: 'AT-6.2', title: '工控安全規則 safety:永假分支、分支內計時器、危險側預設值', ref: '手冊 6.1',
    steps: ['貼上三種「能編譯但有風險」的寫法並檢查'], expect: ['CASE 分支內不可能成立的條件 → error', '計時器只在分支內呼叫、急停輸入預設 TRUE → 警告'],
    run: async t => {
      await split(t, 50); await code(t, 'PROGRAM Lift\nVAR_INPUT I_EStop : BOOL := TRUE; go : BOOL; END_VAR\nVAR st : INT; tMove : TON; unlock : BOOL; END_VAR\nCASE st OF\n  40: tMove(IN := TRUE, PT := T#5s);\n      IF st = 110 THEN unlock := TRUE; END_IF;\n      IF tMove.Q THEN st := 110; END_IF;\n  110: unlock := FALSE;\nEND_CASE;\nEND_PROGRAM\n');
      const st = await checked(t); await t.pg.evaluate(() => { document.getElementById('chkout').hidden = false; }); const l = (await issues(t)).filter(x => x.includes('safety:'));
      t.check('永假分支為 error', l.some(x => x.startsWith('error') && x.includes('line 6'))); t.check('分支內計時器警告', l.some(x => x.startsWith('warning') && /tMove/.test(x))); t.check('急停預設 TRUE 警告', l.some(x => /I_EStop/.test(x)));
      t.actual(`${st};${l.map(x => x.replace(/\s+/g, ' ').slice(0, 90)).join(' / ')}`); await t.shot('06_2_safety', { marks: [['#chkout', 'safety: 開頭的工控安全提醒']], caption: '工控安全檢查' });
    } },
  { id: 'AT-6.3', title: '方言警告隨 Profile 改變', ref: '手冊 6',
    steps: ['同一支程式依序選 iec、siemens-s7-1200、rockwell'], expect: ['iec 0 警告;rockwell 提示沒有 TON、TIME 常數等差異'],
    run: async t => {
      await split(t, 50); await code(t, t.read('examples/motor.st')); const out = {};
      for (const p of ['iec', 'siemens-s7-1200', 'rockwell']) { await t.pg.selectOption('#profile', p); await t.pg.waitForTimeout(150); out[p] = await checked(t); }
      const l = await issues(t); t.check('iec 0 錯 0 警告', /0 錯 \/ 0 警告/.test(out.iec)); t.check('rockwell 有方言警告', !/ 0 警告/.test(out.rockwell) && l.some(x => /Logix/.test(x))); t.actual(Object.entries(out).map(([k, v]) => `${k}:${v}`).join(';') + `;例:${l.find(x => /Logix/.test(x)).slice(0, 100)}`);
    } },
  { id: 'AT-6.4', title: '列舉型別:寫錯狀態名稱會被抓到', ref: '手冊 6.2',
    steps: ['CASE 標籤寫成不存在的列舉成員', '改正後重新檢查'], expect: ['指出不是列舉成員', '改正後 0 錯誤'],
    run: async t => {
      const src = 'TYPE E_Step : (IDLE := 0, RUN := 10, FAULT := 99); END_TYPE\nPROGRAM P\nVAR_INPUT go : BOOL; END_VAR\nVAR seq : E_Step; END_VAR\nCASE seq OF\n  IDLE: IF go THEN seq := RUN; END_IF;\n  RUNN: seq := IDLE;\nEND_CASE;\nEND_PROGRAM\n';
      await split(t, 50); await code(t, src); const a = await checked(t), l = await issues(t); t.check('抓到 RUNN', l.some(x => x.startsWith('error') && x.includes('RUNN'))); await code(t, src.replace('RUNN:', 'RUN:')); const b = await checked(t); t.check('改正後 0 錯', b.includes('0 錯')); t.actual(`${a} → ${l.find(x => x.includes('RUNN')).slice(0, 110)};改正後 ${b}`);
    } },
  { id: 'AT-6.5', title: '輸出位址重疊、FB 實例陣列索引越界', ref: '手冊 6、6.3',
    steps: ['檢查兩支程式:%QW0 與 %QX0.1 都被寫入;實例陣列用到不存在的索引'], expect: ['兩者都是 error,並說明原因'],
    run: async t => {
      const a = write(t, 'overlap.st', 'PROGRAM P\nVAR\n  Q_State AT %QW0 : INT;\n  Q_Pump2 AT %QX0.1 : BOOL;\nEND_VAR\nQ_State := 90;\nQ_Pump2 := FALSE;\nEND_PROGRAM\n'), b = write(t, 'arr.st', 'PROGRAM P\nVAR t : ARRAY[1..3] OF TON; END_VAR\nt[4](IN := TRUE, PT := T#1s);\nEND_PROGRAM\n');
      const r1 = t.cli(['check', a], { ok: false, lines: 5 }), r2 = t.cli(['check', b], { ok: false, lines: 5 }); t.check('位址重疊為 error', /error/.test(r1.out) && /Q_Pump2/.test(r1.out)); t.check('索引越界為 error', /error/.test(r2.out) && /4/.test(r2.out)); t.actual(`${r1.out.split('\n')[0].slice(0, 130)};${r2.out.split('\n')[0].slice(0, 100)}`);
    } },
  { id: 'AT-6.6', title: '指令列 check 的結束代碼可用於自動化', ref: '手冊 6、13',
    steps: ['檢查正確的範例、檢查有錯的程式、檢查截斷的程式'], expect: ['0、1、1;截斷的程式說明缺少 END_PROGRAM'],
    run: async t => { const g = t.cli(['check', 'examples/motor.st'], { lines: 3 }), f = write(t, 'cut.st', 'PROGRAM P\nVAR a : BOOL; END_VAR\na := TRUE;\n'), c = t.cli(['check', f], { ok: false, lines: 4 }); t.check('正確範例 exit 0', g.code === 0); t.check('截斷 exit 1 並說明', c.code === 1 && c.out.includes('END_PROGRAM')); t.actual(`exit ${g.code} / ${c.code};${c.out.trim().slice(0, 140)}`); } },
  { id: 'AT-6.7', title: 'IEC 合法寫法都接受;宣告初值、引數、運算的型別錯誤逐行指出', ref: '手冊 6',
    steps: ['貼上用到位置引數、宣告初值、不照順序的具名引數、`CONTINUE`、`&`、`TIME * REAL` 的程式', '再貼上六行各有一個型別錯誤的程式'],
    expect: ['第一支 0 錯 0 警告,而且執行結果正確', '第二支每一行各列一個錯誤'],
    run: async t => {
      await split(t, 58);
      const GOOD = 'PROGRAM P\nVAR\n  t1 : TON := (PT := T#300ms);\n  t2 : TON;\n  x : INT := 50; y : INT; i : INT; k : INT;\n  a : BOOL := 1; q : BOOL;\n  d : TIME; f : REAL := 1.5;\nEND_VAR\nt1(IN := TRUE);\nt2(TRUE, T#200ms);\ny := LIMIT(IN := x, MN := 0, MX := 10);\nq := a & t2.Q;\nd := T#10s * f;\nk := 0;\nFOR i := 1 TO 5 DO\n  IF i = 3 THEN CONTINUE; END_IF;\n  k := k + 1;\nEND_FOR;\nEND_PROGRAM\n';
      await code(t, GOOD); const s1 = await checked(t); t.check('合法寫法:0 錯 0 警告', /0 錯 \/ 0 警告/.test(s1)); const f = write(t, 'good.st', GOOD), r = t.cli(['run', f, '--cycles', '40'], { lines: 3 }); t.check('執行結果:y = 10、k = 4、q = TRUE、d = 15 s', /,10,\d+,4,True,True,15000,1\.5/.test(r.out)); t.actual(`① ${s1};最後一列 ${r.out.trim().split('\n').pop()}`);
      const BAD = "PROGRAM P\nVAR\n  a : INT := 'abc';\n  b : TIME := 5000;\n  c : ARRAY[0..1] OF INT := [1, 2, 3];\n  t : TON; s : STRING; w : WORD; r : REAL; ok : BOOL;\nEND_VAR\nt(IN := TRUE, PT := 5000);\nok := s = 1;\nw := w AND r;\nt.Q := TRUE;\nEND_PROGRAM\n";
      await code(t, BAD); const s2 = await checked(t); await t.pg.evaluate(() => { document.getElementById('chkout').hidden = false; }); const m = await t.text('#chkout'), lines = ['3', '4', '5', '8', '9', '10', '11'].filter(n => new RegExp(`error line ${n}\\b`).test(m)); t.check('七個錯誤各在自己的行', lines.length === 7); t.actual(`② ${s2}`);
      await t.shot('06_7_types', { marks: [['#gutter', '有錯的行'], ['#chkout', '每行一個說明,點一下跳到該行']], caption: '型別檢查' });
    } },
] };

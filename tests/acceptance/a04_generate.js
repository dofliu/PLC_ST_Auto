// 第 4 章 LLM 產生 ST(手冊 4、5.1、5.2、14)。離線流程用 mock provider(不是真實 LLM,「實際」會註明);
// AT-4.5 / 4.6 是真實 API 呼叫,金鑰由伺服器的環境變數提供,測試與報告都不接觸金鑰內容。
const { split, genDone } = require('./_h.js');
const BM = 'plc_st/benchmark_tasks/02_fwd_rev_interlock/';
const setup = async (t, o) => { await t.tab('set'); for (const [k, v] of Object.entries(o)) k === 'prov' ? await t.pg.selectOption('#prov', v) : await t.pg.fill('#' + k, String(v)); await t.tab('gen'); };
const fillBM = async t => { await t.pg.fill('#req', t.read(BM + 'requirement.md')); await t.pg.fill('#tags', t.read(BM + 'points.csv')); await t.pg.evaluate(s => { document.getElementById('scn').value = s; scnFromJson(true); }, t.read(BM + 'scenario.json')); await t.pg.check('#usescn'); };
const info = t => t.pg.evaluate(() => ({ rounds: genTL.length - 1, errs: genTL.map(x => x.errors), head: document.querySelector('#gentl .tlhead').innerText.replace(/\s+/g, ' ') }));

async function real(t, prov, model, shot) {
  await split(t, 42); await setup(t, { prov, model, rounds: 3 }); await fillBM(t); await t.pg.click('#genbtn'); await genDone(t, 150000);
  const st = (await t.text('#genst')).trim(), e = await t.pg.isVisible('#genout') ? (await t.text('#genout')).trim() : '';
  t.check('真實 API 呼叫完成,沒有服務錯誤', st.includes('完成')); const r = await info(t), c = await t.pg.inputValue('#code');
  t.check('回報 token 用量', /tokens 輸入 [\d,]+ \/ 輸出 [\d,]+/.test(r.head)); t.check('產生完整的 PROGRAM', /PROGRAM[\s\S]+END_PROGRAM/.test(c));
  const f = require('./_h.js').write(t, 'out.st', c), chk = t.cli(['check', f], { ok: null, lines: 4 }), tst = t.cli(['test', f, BM + 'scenario.json'], { ok: null, lines: 6 });
  // 模型的輸出不固定:驗收的是「工具的判定正確」—— 介面說通過 / 未通過,要和指令列獨立重跑的結果一致;模型本身的結果如實寫在「實際」
  // 介面多檢查一項指令列沒有的:點位表的名稱 / 型別 / 位址(訊息以 tag table: 開頭)
  const passed = r.errs[r.errs.length - 1] === 0, both = chk.code === 0 && tst.code === 0, tagOnly = await t.pg.evaluate(() => { const e = genTL[genTL.length - 1].issues.filter(i => i.severity === 'error'); return e.length > 0 && e.every(i => i.msg.startsWith('tag table:')); });
  t.check('介面的判定與指令列重跑(檢查 + 情境)一致', passed ? both : !both || tagOnly);
  t.actual(`${prov} ${model}:${r.head};初稿錯誤 ${r.errs[0]} 個 → 修正 ${r.rounds} 輪 → ${chk.code !== 0 ? '**靜態檢查仍有錯誤**,介面標示未通過' : tst.code === 0 ? '情境通過' : '**情境仍不通過**,介面標示未通過:' + tst.out.split('\n').filter(l => l.startsWith('FAIL')).join('、')}`);
  await t.shot(shot, { scroll: '#gentl', marks: [['#gentl .tlhead', '模型、耗時與 token 用量'], ['#gentl .tl', '每一輪的檢查結果'], ['#editor', '產生的程式']], caption: `真實 LLM(${model})` });
  return e;
}

module.exports = { area: 'LLM 產生與自動修正', order: 4, cases: [
  { id: 'AT-4.1', title: '初稿 → 檢查 → 自動修正 → 差異比較(離線示範)', ref: '手冊 5.2',
    steps: ['「設定」選 mock(離線示範)', '用預設需求按「產生 ST」'], expect: ['初稿有未宣告變數 → 修正 1 輪後通過', '時間軸列出每輪錯誤與耗時,差異標出新增的宣告'],
    run: async t => {
      await split(t, 42); await setup(t, { prov: 'mock' }); await t.pg.click('#genbtn'); await genDone(t); const r = await info(t);
      t.check('情境驗證使用預設勾選', await t.pg.isChecked('#usescn')); t.check('初稿有錯、修正 1 輪後 0 錯', r.errs.length === 2 && r.errs[0] > 0 && r.errs[1] === 0); const d = await t.text('#gendiff'); t.check('差異顯示新增 alarm_lamp 宣告', /\+\s*alarm_lamp : BOOL/.test(d.replace(/\n/g, ' ')) || d.includes('alarm_lamp : BOOL'));
      t.actual(`mock provider(離線示範,不是真實 LLM):每輪錯誤數 ${r.errs.join(' → ')};${(await t.text('#gendiffh')).trim()}`);
      await t.shot('04_1_repair', { scroll: '#gentl', marks: [['#gentl .tl', '初稿 → 第 1 輪修正'], ['#gendiff', '修正前後差異']], caption: '自動修正流程' });
    } },
  { id: 'AT-4.2', title: '產生中按「停止」:保留已完成的輪次', ref: '手冊 5.2',
    steps: ['Provider mock、Model `demo-slow`(每次呼叫延遲 0.8 秒)', '初稿完成後按「停止」'], expect: ['立即停止,顯示保留的輪數', '可以馬上再產生一次'],
    run: async t => {
      await split(t, 42); await setup(t, { prov: 'mock', model: 'demo-slow' }); await t.pg.click('#genbtn'); await t.until(() => document.querySelectorAll('#gentl li:not(.pend)').length === 1); await t.pg.click('#genstop'); await t.until(() => /已停止/.test(document.getElementById('genst').textContent));
      const s = (await t.text('#genst')).trim(); t.check('保留 1 輪', s.includes('保留 1 輪')); await t.shot('04_2_stop', { scroll: '#genbtn', marks: [['#gentl .tlhead', '標示已停止'], ['#genst', '保留的輪數']], caption: '停止產生' });
      await t.pg.click('#genbtn'); await genDone(t); t.check('可再次產生', (await t.text('#genst')).includes('完成')); t.actual(`${s};再產生一次:${(await t.text('#genst')).trim()}(mock)`);
    } },
  { id: 'AT-4.3', title: '平台規則隨 Profile 改變', ref: '手冊 5.2、6',
    steps: ['分別以 iec、siemens-s7-1200、rockwell 產生', '看時間軸的平台規則徽章'], expect: ['iec 沒有平台規則;S7-1200 與 Rockwell 顯示規則條數與內容'],
    run: async t => {
      await split(t, 42); await setup(t, { prov: 'mock' }); const out = [];
      for (const p of ['iec', 'siemens-s7-1200', 'rockwell']) { await t.pg.selectOption('#profile', p); await t.pg.click('#genbtn'); await genDone(t); out.push(await t.pg.evaluate(() => { const b = [...document.querySelectorAll('#gentl .badge')].find(x => /平台規則/.test(x.textContent)); return b ? b.textContent.trim() + '|' + b.title.split('\n').length : ''; })); }
      t.check('iec 沒有平台規則', out[0] === ''); t.check('S7-1200 有規則', /siemens-s7-1200 平台規則 \d+ 條/.test(out[1])); t.check('Rockwell 9 條', out[2].startsWith('rockwell 平台規則 9 條')); t.actual(`iec:無;${out[1].split('|')[0]};${out[2].split('|')[0]}`);
    } },
  { id: 'AT-4.4', title: '情境 JSON 打錯字:先提示使用者,不呼叫 LLM', ref: '手冊 5.2、8',
    steps: ['「測試」頁情境留下不完整的 JSON', '按「產生 ST」(勾選以情境驗證)'], expect: ['說明情境哪裡有錯', '沒有消耗 LLM 修正輪'],
    run: async t => {
      await split(t, 42); await setup(t, { prov: 'mock' }); await t.pg.evaluate(() => { scnMode('json'); document.getElementById('scn').value = '{"steps": [{"set": {"start": true}, "ms": 100, "expect": '; }); await t.pg.click('#genbtn'); await genDone(t);
      const m = (await t.text('#genout')).trim() + (await t.text('#genst')).trim(); t.check('說明情境 JSON 有錯', /JSON/.test(m)); t.check('時間軸沒有任何一輪', await t.pg.evaluate(() => genTL.length === 0)); t.actual(m.slice(0, 160));
    } },
  { id: 'AT-4.5', title: '真實 LLM(OpenAI):題庫 BM-02 正逆轉互鎖,由需求 + 點位表 + 情境產生', ref: '手冊 14',
    steps: ['Provider openai、Model `gpt-5.4-mini`、修正 3 輪', '帶入 BM-02 需求、點位表與情境,按「產生 ST」', '以指令列再檢查一次並跑情境'], expect: ['真實 API 完成並回報 token 用量', '產生完整的 PROGRAM', '介面顯示的通過 / 未通過,與指令列重跑檢查、情境(含逐週期互鎖)相同;模型沒寫對時照實標示'],
    run: t => real(t, 'openai', 'gpt-5.4-mini', '04_5_openai') },
  { id: 'AT-4.6', title: '真實 LLM(Gemini):同一題', ref: '手冊 14',
    steps: ['Provider gemini、Model `gemini-2.5-flash`,其餘同上'], expect: ['同上'],
    run: t => real(t, 'gemini', 'gemini-2.5-flash', '04_6_gemini') },
  { id: 'AT-4.7', title: '錯誤的金鑰與自訂 Base URL:訊息清楚,伺服器的金鑰不外送', ref: '手冊 4',
    steps: ['填一個錯誤的 OpenAI 金鑰後產生', '清空金鑰、填自訂 Base URL 後產生'], expect: ['顯示服務端的 401 說明,畫面沒有完整金鑰', '自訂 Base URL 沒有金鑰 → 拒絕並說明,不使用環境變數的金鑰'],
    run: async t => {
      await split(t, 42); await setup(t, { prov: 'openai', model: 'gpt-5.4-mini', key: 'sk-invalid-key-for-test-000000' }); await t.pg.click('#genbtn'); await genDone(t, 40000); const a = (await t.text('#genout')).trim();
      t.check('顯示 HTTP 401', a.includes('401')); t.check('不顯示完整金鑰', !a.includes('sk-invalid-key-for-test-000000'));
      await setup(t, { key: '', base: 'http://127.0.0.1:9/v1' }); await t.pg.click('#genbtn'); await genDone(t, 20000); const b = (await t.text('#genout')).trim(); t.check('自訂網址需要自己的金鑰', b.includes('伺服器環境變數的金鑰只會送到官方網址'));
      t.actual(`錯誤金鑰:${a.slice(0, 110)};自訂 Base URL:${b.slice(0, 90)}`); await t.shot('04_7_key', { scroll: '#genbtn', marks: [['#genout', '拒絕把伺服器金鑰送到自訂網址']], caption: '金鑰保護' });
    } },
  { id: 'AT-4.8', title: '編輯器原本的程式可以還原;重新整理後需求與點位表還在', ref: '手冊 5、2',
    steps: ['編輯器放一段自己改過的程式,按「產生 ST」', '按時間軸的「還原原本的程式」', '重新整理頁面'], expect: ['產生後可以換回原本的程式', '需求文字與點位表保留'],
    run: async t => {
      await split(t, 42); await setup(t, { prov: 'mock' }); const mine = '(* 現場改過的程式 *)\nPROGRAM Mine\nVAR_INPUT a : BOOL; END_VAR\nVAR_OUTPUT q : BOOL; END_VAR\nq := a;\nEND_PROGRAM\n';
      await t.pg.fill('#req', '按 start 馬達運轉,按 stop 停止(現場版)'); await t.pg.fill('#tags', 'name,type,direction,comment\nstart,BOOL,IN,啟動\nstop,BOOL,IN,停止\nmotor,BOOL,OUT,馬達\n'); await require('./_h.js').code(t, mine); await t.pg.uncheck('#usescn'); await t.pg.click('#genbtn'); await genDone(t);
      t.check('編輯器換成產生的程式', (await t.pg.inputValue('#code')) !== mine); await t.shot('04_8_restore', { scroll: '#gentl', marks: [['#gentl .edback', '換回原本的程式'], ['#gentl .tl', '產生的每一輪']], caption: '還原原本的程式' });
      await t.pg.click('#gentl .edback'); t.check('換回原本的程式', (await t.pg.inputValue('#code')) === mine); await t.pg.waitForTimeout(600); await t.pg.reload(); await t.until(() => document.querySelectorAll('#profile option').length > 3);
      const r = [await t.pg.inputValue('#req'), await t.pg.inputValue('#tags')]; t.check('重新整理後需求與點位表還在', r[0].includes('現場版') && r[1].includes('馬達')); t.actual('還原後與原本的程式逐字相同;重新整理後需求 ' + r[0].length + ' 字、點位表 3 點都在');
    } },
  { id: 'AT-4.9', title: '切換 Provider 時不沿用上一家的金鑰', ref: '手冊 4',
    steps: ['Provider openai 填入測試用金鑰、模型與 Base URL', '切換到 gemini', '再切回 openai'], expect: ['gemini 的欄位是空白並提示要填這一家的金鑰', '切回後還原'],
    run: async t => {
      await split(t, 42); await setup(t, { prov: 'openai', model: 'test-model', key: 'sk-TEST-only', base: 'http://127.0.0.1:9/v1' }); await t.tab('set'); await t.pg.selectOption('#prov', 'gemini');
      const g = await t.pg.evaluate(() => ['key', 'model', 'base'].map(i => document.getElementById(i).value).join('|')); t.check('三個欄位換成空白', g === '||'); t.check('提示要填這一家的金鑰', (await require('./_h.js').toasts(t)).includes('請填這一家的 API Key'));
      await t.pg.waitForTimeout(400); await t.shot('04_9_provider', { marks: [['#prov', '切換到 gemini'], ['#key', '不沿用 openai 的金鑰']], caption: '切換 Provider' });
      await t.pg.selectOption('#prov', 'openai'); const o = await t.pg.evaluate(() => ['key', 'model', 'base'].map(i => document.getElementById(i).value).join('|')); t.check('切回後還原', o === 'sk-TEST-only|test-model|http://127.0.0.1:9/v1'); t.actual('gemini:三欄空白;切回 openai:還原(金鑰只留在頁面記憶體)');
    } },
] };

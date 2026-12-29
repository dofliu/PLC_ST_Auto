// F2 完整功能測試發現的介面缺陷(第三批)→ 回歸:情境內容跳脫、需求空白、重新整理後保留需求與點位表、還原原本的程式、Excel 貼上的點位表、
// 切換 Provider 不沿用金鑰、點位表改變後主程式要重新產生、POU 順序提示、規格題號 / JSON 未套用 / LLM 整理期間鎖定、時間長度。
// 需要 LLM 的步驟用本機的固定回覆端點(不是 LLM 評測)。離線執行。
// 先啟動 `python -m plc_st serve --port 8765`,再執行:NODE_PATH=$(npm root -g) node tests/ui_f2c.js [截圖資料夾]
const { chromium } = require('playwright');
const fs = require('fs'), http = require('http'), path = require('path');
const S = path.resolve(process.argv[2] || 'docs/screenshots/f2') + '/';
const URL0 = process.env.PLC_URL || 'http://127.0.0.1:8765/';
const R = path.join(__dirname, '..') + '/';
fs.mkdirSync(S, { recursive: true });
const read = p => fs.readFileSync(R + p, 'utf8'), J = JSON.stringify;
// 固定回覆的 OpenAI 相容端點:reply(請求) → 回覆文字(可為 Promise);log 記錄收到的標頭與內容
function stub() { const s = { log: [], reply: () => '' };
  s.srv = http.createServer((q, r) => { let d = ''; q.on('data', c => d += c); q.on('end', async () => { let b = {}; try { b = JSON.parse(d); } catch (e) { } const m = b.messages || [], rec = { url: q.url, headers: q.headers, user: (m[m.length - 1] || {}).content || '' }; s.log.push(rec);
    const text = await s.reply(rec); if (!r.destroyed) { r.writeHead(200, { 'Content-Type': 'application/json' }); r.end(J({ choices: [{ message: { content: text }, finish_reason: 'stop' }], candidates: [{ content: { parts: [{ text }] }, finishReason: 'STOP' }], usage: { prompt_tokens: 10, completion_tokens: 5 } })); } }); });
  return new Promise(ok => s.srv.listen(0, '127.0.0.1', () => { s.base = `http://127.0.0.1:${s.srv.address().port}/v1`; ok(s); })); }

(async () => {
  const b = await chromium.launch(), L = await stub();
  const pg = await (await b.newContext({ viewport: { width: 1440, height: 900 }, deviceScaleFactor: 2, locale: 'zh-TW' })).newPage();
  pg.setDefaultTimeout(12000); const errs = []; pg.on('pageerror', e => errs.push(String(e)));
  const dialogs = []; let accept = true; pg.on('dialog', d => { dialogs.push(d.message()); accept ? d.accept() : d.dismiss(); });
  const res = []; const ok = (n, c, d = '') => { res.push({ name: n, pass: !!c, detail: String(d) }); console.log((c ? 'PASS ' : 'FAIL ') + n + (d !== '' ? '  [' + String(d).replace(/\s+/g, ' ').slice(0, 260) + ']' : '')); };
  const T = t => pg.click(`#nav button[data-t=${t}]`);
  const ready = () => pg.waitForFunction("document.querySelectorAll('#profile option').length>3");
  const val = id => pg.evaluate(i => document.getElementById(i).value, id), txt = sel => pg.evaluate(s => { const e = document.querySelector(s); return e ? e.innerText : ''; }, sel);
  const toasts = () => pg.evaluate(() => [...document.querySelectorAll('#toasts .toast')].map(t => t.textContent).join(' | '));
  const clear = () => pg.evaluate(() => { document.getElementById('toasts').innerHTML = ''; });
  const set = o => pg.evaluate(o => { for (const [k, v] of Object.entries(o)) { const e = document.getElementById(k); if (e.type == 'checkbox') e.checked = v; else e.value = v; e.dispatchEvent(new Event('input', { bubbles: true })); e.dispatchEvent(new Event('change', { bubbles: true })); } }, o);
  const reload = async t => { await pg.reload(); await ready(); if (t) await T(t); await pg.waitForTimeout(150); };
  const fresh = async t => { await pg.goto('about:blank'); await pg.goto(URL0 + 'api/version'); await pg.evaluate(() => localStorage.clear()); await pg.goto(URL0); await ready(); if (t) await T(t); await pg.waitForTimeout(100); };
  const llm = o => set({ prov: 'openai', model: 'fixed', key: 'sk-TEST-openai', base: L.base, rounds: '2', usescn: false, ...o });
  const gen = async () => { await T('gen'); await clear(); L.log.length = 0; await pg.click('#genbtn'); await pg.waitForFunction("document.getElementById('genstop').hidden && !genCtl"); await pg.waitForTimeout(150); };
  const file = async (sel, name, obj) => { await pg.setInputFiles(sel, { name, mimeType: 'application/json', buffer: Buffer.from(typeof obj == 'string' ? obj : J(obj)) }); await pg.waitForTimeout(400); };
  const shot = async (name, sel, keep) => { if (!keep) await clear(); if (sel) await pg.evaluate(s => document.querySelector(s).scrollIntoView({ block: 'center' }), sel); await pg.waitForTimeout(200); await pg.screenshot({ path: S + name }); };
  const st = c => '```st\n' + c + '\n```';
  await pg.goto(URL0); await ready();

  // ---- 1. 情境檔(可能是別人給的)的內容一律當文字顯示 ----
  await fresh('test'); const evil = '<img src=x onerror="window.__hit=1"><b id=evil>x</b>';
  await pg.evaluate(() => { document.getElementById('code').value = 'PROGRAM Main\nVAR_INPUT s : STRING(200); f : BOOL; END_VAR\nVAR_OUTPUT so : STRING(200); END_VAR\nso := s;\nEND_PROGRAM'; });
  await file('#scnfile', 'a.json', { steps: [{ name: evil, set: { s: evil }, ms: 100, expect: { so: evil + '!' }, observe: { so: [evil + '?'] } }], feedback: [{ name: evil, when: "so = 'never'", target: 'f', delay: '1s' }] });
  await pg.click('#tstbtn'); await pg.waitForFunction(() => /^(PASS|FAIL)/.test(document.getElementById('tstout').textContent), null, { timeout: 10000 }).catch(() => {});
  ok('F2UI-40 情境的步驟名稱、預期值、實際值含 HTML:以文字顯示,不會變成頁面元素(原本預期 / 實際值沒有跳脫,別人給的情境檔可以夾帶腳本)',
    await pg.evaluate(() => !document.getElementById('evil') && !window.__hit) && (await txt('#tstout')).includes('expected "<img src=x'), (await txt('#tstout')).slice(0, 120));

  // ---- 2. 產生 ----
  await fresh('gen'); await llm(); await set({ req: '' }); await gen();
  ok('F2UI-41 需求空白:說明要填什麼、游標移到需求欄、不呼叫 LLM(原本顯示 STError: missing field)', L.log.length === 0 && (await txt('#genout')).startsWith('請先填寫需求文字') && await pg.evaluate(() => document.activeElement.id === 'req'), await txt('#genout'));

  const CSV = 'name,type,direction,init,comment,address\nstart,BOOL,IN,,啟動按鈕,%IX0.0\nmotor,BOOL,OUT,,馬達,%QX0.0\n';
  await set({ req: '按 start 馬達運轉(現場版)', tags: CSV }); await pg.waitForTimeout(500); await reload('gen');
  ok('F2UI-42 重新整理後需求文字與點位表都還在,點位預覽也重畫(原本回到預設範例、點位表清空)', await val('req') === '按 start 馬達運轉(現場版)' && await val('tags') === CSV && (await txt('#tagpv')).includes('啟動按鈕'));
  await T('set'); await pg.click('#keepcode'); await reload('gen'); const off = [await val('req'), await val('tags')];
  await T('set'); await pg.click('#keepcode'); await set({ req: 'ABC', tags: CSV }); await pg.waitForTimeout(500); await pg.click('text=清除記憶'); await reload('gen');
  ok('F2UI-43 取消「記住程式碼草稿」或按「清除記憶」之後:需求與點位表不再還原', off[0].startsWith('按下 start') && off[1] === '' && (await val('req')).startsWith('按下 start') && await val('tags') === '', J([off, await val('req')]));

  const MINE = '(* 現場改過的程式 *)\nPROGRAM Mine\nVAR_INPUT a : BOOL; END_VAR\nVAR_OUTPUT q : BOOL; END_VAR\nq := a;\nEND_PROGRAM\n', NEW = 'PROGRAM Gen\nVAR_INPUT start : BOOL; END_VAR\nVAR_OUTPUT motor : BOOL; END_VAR\nmotor := start;\nEND_PROGRAM';
  await llm(); await set({ req: '馬達', tags: '' }); await pg.evaluate(c => { document.getElementById('code').value = c; }, MINE); L.reply = () => st(NEW); await gen();
  const made = (await val('code')).trim() === NEW, btn = await txt('#gentl .edback'); await shot('restore.png', '#gentl'); await pg.click('#gentl .edback');
  ok('F2UI-44 產生會取代編輯器裡改過的程式:時間軸提供「還原原本的程式」,按下就回來(原本無法復原)', made && /還原原本的程式\(6 行\)/.test(btn) && await val('code') === MINE, btn);
  await pg.evaluate(() => tlApply(0)); await gen();
  ok('F2UI-45 編輯器是上次產生的結果、沒有再修改:不顯示還原按鈕', !(await txt('#gentl .edback')));

  // ---- 3. 點位表 ----
  await set({ tags: CSV.replace(/,/g, '\t') }); await pg.waitForTimeout(600); const tsv = await txt('#tagpv'); L.reply = () => st(NEW); await gen();
  ok('F2UI-46 從 Excel 複製貼上的點位表(TAB 分隔)可直接使用(原本每一列都是「缺少 name」)', /✔ 可轉成 VAR 宣告/.test(tsv) && tsv.includes('啟動按鈕') && L.log[0].user.includes('start AT %IX0.0'), tsv.slice(0, 60));
  await set({ tags: 'start,BOOL,IN\nstop,BOOL,IN' }); await pg.waitForTimeout(600);
  ok('F2UI-47 點位表少了表頭:說明第一列要寫表頭(欄位名稱)', /第一列必須是表頭/.test(await txt('#tagpv')), (await txt('#tagpv')).slice(0, 100));

  // ---- 4. 切換 Provider ----
  await llm({ tags: '', key: 'sk-TEST-openai' }); await T('set'); await clear(); await pg.selectOption('#prov', 'gemini');
  const g = [await val('key'), await val('model'), await val('base')], tip = await toasts(); await shot('provider.png', '#key', true);
  await set({ base: L.base }); await gen(); const leak = L.log.some(r => J(r.headers).includes('sk-TEST-openai') || r.url.includes('sk-TEST-openai'));
  await T('set'); await pg.selectOption('#prov', 'openai');
  ok('F2UI-48 切換 Provider:金鑰、模型與 Base URL 換成那一家的(原本把 OpenAI 的金鑰送到 Google),切回來會還原', J(g) === '["","",""]' && /請填這一家的 API Key/.test(tip) && !leak && await val('key') === 'sk-TEST-openai' && await val('model') === 'fixed', J(g) + ' ' + tip);
  await T('rag'); await pg.selectOption('#embsel', 'openai'); await pg.fill('#embkey', 'sk-EMB'); await pg.selectOption('#embsel', 'gemini'); const eg = await val('embkey'); await pg.selectOption('#embsel', 'openai');
  ok('F2UI-49 切換 Embedder 也不沿用上一家的金鑰', eg === '' && await val('embkey') === 'sk-EMB'); await pg.selectOption('#embsel', 'tfidf');

  // ---- 5. 多 POU 工作區 ----
  const wsText = () => pg.evaluate(() => [...document.querySelectorAll('#wstabs button')].map(x => x.querySelector('.nm').textContent + x.querySelector('.stt').firstChild.textContent).join(' '));
  await fresh('gen'); await llm(); await pg.click('#genmode_w'); await pg.evaluate(() => { ws.pous = [wsNew('program', 'Main')]; ws.cur = 0; wsRender(); });
  L.reply = r => st(`PROGRAM Main\nVAR\n  start AT ${(r.user.match(/start AT (%IX\S+)/) || [0, '%IX9.9'])[1]} : BOOL;\nEND_VAR\nVAR_OUTPUT motor : BOOL; END_VAR\nmotor := start;\nEND_PROGRAM`);
  await set({ tags: CSV.split('\n').slice(0, 2).join('\n') }); await pg.fill('#wsreq', '啟動 → 馬達'); await gen(); const s1 = await wsText();
  await set({ tags: CSV.split('\n').slice(0, 2).join('\n').replace('%IX0.0', '%IX2.0') }); await pg.waitForTimeout(500); const s2 = await wsText(), t2 = await toasts(); await gen();
  ok('F2UI-50 主程式產生後改了點位表的位址:回到未驗證並說明,重新產生後用新位址(原本仍顯示已驗證,位址停在舊的)', s1 === 'Main✔' && s2 === 'Main○' && /點位表已改變/.test(t2) && await wsText() === 'Main✔' && (await val('code')).includes('%IX2.0'), [s1, s2, t2].join(' / '));
  await pg.evaluate(() => { ws.pous = [wsNew('fb', 'FB_Pump', { src: 'code', code: 'FUNCTION_BLOCK FB_Pump\nVAR v : FB_Valve; END_VAR\nv();\nEND_FUNCTION_BLOCK' }), wsNew('fb', 'FB_Valve', { src: 'code', code: 'FUNCTION_BLOCK FB_Valve\nVAR a : BOOL; END_VAR\na := TRUE;\nEND_FUNCTION_BLOCK' }), wsNew('program', 'Main', { src: 'code', code: 'PROGRAM Main\nVAR p : FB_Pump; END_VAR\np();\nEND_PROGRAM' })]; ws.cur = 0; wsRender(); });
  await gen(); const iss = await txt('#wsiss'); await shot('ws_order.png', '#wsiss'); await pg.click('#wsdown'); await gen();
  ok('F2UI-51 用到排在後面的 POU:直接說要調整順序,移動後全部通過(原本只說平台不支援這個型別)', iss.includes('用到的 FB_Valve 排在這個 POU 後面') && !iss.includes('not supported') && await wsText() === 'FB_Valve✔ FB_Pump✔ Main✔', iss.slice(0, 120));

  // ---- 6. 規格頁 ----
  const EX = n => JSON.parse(read(`examples/spec/${n}.spec.json`));
  await fresh('spec'); let h = EX('water_tank'); h.units[0].open_questions = [{ question: '上電後是否自動恢復運轉?' }]; const f2 = EX('fwd_rev').units[0]; f2.open_questions = [{ id: 'Q1', question: '捲揚:上電需要等待?' }]; h.units.push(f2);
  await file('#spfile', 'two.spec.json', h); const ids = await pg.$$eval('#spqs input', x => x.map(i => i.dataset.q));
  await pg.fill('#spqs input >> nth=0', '不可自動恢復'); await pg.fill('#spqs input >> nth=1', '要等 5 秒'); await pg.click('#sprefbtn'); await pg.waitForTimeout(500);
  const back = await pg.evaluate(() => sp.res.spec.units.map(u => u.open_questions[0].answer).join('|'));
  ok('F2UI-52 手寫規格的題目沒有題號 / 兩個單元都用 Q1:自動編成不同題號,回答各自保存(原本標籤是 undefined,回答寫到別題)', new Set(ids).size === 2 && !ids.includes('undefined') && back === '不可自動恢復|要等 5 秒', J(ids) + ' ' + back);

  await fresh('spec'); await file('#spfile', 'w.spec.json', EX('water_tank')); await pg.fill('#spby', '測試員'); await pg.evaluate(() => { document.querySelector('.spjsonbox').open = true; });
  const j0 = await val('spjson'); await pg.fill('#spjson', j0.replace('"value": 300', '"value": 777')); await clear(); await pg.click('#spsignbtn'); await pg.waitForTimeout(300);
  const blocked = await pg.evaluate(() => sp.res.check.signoff.state), tj = await toasts(), kept = (await val('spjson')).includes('777'); await shot('json_dirty.png', '#spjson', true);
  await pg.click('text=套用 JSON'); await pg.waitForTimeout(400); await pg.click('#spsignbtn'); await pg.waitForTimeout(400); const v = await pg.evaluate(() => [sp.res.check.signoff.state, sp.res.spec.units[0].setpoints[0].value]);
  ok('F2UI-53 「JSON 編輯」改了還沒套用就按簽核:先擋下並保留修改;套用後才簽核(原本簽到舊內容,修改也消失)', blocked === 'unsigned' && kept && /還沒有套用/.test(tj) && v[0] === 'valid' && v[1] === 777, J([blocked, v]) + ' ' + tj);
  await pg.evaluate(() => { document.querySelector('.spjsonbox').open = true; }); await pg.fill('#spjson', '{'); await pg.click('text=放棄修改');
  ok('F2UI-54 「放棄修改」還原 JSON 內容', JSON.parse(await val('spjson')).units[0].setpoints[0].value === 777);

  await fresh(); await llm({ usescn: true }); await T('spec'); await file('#spfile', 'w.spec.json', EX('water_tank')); let release; const LATE = '```json\n' + J({ project: 'late', units: [{ name: 'WaterTank', description: '晚到的草稿', io: [{ name: 'late_out', type: 'BOOL', direction: 'OUT', comment: '晚到' }] }] }) + '\n```'; L.reply = () => new Promise(r => { release = () => r(LATE); }); L.log.length = 0;
  await pg.fill('#spqs input >> nth=0', '-32768'); await pg.check('#spusellm'); await pg.click('#sprefbtn'); await pg.waitForFunction(() => document.getElementById('tab_spec').getAttribute('aria-busy') === 'true'); while (!L.log.length) await pg.waitForTimeout(50);
  const locked = await pg.evaluate(() => [...document.querySelectorAll('#tab_spec .card')].every(c => c.inert)); await shot('spec_lock.png', '#spqcard'); release(); await pg.waitForFunction(() => document.getElementById('tab_spec').getAttribute('aria-busy') === 'false');
  ok('F2UI-55 LLM 整理期間規格頁鎖定,完成後恢復(原本這時輸入的回答與表格修改會消失)', locked && /✔|⚠/.test(await txt('#sprefst')) && await pg.evaluate(() => [...document.querySelectorAll('#tab_spec .card')].every(c => !c.inert)), await txt('#sprefst'));
  await pg.fill('#spreq', '馬達'); await pg.click('#spdraftbtn'); await pg.waitForFunction(() => document.getElementById('tab_spec').getAttribute('aria-busy') === 'true'); await pg.waitForTimeout(200);
  await pg.evaluate(s => spLoad(s, '別處載入'), EX('fwd_rev')); await pg.waitForTimeout(300); release(); await pg.waitForFunction(() => document.getElementById('tab_spec').getAttribute('aria-busy') === 'false');
  ok('F2UI-56 擬稿期間規格被其他操作換掉:晚到的草稿不套用並說明(原本無聲取代)', await pg.evaluate(() => sp.res.units[0].name) === 'FwdRevInterlock' && /沒有套用/.test(await txt('#spst')), await txt('#spst'));

  // ---- 7. 模擬時間長度 ----
  await T('sim'); await pg.evaluate(() => { document.getElementById('batchbox').open = true; }); await set({ scan: '100', dur: '1.1h' }); const d1 = await txt('#durinfo'); await set({ scan: '10', dur: '48h' }); const d2 = await txt('#durinfo');
  ok('F2UI-57 時間長度 1.1h = 39,600 個週期(原本因浮點誤差多 1 個);超過上限時說明怎麼調整', d1.includes('39,600') && /超過上限 10,000,000/.test(d2), d1 + ' / ' + d2);

  // ---- 8. 匯出預覽 ----
  await set({ code: read('examples/geothermal/geothermal.st') }); await T('exp'); await pg.waitForFunction(() => document.querySelector('#expcards .xcard[data-fmt="scl"] button[aria-label^="預覽"]')); await pg.click('#expcards .xcard[data-fmt="scl"] button[aria-label^="預覽"]');
  await pg.waitForFunction(() => !document.getElementById('exppvbox').hidden); const pvt = await txt('#exppvt'), pvs = await pg.evaluate(() => document.getElementById('exppv').textContent);
  ok('F2UI-58 SCL 預覽看得到檔尾的背景 DB 與主程式 OB(原本只顯示前 400 行,464 行的地熱範例看不到)', /DATA_BLOCK/.test(pvs) && /ORGANIZATION_BLOCK/.test(pvs) && /END_ORGANIZATION_BLOCK\s*$/.test(pvs) && !/顯示前/.test(pvt), pvt);

  ok('F2UI-59 全程沒有 JS 例外', errs.length === 0, errs.join(' / '));
  const n = res.filter(r => r.pass).length; console.log(`\n${n}/${res.length} PASS`);
  await b.close(); L.srv.closeAllConnections && L.srv.closeAllConnections(); L.srv.close(); process.exit(n === res.length ? 0 : 1);
})().catch(e => { console.error('SCRIPT ERROR', e); process.exit(2); });

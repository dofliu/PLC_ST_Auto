// F2 完整功能測試發現的介面缺陷(第二批)→ 回歸:情境表格格式錯誤不再清掉內容、含分號 / 負索引的情境來回不變、載入壞檔看得到檔案本身、
// UI 與指令列判定一致(scan_ms、profile)、結果過期標示、重新整理保留情境、變數晶片、回授規則名稱、匯出頁提示、機架取代前先確認。離線執行。
// 先啟動 `python -m plc_st serve --port 8765`,再執行:NODE_PATH=$(npm root -g) node tests/ui_f2b.js [截圖資料夾]
const { chromium } = require('playwright');
const { execFileSync } = require('child_process');
const fs = require('fs');
const os = require('os');
const path = require('path');
const S = path.resolve(process.argv[2] || 'docs/screenshots/f2') + '/';
const URL0 = process.env.PLC_URL || 'http://127.0.0.1:8765/';
const R = path.join(__dirname, '..') + '/';
fs.mkdirSync(S, { recursive: true });
const read = p => fs.readFileSync(R + p, 'utf8'), J = JSON.stringify;

(async () => {
  const b = await chromium.launch();
  const pg = await (await b.newContext({ viewport: { width: 1440, height: 900 }, deviceScaleFactor: 2, locale: 'zh-TW' })).newPage();
  pg.setDefaultTimeout(12000); const errs = []; pg.on('pageerror', e => errs.push(String(e)));
  const dialogs = []; let accept = true; pg.on('dialog', d => { dialogs.push(d.message()); accept ? d.accept() : d.dismiss(); });
  const res = []; const ok = (n, c, d = '') => { res.push({ name: n, pass: !!c, detail: String(d) }); console.log((c ? 'PASS ' : 'FAIL ') + n + (d !== '' ? '  [' + String(d).replace(/\s+/g, ' ').slice(0, 260) + ']' : '')); };
  const T = t => pg.click(`#nav button[data-t=${t}]`);
  const ready = () => pg.waitForFunction("document.querySelectorAll('#profile option').length>3");
  const val = id => pg.evaluate(i => document.getElementById(i).value, id), txt = sel => pg.evaluate(s => { const e = document.querySelector(s); return e ? e.innerText : ''; }, sel);
  const clear = () => pg.evaluate(() => { document.getElementById('toasts').innerHTML = ''; });
  const fresh = async t => { await pg.evaluate(() => localStorage.clear()); await pg.reload(); await ready(); if (t) await T(t); await pg.waitForTimeout(100); };
  const setCode = async c => { await pg.evaluate(x => { document.getElementById('code').value = x; }, c); await pg.waitForTimeout(150); };
  const cell = (i, k) => `#scnbody input[data-i="${i}"][data-k="${k}"]`;
  const file = async (sel, name, text) => { await pg.setInputFiles(sel, { name, mimeType: 'application/json', buffer: Buffer.from(text) }); await pg.waitForTimeout(250); };
  const run = async () => { await clear(); await pg.click('#tstbtn'); await pg.waitForFunction(() => !document.getElementById('tstbtn').disabled); await pg.waitForTimeout(150); return (await txt('#tstout')).split('\n')[0]; };
  const cli = (code, scn) => { const d = fs.mkdtempSync(path.join(os.tmpdir(), 'f2b')); fs.writeFileSync(d + '/a.st', code); fs.writeFileSync(d + '/a.json', scn);
    try { execFileSync('python3', ['-m', 'plc_st', 'test', d + '/a.st', d + '/a.json'], { cwd: R, stdio: 'pipe' }); return 'PASS'; } catch (e) { return 'FAIL'; } finally { fs.rmSync(d, { recursive: true }); } };
  const shot = async (name, sel) => { if (sel) await pg.evaluate(s => document.querySelector(s).scrollIntoView({ block: 'center' }), sel); await pg.waitForTimeout(150); await pg.screenshot({ path: S + name }); };
  await pg.goto(URL0); await ready();

  // ---- 1. 情境表格 ----
  await fresh('test'); const before = await val('scn');
  await pg.fill(cell(0, 'expect'), 'motor=TRUE; t.Q=TRUE；cnt=0');
  await pg.fill(cell(1, 'n'), '-5');
  ok('F2UI-18 欄位格式錯誤(全形分號、負的週期數):紅框標示,原本的情境 JSON 不變', await val('scn') === before && (await pg.$$('#scnbody input.bad')).length === 2);
  await shot('11_invalid_cell.png', '#scntbl');
  await clear(); await pg.click('#scnmode_j');
  ok('F2UI-19 有紅框時不能切到 JSON 模式、也不能執行(原本會把那一步的預期清空,變成沒有檢查的 PASS)', await pg.evaluate(() => scn.mode === 'table') && /2 個欄位格式錯誤/.test(await txt('#toasts')) && !/PASS/.test(await run()), await txt('#toasts'));
  const sent = []; const spy = r => { if (r.url().includes('/api/generate')) sent.push(r.url()); }; pg.on('request', spy);
  await T('set'); await pg.selectOption('#prov', 'mock'); await T('gen'); await pg.fill('#req', '輸入 start stop,輸出 motor'); await clear(); await pg.click('#genbtn'); await pg.waitForTimeout(400); pg.off('request', spy);
  ok('F2UI-20 「產生 ST」也會先擋下(不會拿少了預期的情境去驗證 LLM 的程式)', sent.length === 0 && /欄位格式錯誤/.test(await txt('#toasts')));

  await fresh('test');
  const SRC = 'PROGRAM P\nVAR_INPUT\n  s : STRING; k : INT;\nEND_VAR\nVAR_OUTPUT\n  o : STRING;\nEND_VAR\nVAR\n  arr : ARRAY[-2..2] OF INT; m : ARRAY[0..1, 0..1] OF INT;\nEND_VAR\no := s; arr[-1] := k; m[1, 1] := k;\nEND_PROGRAM\n';
  const RT = { scan_ms: 100, steps: [{ name: '分號與引號', set: { s: "a;b 'c' \"d\"\n換行" }, cycles: 1, expect: { o: "a;b 'c' \"d\"\n換行" } }, { name: '索引', set: { k: 5 }, cycles: 1, expect: { 'arr[-1]': 5, 'm[1, 1]': 5 } }] };
  await setCode(SRC); await file('#scnfile', 'rt.json', J(RT)); let out = await run();
  await pg.fill(cell(0, 'name'), '改名'); const back = JSON.parse(await val('scn')); back.steps[0].name = '分號與引號';
  ok('F2UI-21 含分號、引號、換行、負索引、二維索引的情境:表格模式可執行,來回轉換內容不變', out.startsWith('PASS · 2/2') && J(back.steps) === J(RT.steps) && back.scan_ms === 100, out);

  const BAD = '{"scan_ms": 50, "steps": [\n {"name": "我的步驟", "set": {"start": true}, "ms": 100, "expect": {"motor": false}},\n]}';
  await fresh('test'); await setCode(read('examples/motor.st')); await file('#scnfile', 'my.json', BAD);
  ok('F2UI-22 載入有語法錯誤的情境檔:切到 JSON 模式並顯示那份檔案(原本顯示並執行舊的情境)', await val('scn') === BAD && await pg.evaluate(() => scn.mode === 'json') && !(await run()).startsWith('PASS'));
  await file('#scnfile', 'my.json', BAD.replace('},\n]', '}\n]')); await pg.click('#scnmode_t');
  ok('F2UI-23 修正後再選同一個檔名:重新讀取', await pg.evaluate(() => scn.rows.length === 1 && scn.rows[0].name === '我的步驟') && await val('scnscan') === '50');

  // ---- 2. UI 與指令列判定一致 ----
  const NOSCAN = J({ steps: [{ name: '30 週期', set: { start: true }, cycles: 30, expect: { motor: true, 't.Q': false } }] });
  await file('#scnfile', 'noscan.json', NOSCAN); out = await run();
  ok('F2UI-24 沒有 scan_ms 的情境:用預設 10 ms(原本沿用上一份的 50),判定與指令列相同', await val('scnscan') === '10' && out.startsWith(cli(read('examples/motor.st'), NOSCAN)), out);
  const SAT = 'PROGRAM P\nVAR_INPUT go : BOOL; END_VAR\nVAR_OUTPUT n : INT; END_VAR\nVAR big : INT := 32767; END_VAR\nIF go THEN n := big + 1; END_IF;\nEND_PROGRAM\n';
  const SATS = J({ scan_ms: 100, profile: 'saturate', steps: [{ name: 'a', set: { go: true }, expect: { n: 32767 } }] });
  await setCode(SAT); await file('#scnfile', 'sat.json', SATS); out = await run();
  ok('F2UI-25 情境檔指定 profile 時以它為準並註明,判定與指令列相同', out.startsWith(cli(SAT, SATS)) && /Profile 依情境檔指定:saturate/.test(await txt('#tstout')), (await txt('#tstout')).split('\n').pop());

  // ---- 3. 結果過期、保留情境、晶片、回授規則 ----
  await fresh('test'); await setCode(read('examples/motor.st')); await file('#scnfile', 'm.json', read('examples/motor_scenario.json')); out = await run(); const pass1 = await txt('#st_tst');
  await setCode(read('examples/motor.st').replace('IF stop THEN', 'IF FALSE THEN')); const st1 = await txt('#st_tst');
  ok('F2UI-26 通過之後改了程式:狀態列改為「結果已過期」(原本仍顯示 PASS)', /PASS/.test(pass1) && /已過期/.test(st1) && await pg.evaluate(() => document.getElementById('tstout').classList.contains('stale')), st1);
  await shot('12_stale_result.png', '#tstout');
  await run(); await pg.fill(cell(0, 'name'), '改過的名稱');
  ok('F2UI-27 改了情境表格也標示過期', /已過期/.test(await txt('#st_tst')));
  const n0 = await pg.evaluate(() => scn.rows.length); await pg.reload(); await ready(); await T('test');
  ok('F2UI-28 重新整理後情境還在(原本回到 2 步範例)', n0 > 2 && await pg.evaluate(n => scn.rows.length === n && scn.rows[0].name === '改過的名稱', n0), `${n0} 步`);
  await T('set'); await pg.click('#keepcode'); const gone = await pg.evaluate(() => localStorage.getItem('plcst.scn')); await pg.click('#keepcode');
  ok('F2UI-29 取消「記住程式碼草稿」:情境也立即清掉', gone === null);
  await T('test'); await setCode('PROGRAM P\nVAR\n  I_Start AT %IX0.0 : BOOL;\n  Q_Motor AT %QX0.0 : BOOL;\n  n : INT;\nEND_VAR\nQ_Motor := I_Start;\nEND_PROGRAM\n'); await pg.waitForTimeout(700);
  const chips = () => pg.evaluate(() => [...document.querySelectorAll('#scnvars button')].map(x => x.textContent)); const c1 = await chips();
  await setCode(read('examples/multiaxis/lift4.st')); await pg.waitForTimeout(700); const c2 = await chips();
  ok('F2UI-30 變數晶片:有 AT 位址的變數也列出;多 POU 程式只列主程式的變數(不列 FB 內部變數)', J(c1) === J(['I_Start', 'Q_Motor', 'n']) && c2.includes('I_RaisePB') && !c2.includes('MoveUp'), c1.join(' ') + ' / ' + c2.slice(0, 4).join(' '));
  await fresh('test'); await pg.evaluate(() => { document.getElementById('fbbox').open = true; }); const add = '#fbbox button:has-text("新增回授規則")';
  await pg.click(add); await pg.click(add); await pg.click('#fbbody button[data-fdel="0"]'); await pg.click(add);
  const names = await pg.evaluate(() => scn.extra.feedback.map(x => x.name)); await pg.fill('#fbbody input[data-fi="0"][data-fk="delay"]', '0.5');
  ok('F2UI-31 回授規則:刪除後再新增,名稱不重複;延遲 0.5 沒有單位時標紅框', new Set(names).size === 2 && await pg.evaluate(() => document.querySelector('#fbbody input[data-fi="0"][data-fk="delay"]').classList.contains('bad')), names.join(' '));

  // ---- 4. 合併工作區不直接蓋掉使用者的情境 ----
  await fresh('test'); await file('#scnfile', 'mine.json', J({ scan_ms: 100, steps: [{ name: '我自己的', expect: {} }] }));
  await T('gen'); await pg.click('#genmode_w'); await pg.waitForFunction(() => document.querySelectorAll('#wsexsel option').length === 3); await pg.selectOption('#wsexsel', { index: 0 }); await pg.click('#wsexbtn'); await pg.waitForFunction(() => ws.pous.length === 3);
  dialogs.length = 0; accept = false; await pg.click('#wsmergebtn'); await pg.waitForFunction(() => ws.merged); const keep = await pg.evaluate(() => JSON.parse(document.getElementById('scn').value).steps[0].name);
  accept = true; await pg.click('#wsmergebtn'); await pg.waitForFunction(() => JSON.parse(document.getElementById('scn').value).steps.length > 3); const asked = dialogs.length; await pg.waitForTimeout(200); await pg.click('#wsmergebtn'); await pg.waitForTimeout(500);
  ok('F2UI-32 合併工作區:先問才取代「測試」頁的情境;取消時保留;已是整合情境時不再詢問', keep === '我自己的' && asked === 2 && dialogs.length === 2 && /會取代「測試」頁目前的情境/.test(dialogs[0]), dialogs[0]);

  // ---- 5. 匯出頁 ----
  await fresh('exp'); await setCode(''); await pg.waitForFunction(() => /編輯器沒有程式/.test(document.getElementById('expcards').innerText));
  ok('F2UI-33 編輯器沒有程式:匯出頁說明要做什麼(原本顯示內部錯誤 STError: missing field)', !/STError/.test(await txt('#tab_exp')));
  await setCode('PROGRAM P\nVAR a : INT; END_VAR\nundefined_x := a + 1;\nEND_PROGRAM\n'); await pg.waitForFunction(() => !document.getElementById('expnote').hidden);
  ok('F2UI-34 程式有檢查錯誤:匯出頁最上面說明匯出檔也無法編譯', /靜態檢查有 1 個錯誤/.test(await txt('#expnote')));
  await shot('13_export_check_errors.png', '#expnote');
  await setCode(read('examples/motor.st')); await pg.waitForFunction(() => document.getElementById('expnote').hidden && document.querySelectorAll('#expcards .xcard').length === 6);
  ok('F2UI-35 修正後提示消失', true);

  // ---- 6. 機架 ----
  await fresh('sim'); await pg.waitForFunction(() => document.querySelectorAll('#rk_cpu option').length > 10);
  await pg.evaluate(() => rkSetCfg({ cpu: 'CPU 1215C DC/DC/DC', slots: { 2: { model: 'SM 1231 AI4', analog: { 'AI.0': { range: '4-20mA', scale: [0, 0.005], unit: 'MPa' } } } } }));
  await pg.waitForFunction(() => rk.res && rk.res.channels.length > 5); await pg.evaluate(() => { document.getElementById('rkcfgbox').open = true; });
  const cfg = () => pg.evaluate(() => localStorage.getItem('plcst.rack')); const c0 = await cfg(); dialogs.length = 0; accept = false;
  await pg.click('#rkcfgbox button:has-text("載入示範機架")'); await pg.click('#rkcfgbox button:has-text("清除機架")'); await pg.click('#rkcfgbox button:has-text("試用:液位槽範例")'); await pg.selectOption('#rk_cpu', ''); await pg.waitForTimeout(200); accept = true;
  ok('F2UI-36 自己設定的機架:載入示範、清除、試用範例、取消 CPU 都先確認,按取消時組態不變', dialogs.length === 4 && await cfg() === c0 && await val('rk_cpu') === 'CPU 1215C DC/DC/DC', dialogs.length + ' 次詢問');
  await pg.evaluate(() => { document.getElementById('rkjsonbox').open = true; }); await pg.fill('#rkjson', ''); await pg.waitForTimeout(800);
  const kept = await cfg() === c0 && await pg.evaluate(() => document.getElementById('rkjsonbox').open && document.activeElement.id === 'rkjson');
  await pg.keyboard.insertText('{"cpu": "CPU 1212C DC/DC/DC"}'); await pg.waitForFunction(() => rk.cfg && rk.cfg.cpu === 'CPU 1212C DC/DC/DC');
  ok('F2UI-37 清空組態 JSON 再貼上新的:清空時不刪機架、面板不收合,貼上後生效', kept);
  await pg.evaluate(x => rkSetCfg(JSON.parse(x)), c0); await setCode('PROGRAM P\nVAR p AT %IW96 : WORD; END_VAR\np := p;\nEND_PROGRAM\n'); await pg.evaluate(() => { document.getElementById('profile').value = 'siemens-s7-1200'; document.getElementById('profile').dispatchEvent(new Event('change', { bubbles: true })); }); await pg.waitForTimeout(900);
  await pg.click('#sim_step'); await pg.waitForFunction(() => sim.rows.length > 0 && document.querySelector('#rkais input[type=number]'));
  await pg.fill('#rkais .rkai >> nth=-1 >> input[type=number]', '0.0025'); await pg.keyboard.press('Enter'); await pg.click('#sim_step'); await pg.waitForTimeout(400);
  const small = await txt('#rkais'); await pg.click('#rkais .rkai >> nth=-1 >> button:has-text("斷線")'); await pg.click('#sim_step'); await pg.waitForTimeout(400); const wb = await txt('#rkais');
  ok('F2UI-38 小量程(0…0.005 MPa)顯示 0.0025(原本 0.00);宣告成 WORD 的類比變數斷線也判讀為斷線(原本為上溢)', /13824/.test(small) && /0\.0025 MPa/.test(small) && /斷線/.test(wb.split('\n').slice(-6).join(' ')) && /32768/.test(wb), small.split('\n').slice(-4).join(' ') + ' → ' + wb.split('\n').slice(-4).join(' '));
  await shot('14_rack_word_wire_break.png', '#rkais');

  ok('F2UI-39 全程沒有 JS 例外', errs.length === 0, errs.join(' / '));
  fs.writeFileSync(S + 'results_b.json', J(res, null, 1) + '\n');
  console.log(`\n${res.filter(r => r.pass).length}/${res.length} PASS`);
  await b.close();
  process.exit(res.every(r => r.pass) ? 0 : 1);
})().catch(e => { console.error(e); process.exit(1); });

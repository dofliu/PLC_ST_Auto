// F2h QA1 UI 測試:安全檢查補兩條(從未寫入的內部 BOOL、永遠不成立且因此少掉功能的分支)
// —— 問題清單與行號標記、產生時回饋 LLM 多修一輪(時間軸顯示)、改寫弄壞時採用修正前已通過的版本、工作區 POU、手機寬度。
// LLM 以本機假 Claude 端點取代(結果固定、不需金鑰);泵站程式取自 tests/test_qa1.py。
// 先啟動 `python -m plc_st serve --port 8765`,再執行:NODE_PATH=$(npm root -g) node tests/ui_qa1.js [截圖資料夾]
const { chromium } = require('playwright');
const fs = require('fs');
const http = require('http');
const path = require('path');
const S = path.resolve(process.argv[2] || 'docs/screenshots/qa1') + '/';
const URL0 = process.env.PLC_URL || 'http://127.0.0.1:8765/';
const STUB_PORT = +(process.env.STUB_PORT || 8821);
fs.mkdirSync(S, { recursive: true });

const PUMP = fs.readFileSync(path.join(__dirname, 'test_qa1.py'), 'utf8').match(/\nPUMP = """([\s\S]*?)"""/)[1];
const FIXED = PUMP.replace('  level : REAL;\n', '  level : REAL;\n  reset_pb : BOOL;\n').replace('VAR\n  reset_pb : BOOL;\n', 'VAR\n')
  .replace('rt_reset.Q AND NOT estop_ok', 'rt_reset.Q').replace('  alarm := TRUE;', '  alarm := TRUE;\n  run_req := FALSE;');
const BROKEN = FIXED.replace('alarm := FALSE;', 'alrm := FALSE;');
const FB = 'FUNCTION_BLOCK FB_Alarm\nVAR_INPUT ok : BOOL; END_VAR\nVAR_OUTPUT alm : BOOL; END_VAR\nVAR rst : BOOL; END_VAR\nIF NOT ok THEN alm := TRUE; ELSIF rst THEN alm := FALSE; END_IF;\nEND_FUNCTION_BLOCK';
const FBOK = FB.replace('ok : BOOL;', 'ok, rst : BOOL;').replace('VAR rst : BOOL; END_VAR\n', '');
let replies = [], hold = 0; const prompts = [];
const stub = http.createServer((req, res) => {
  let body = ''; req.on('data', c => body += c);
  req.on('end', () => {
    let p = {}; try { p = JSON.parse(body); } catch (e) {}
    prompts.push(((p.messages || [])[0] || {}).content || '');
    const code = replies.length > 1 ? replies.shift() : replies[0];
    setTimeout(() => { res.writeHead(200, { 'Content-Type': 'application/json' });
      res.end(JSON.stringify({ content: [{ type: 'text', text: '```st\n' + code + '\n```' }], stop_reason: 'end_turn', usage: { input_tokens: 800, output_tokens: 300 } })); }, prompts.length > 1 ? hold : 0);
  });
});

(async () => {
  await new Promise(r => stub.listen(STUB_PORT, '127.0.0.1', r));
  const b = await chromium.launch();
  const ctx = await b.newContext({ viewport: { width: 1440, height: 900 }, deviceScaleFactor: 2 });
  const pg = await ctx.newPage();
  const errs = []; pg.on('pageerror', e => errs.push(String(e)));
  const res = []; const ok = (n, c, d = '') => { res.push({ name: n, pass: !!c, detail: d }); console.log((c ? 'PASS ' : 'FAIL ') + n + (d ? '  [' + d + ']' : '')); };
  const shot = async f => { await pg.evaluate(() => { document.getElementById('toasts').innerHTML = ''; }); await pg.waitForTimeout(150); await pg.screenshot({ path: S + f }); };
  const T = async t => { await pg.click(`#nav button[data-t=${t}]`); };
  const ready = () => pg.waitForFunction("document.querySelectorAll('#profile option').length>3");
  const flat = s => s.replace(/\s+/g, ' ');
  await pg.goto(URL0); await ready();
  await pg.evaluate(() => { try { localStorage.clear(); } catch (e) {} });
  await pg.reload(); await ready();

  // ---- 1. 靜態檢查 ----
  await pg.fill('#code', PUMP);
  await pg.click('button:has-text("靜態檢查")');
  await pg.waitForFunction("/檢查 0 錯 \\/ 2 警告/.test(document.getElementById('st_chk').textContent)", null, { timeout: 5000 });
  if (await pg.isHidden('#chkout')) await pg.click('#drawer [role=button]');
  const dw = flat(await pg.innerText('#chkout'));
  ok('QA1UI-01 第 12 行:復歸鈕 reset_pb 從未寫入,永遠是 FALSE(寫出要接到 VAR_INPUT / %I / %M)', /line 12: safety: BOOL variable reset_pb is read but nothing in the program ever writes it, so it is always FALSE/.test(dw) && dw.includes('a VAR_INPUT or an AT %I / %M'), dw.slice(0, 180));
  ok('QA1UI-02 第 22 行:復歸分支永遠不會執行(寫出被哪個分支涵蓋、代入的中間變數、少掉的功能)', /line 22: safety: condition 'rt_reset\.Q AND NOT estop_ok' is always FALSE here \(every case is already taken by the earlier branch 'estop_active'; estop_active := NOT estop_ok\)/.test(dw) && dw.includes("nothing else does 'alarm := FALSE'"), dw.slice(-330));
  await pg.click('#chkout .iss:has-text("line 22")');
  const ln = await pg.evaluate(() => { const t = document.getElementById('code'); return t.value.slice(0, t.selectionStart).split('\n').length; });
  const gut = await pg.evaluate(() => [...document.querySelectorAll('#gutter > div')].filter(d => /\bwn\b/.test(d.className)).map(d => d.textContent).join(','));
  ok('QA1UI-03 點訊息跳到第 22 行,行號標記 12、22 為警告', ln === 22 && gut === '12,22', `${ln} | ${gut}`);
  await shot('01_check.png');
  await pg.click('#drawer [role=button]');
  await pg.fill('#code', FIXED); await pg.click('button:has-text("靜態檢查")');
  await pg.waitForFunction("/✔ 檢查 0 錯 \\/ 0 警告/.test(document.getElementById('st_chk').textContent)", null, { timeout: 5000 });
  ok('QA1UI-04 修正後(復歸鈕改為輸入、復歸條件不再相反)0 錯 0 警告', true);

  // ---- 2. 產生:警告回饋 LLM 多修一輪 ----
  await T('set');
  await pg.selectOption('#prov', 'claude'); await pg.fill('#model', 'claude-test');
  await pg.fill('#key', 'sk-ant-test-not-real'); await pg.fill('#base', `http://127.0.0.1:${STUB_PORT}`); await pg.fill('#rounds', '2');
  await T('gen');
  await pg.evaluate(() => { document.getElementById('usescn').checked = false; });
  await pg.fill('#req', '泵站:按啟動運轉,液位低於 20 停止;急停按下時停泵並亮警報,急停解除後按復歸才清除警報');
  const run = async (rs, wait) => { replies = [...rs]; prompts.length = 0; hold = wait || 0; await pg.click('#genbtn'); };
  const done = () => pg.waitForFunction("document.getElementById('genst').textContent.includes('完成(') && genCtl === null", null, { timeout: 15000 });
  const tl = async () => flat(await pg.innerText('#gentl'));
  await run([PUMP, FIXED], 1200);
  await pg.waitForFunction("document.getElementById('genst').textContent.includes('第 1 輪修正中')", null, { timeout: 5000 });
  const mid = await tl();
  ok('QA1UI-05 修正中:初稿「通過 · 2 警告」,顯示「2 項安全警告,已回饋 LLM 多修一輪」', mid.includes('✔ 通過 · 2 警告') && mid.includes('⚠ 2 項安全警告,已回饋 LLM 多修一輪') && mid.includes('第 1 輪修正中'), mid.slice(0, 200));
  await done();
  const t1 = await tl();
  ok('QA1UI-06 修正後通過、0 警告;編輯器是修正後的程式', t1.includes('✔ 經 1 輪修正後通過') && (await pg.inputValue('#code')).trim() === FIXED.trim(), t1.slice(0, 120));
  ok('QA1UI-07 修正 prompt 帶兩條警告', prompts.length === 2 && prompts[1].includes('reset_pb is read but nothing in the program ever writes it') && prompts[1].includes("nothing else does 'alarm := FALSE'"), String(prompts.length));
  await pg.evaluate(() => document.getElementById('gentl').scrollIntoView({ block: 'start' }));
  await shot('02_generate_fed_back.png');

  // ---- 3. 改寫弄壞了 → 採用初稿 ----
  await run([PUMP, BROKEN, BROKEN]); await done();
  const t2 = await tl(), go = flat(await pg.innerText('#genout'));
  ok('QA1UI-08 多修的一輪沒有通過:標頭顯示「採用初稿」,編輯器與訊息都是初稿', t2.includes('✔ 採用初稿(後面的改寫沒有通過)') && (await pg.inputValue('#code')).trim() === PUMP.trim() && go.includes('the first draft is kept') && (await pg.innerText('#genst')).includes('採用初稿') && prompts.length === 3, `${prompts.length} | ${t2.slice(0, 120)}`);
  await pg.evaluate(() => document.getElementById('gentl').scrollIntoView({ block: 'start' }));
  await shot('03_kept_first_draft.png');

  // ---- 4. 模型不改 → 只多問一次 ----
  await run([PUMP]); await done();
  const t3 = await tl();
  ok('QA1UI-09 模型沒有改掉警告:只多修一輪就停,最後一輪標「請人工確認」', prompts.length === 2 && t3.includes('⚠ 2 項安全警告,請人工確認'), String(prompts.length));

  // ---- 5. 工作區 POU ----
  await pg.evaluate(() => { wsMode(true); ws.pous = [wsNew('fb', 'FB_Alarm', { src: 'llm', req: '警報鎖存,復歸後清除' })]; ws.cur = 0; wsRender(); });
  await run([FB, FBOK]);
  await pg.waitForFunction(() => genCtl === null && ws.pous[0].st === 'ok', null, { timeout: 15000 });
  const t4 = await tl();
  ok('QA1UI-10 工作區 POU 同樣回饋修正(要求輸出 FUNCTION_BLOCK)', prompts.length === 2 && prompts[1].includes('complete corrected FUNCTION_BLOCK') && t4.includes('1 項安全警告,已回饋 LLM 多修一輪') && await pg.evaluate(() => ws.pous[0].res.issues.length === 0), t4.slice(0, 160));

  // ---- 6. 手機寬度 ----
  const m = await b.newContext({ viewport: { width: 390, height: 844 }, deviceScaleFactor: 2, isMobile: true, hasTouch: true });
  const mp = await m.newPage(); mp.on('pageerror', e => errs.push(String(e)));
  await mp.goto(URL0); await mp.waitForFunction("document.querySelectorAll('#profile option').length>3");
  await mp.evaluate(c => { const f = [12, 22].map(line => ({ severity: 'warning', line, feedback: true, msg: "safety: condition 'rt_reset.Q AND NOT estop_ok' is always FALSE here (every case is already taken by the earlier branch 'estop_active'; estop_active := NOT estop_ok)" }));
    renderTL({ provider: 'claude', model: 'claude-test', kept: 0, timeline: [{ round: 0, code: c, issues: f, errors: 0, warnings: 2, ms: 900, more: true }, { round: 1, code: c, issues: [{ severity: 'error', line: 3, msg: 'x' }], errors: 1, warnings: 0, ms: 800 }] });
    document.getElementById('gentl').scrollIntoView({ block: 'start' }); }, PUMP);
  const ow = await mp.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth + 1 && document.querySelector('#gentl .tl').scrollWidth <= document.querySelector('#gentl .tl').clientWidth + 1);
  ok('QA1UI-11 手機寬度(390px)時間軸的警告完整換行,沒有水平捲動', ow);
  await mp.waitForTimeout(150); await mp.screenshot({ path: S + '04_mobile.png' });
  await m.close();

  ok('QA1UI-12 無 JS 例外', errs.length === 0, errs.join(' | ').slice(0, 200));
  await b.close(); stub.close();
  const fail = res.filter(r => !r.pass).length;
  console.log(`\n${res.length - fail}/${res.length} PASS`);
  fs.writeFileSync(S + 'results.json', JSON.stringify(res, null, 1));
  process.exit(fail ? 1 : 0);
})().catch(e => { console.error(e); stub.close(); process.exit(1); });

// F2h QA2 + QA3 UI 測試:檔案 / 內容太大看得到原因(不再是連線中斷)、錯誤訊息寫出改法(INT_TO_INT、列舉轉整數、輸入位址重疊)、
// 輸入位址重疊在產生時回饋 LLM(時間軸)、手機寬度。LLM 以本機假 Claude 端點取代(結果固定、不需金鑰);程式取自 tests/test_qa3.py。
// 先啟動 `python -m plc_st serve --port 8765`,再執行:NODE_PATH=$(npm root -g) node tests/ui_qa23.js [截圖資料夾]
const { chromium } = require('playwright');
const fs = require('fs');
const http = require('http');
const os = require('os');
const path = require('path');
const S = path.resolve(process.argv[2] || 'docs/screenshots/qa23') + '/';
const URL0 = process.env.PLC_URL || 'http://127.0.0.1:8765/';
const STUB_PORT = +(process.env.STUB_PORT || 8822);
fs.mkdirSync(S, { recursive: true });

const PUMP = fs.readFileSync(path.join(__dirname, 'test_qa3.py'), 'utf8').match(/\nADDR = """([\s\S]*?)"""/)[1];
const FIXED = PUMP.replace('%ID0', '%ID1');
const SCN = { steps: [{ set: { stop_ok: true, level: 50 }, cycles: 1, expect: { pump: false } }, { set: { start_pb: true }, cycles: 1, expect: { pump: true } },
  { set: { start_pb: false, level: 10 }, cycles: 1, expect: { pump: false } }, { set: { level: 60, start_pb: true }, cycles: 1, expect: { pump: true } }] };
const MSG = `TYPE E_State : (Idle, Run := 5, Done); END_TYPE
PROGRAM Tank
VAR
  start_pb AT %IX0.0 : BOOL;
  level AT %ID0 : REAL;
END_VAR
VAR_INPUT raw : INT; END_VAR
VAR_OUTPUT pct, hmi_state : INT; pump : BOOL; END_VAR
VAR st : E_State; END_VAR
IF start_pb AND level > 20.0 THEN st := E_State#Run; ELSE st := E_State#Idle; END_IF;
pct := INT_TO_INT(raw);
hmi_state := st;
pump := st = E_State#Run;
END_PROGRAM
`;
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
  const shot = async f => { await pg.waitForTimeout(250); await pg.screenshot({ path: S + f }); };
  const T = async t => { await pg.click(`#nav button[data-t=${t}]`); };
  const ready = () => pg.waitForFunction("document.querySelectorAll('#profile option').length>3");
  const flat = s => s.replace(/\s+/g, ' ');
  const noToast = () => pg.evaluate(() => { document.getElementById('toasts').innerHTML = ''; });
  await pg.goto(URL0); await ready();
  await pg.evaluate(() => { try { localStorage.clear(); } catch (e) {} });
  await pg.reload(); await ready();

  // ---- 1. QA2:太大的檔案 / 內容 ----
  const tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'qa23-'));
  const big = path.join(tmp, 'drive_manual.pdf'), txt = path.join(tmp, 'requirement.txt'), small = path.join(tmp, 'pump_sop.md');
  for (const f of [big, txt]) { fs.closeSync(fs.openSync(f, 'w')); fs.truncateSync(f, 40e6); }
  fs.writeFileSync(small, '# 泵浦 SOP\n停泵後 5 秒才能再啟動。\n');
  const posts = []; pg.on('request', r => { if (r.method() === 'POST') posts.push(r.url()); });
  await T('rag');
  await pg.setInputFiles('#ragfile', [big, small]);
  await pg.click('button:has-text("加入索引")');
  await pg.waitForFunction("document.getElementById('ragst').textContent.includes('沒有加入')", null, { timeout: 15000 });
  const rs = flat(await pg.innerText('#ragst'));
  ok('QA23UI-01 40 MB 的檔案:寫出檔案大小、上限與做法,同一批的小檔照常加入', rs.includes('drive_manual.pdf:檔案太大(40.0 MB),上限 37 MB,請拆成幾個較小的檔案') && /索引共 \d+ 個片段/.test(rs) && rs.includes('1 份沒有加入'), rs);
  ok('QA23UI-02 太大的檔案不會送到伺服器', posts.filter(u => u.endsWith('/api/rag/add')).length === 1, String(posts.length));
  await shot('01_file_too_large.png'); await noToast();
  await T('gen');
  await pg.setInputFiles('#reqfile', txt);
  await pg.waitForFunction("document.getElementById('toasts').textContent.includes('檔案太大')", null, { timeout: 5000 });
  ok('QA23UI-03 需求檔同樣先擋下,需求欄不變', (await pg.inputValue('#req')).length < 5000);
  await noToast();
  // 真的送出 60 MB:瀏覽器收得到 413 與原因(修正前是 Failed to fetch)
  const e413 = await pg.evaluate(async () => { try { await api('/api/rag/add', { name: 'x', base64: 'A'.repeat(60e6) }); return 'no error'; } catch (e) { return `${e.status} ${e.message}`; } });
  ok('QA23UI-04 送出 60 MB:瀏覽器收到 413 與原因', /^413 內容太大:60\.0 MB,上限 50 MB/.test(e413), e413.slice(0, 120));

  // ---- 2. QA3:訊息寫出改法 ----
  await pg.fill('#code', MSG);
  await pg.click('button:has-text("靜態檢查")');
  await pg.waitForFunction("/檢查 1 錯 \\/ 2 警告/.test(document.getElementById('st_chk').textContent)", null, { timeout: 5000 });
  if (await pg.isHidden('#chkout')) await pg.click('#drawer [role=button]');
  const dw = flat(await pg.innerText('#chkout'));
  ok('QA23UI-05 INT_TO_INT:寫出不需要轉換、改成什麼', dw.includes('line 11: unknown function INT_TO_INT: raw is already INT, so no conversion is needed; write raw instead of INT_TO_INT(raw)'), dw.slice(0, 200));
  ok('QA23UI-06 列舉轉整數:寫出可以直接貼上的 CASE', dw.includes('CASE st OF E_State#Idle: hmi_state := 0; E_State#Run: hmi_state := 5; E_State#Done: hmi_state := 6; END_CASE;'));
  ok('QA23UI-07 輸入位址重疊:兩邊的位址、佔用的位元組、沒用到的位址', dw.includes('line 5: safety: input level at %ID0 (REAL, bytes 0-3 in this profile) overlaps start_pb at %IX0.0') && dw.includes('%ID1 is free in this program'));
  await shot('02_messages.png');
  const paste = 'CASE st OF E_State#Idle: hmi_state := 0; E_State#Run: hmi_state := 5; E_State#Done: hmi_state := 6; END_CASE;';
  await pg.click('#drawer [role=button]');
  await pg.fill('#code', MSG.replace('INT_TO_INT(raw)', 'raw').replace('hmi_state := st;', paste).replace('%ID0', '%ID1')); await pg.click('button:has-text("靜態檢查")');
  await pg.waitForFunction("/✔ 檢查 0 錯 \\/ 0 警告/.test(document.getElementById('st_chk').textContent)", null, { timeout: 5000 });
  ok('QA23UI-08 三項都照訊息改 → 0 錯 0 警告', true);

  // ---- 3. 產生:輸入位址重疊回饋 LLM ----
  await T('set');
  await pg.selectOption('#prov', 'claude'); await pg.fill('#model', 'claude-test');
  await pg.fill('#key', 'sk-ant-test-not-real'); await pg.fill('#base', `http://127.0.0.1:${STUB_PORT}`); await pg.fill('#rounds', '3');
  await T('test');
  await pg.evaluate(s => { scnMode('json', true); document.getElementById('scn').value = s; scnFromJson(); }, JSON.stringify(SCN));
  await T('gen');
  await pg.evaluate(() => { document.getElementById('usescn').checked = true; });
  await pg.fill('#req', '泵站:按啟動運轉,液位低於 20 停止,停止接點為常閉');
  replies = [PUMP, FIXED]; hold = 300; await pg.click('#genbtn');
  await pg.waitForFunction("document.getElementById('genst').textContent.includes('完成(') && genCtl === null", null, { timeout: 15000 });
  const tl = flat(await pg.innerText('#gentl'));
  ok('QA23UI-09 情境不通過時,修正 prompt 同時寫出重疊的位址', prompts.length === 2 && prompts[1].includes('scenario step') && prompts[1].includes('level at %ID0') && prompts[1].includes('start_pb at %IX0.0 and stop_ok at %IX0.1') && prompts[1].includes('%ID1 is free'), String(prompts.length));
  ok('QA23UI-10 時間軸的初稿同時顯示情境錯誤和位址重疊(原因)', tl.includes('scenario step #2') && tl.includes('⚠ 1 項安全警告,和錯誤一起回饋 LLM') && tl.includes('overlaps start_pb at %IX0.0 and stop_ok at %IX0.1'), tl.slice(0, 300));
  ok('QA23UI-11 一輪修正後通過,編輯器是修正後的程式', tl.includes('✔ 經 1 輪修正後通過') && (await pg.inputValue('#code')).trim() === FIXED.trim(), tl.slice(0, 160));
  await noToast();
  await pg.evaluate(() => document.getElementById('gentl').scrollIntoView({ block: 'start' }));
  await shot('03_generate.png');

  // ---- 4. 手機寬度 ----
  const m = await b.newContext({ viewport: { width: 390, height: 844 }, deviceScaleFactor: 2, isMobile: true, hasTouch: true });
  const mp = await m.newPage(); mp.on('pageerror', e => errs.push(String(e)));
  await mp.goto(URL0); await mp.waitForFunction("document.querySelectorAll('#profile option').length>3");
  await mp.click('#nav button[data-t=code]');
  await mp.fill('#code', MSG); await mp.click('button:has-text("靜態檢查")');
  await mp.waitForFunction("/檢查 1 錯/.test(document.getElementById('st_chk').textContent)", null, { timeout: 5000 });
  if (await mp.isHidden('#chkout')) await mp.click('#drawer [role=button]');
  const ow = await mp.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth + 1 && document.getElementById('chkout').scrollWidth <= document.getElementById('chkout').clientWidth + 1);
  ok('QA23UI-12 手機寬度(390px)較長的訊息完整換行,沒有水平捲動', ow);
  await mp.waitForTimeout(250); await mp.screenshot({ path: S + '04_mobile.png' });
  await m.close();

  ok('QA23UI-13 無 JS 例外', errs.length === 0, errs.join(' | ').slice(0, 200));
  await b.close(); stub.close(); fs.rmSync(tmp, { recursive: true, force: true });
  const fail = res.filter(r => !r.pass).length;
  console.log(`\n${res.length - fail}/${res.length} PASS`);
  fs.writeFileSync(S + 'results.json', JSON.stringify(res, null, 1));
  process.exit(fail ? 1 : 0);
})().catch(e => { console.error(e); stub.close(); process.exit(1); });

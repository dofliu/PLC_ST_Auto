// E1(= D2d)UI 測試:工控安全 lint(U11 CASE 永假分支、U12 分支內計時器、U13 危險側預設值)、
// U20 非安全等級提示(產生頁/匯出頁)、U10 Gemini 預設模型顯示、點位表預覽的安全提醒。
// 產生流程以本機假 Claude 端點(127.0.0.1:8797)取代真實 API:初稿 = 使用者實測最小重現(含永假分支),
// 修正輪回傳修好的版本;確認 error 會回饋 LLM、warning 不回饋。結果固定、不需金鑰、不產生費用。
// 先啟動 `python -m plc_st serve --port 8765`,再執行:NODE_PATH=$(npm root -g) node tests/ui_e1.js [截圖資料夾]
const { chromium } = require('playwright');
const fs = require('fs');
const http = require('http');
const path = require('path');
const S = path.resolve(process.argv[2] || 'docs/screenshots/e1') + '/';
const URL0 = process.env.PLC_URL || 'http://127.0.0.1:8765/';
const STUB_PORT = +(process.env.STUB_PORT || 8797);
fs.mkdirSync(S, { recursive: true });

// 使用者實測(大型多軸設備)的最小重現:從 110 啟動時要先解除機構鎖定,判斷卻寫在 40 的分支內
const FIELD = `PROGRAM Main
VAR_INPUT
  I_EStop : BOOL := TRUE;
  I_DumpOk : BOOL := TRUE;
  I_Start : BOOL;
END_VAR
VAR_OUTPUT
  Q_Unlock : BOOL;
  Q_Move : BOOL;
END_VAR
VAR
  st : INT := 110;
  tMove : TON;
END_VAR
CASE st OF
  110:
    IF I_Start THEN st := 40; END_IF;
  40:
    IF st = 110 THEN
      Q_Unlock := TRUE;
    END_IF;
    Q_Move := TRUE;
    tMove(IN := TRUE, PT := T#5s);
    IF tMove.Q THEN st := 50; END_IF;
END_CASE;
END_PROGRAM`;
const FIXED = FIELD.replace('    IF st = 110 THEN\n      Q_Unlock := TRUE;\n    END_IF;\n', '');
const prompts = [];
const stub = http.createServer((req, res) => {
  let body = ''; req.on('data', c => body += c);
  req.on('end', () => {
    let p = {}; try { p = JSON.parse(body); } catch (e) {}
    const user = ((p.messages || [])[0] || {}).content || '';
    prompts.push({ system: p.system || '', user });
    const code = user.includes('Your previous answer:') ? FIXED : FIELD;
    res.writeHead(200, { 'Content-Type': 'application/json' });
    res.end(JSON.stringify({ content: [{ type: 'text', text: '```st\n' + code + '\n```' }], stop_reason: 'end_turn', usage: { input_tokens: 800, output_tokens: 300 } }));
  });
});

const TAGS = 'name,type,direction,init,comment,address\nI_EStop,BOOL,IN,TRUE,急停(NC)\nI_Start,BOOL,IN,,啟動\nGuardLocked,BOOL,VAR,TRUE,護門鎖定回授,%IX0.3\nQ_Move,BOOL,OUT,,移動';

(async () => {
  await new Promise(r => stub.listen(STUB_PORT, '127.0.0.1', r));
  const b = await chromium.launch();
  const ctx = await b.newContext({ viewport: { width: 1440, height: 900 }, deviceScaleFactor: 2 });
  const pg = await ctx.newPage();
  const errs = []; pg.on('pageerror', e => errs.push(String(e)));
  const res = []; const ok = (n, c, d = '') => { res.push({ name: n, pass: !!c, detail: d }); console.log((c ? 'PASS ' : 'FAIL ') + n + (d ? '  [' + d + ']' : '')); };
  const shot = async (f, keepToast) => { if (!keepToast) await pg.evaluate(() => { document.getElementById('toasts').innerHTML = ''; }); await pg.waitForTimeout(150); await pg.screenshot({ path: S + f }); };
  const T = async t => { await pg.click(`#nav button[data-t=${t}]`); };
  const ready = () => pg.waitForFunction("document.querySelectorAll('#profile option').length>3");
  await pg.goto(URL0); await ready();
  await pg.evaluate(() => { try { localStorage.clear(); } catch (e) {} });
  await pg.reload(); await ready();

  // ---- 1. 靜態檢查:三種 safety 訊息 ----
  await pg.fill('#code', FIELD);
  await pg.click('button:has-text("靜態檢查")');
  await pg.waitForFunction("/檢查 1 錯 \\/ 3 警告/.test(document.getElementById('st_chk').textContent)", null, { timeout: 5000 });
  ok('E1UI-01 實測重現:狀態列 ✘ 檢查 1 錯 / 3 警告', true, await pg.innerText('#st_chk'));
  if (await pg.isHidden('#chkout')) await pg.click('#drawer [role=button]');
  const dw = await pg.innerText('#chkout');
  ok('E1UI-02 U11 error:第 19 行「st = 110」在 CASE 分支 40 內永遠為 FALSE', /error\s+line 19: safety: condition 'st = 110' is always FALSE inside CASE st branch 40/.test(dw), dw.replace(/\n/g, ' | ').slice(0, 200));
  ok('E1UI-03 U12 warning:第 23 行 TON tMove 只在分支內呼叫(說明立刻到期、建議改法)', /warning\s+line 23: safety: TON tMove is only called inside IF\/CASE branches/.test(dw) && dw.includes('tMove(IN := FALSE)'));
  ok('E1UI-04 U13 warning:第 3、4 行 I_EStop / I_DumpOk 預設 TRUE', /line 3: safety: safety-related input I_EStop defaults to TRUE/.test(dw) && /line 4: safety: safety-related input I_DumpOk defaults to TRUE/.test(dw));
  const gut = await pg.evaluate(() => [...document.querySelectorAll('#gutter > div')].filter(d => /\b(er|wn)\b/.test(d.className)).map(d => d.textContent + ':' + (d.className.includes('er') ? 'er' : 'wn')).join(','));
  ok('E1UI-05 行號標記:19 為錯誤、3/4/23 為警告', gut.includes('19:er') && gut.includes('3:wn') && gut.includes('4:wn') && gut.includes('23:wn'), gut);
  await pg.click('#chkout .iss.er');
  const ln = await pg.evaluate(() => { const t = document.getElementById('code'); return t.value.slice(0, t.selectionStart).split('\n').length; });
  ok('E1UI-06 點錯誤訊息跳到第 19 行', ln === 19, String(ln));
  await shot('01_safety_lint.png');
  await pg.click('#drawer [role=button]');

  // ---- 2. 修好後乾淨 ----
  const CLEAN = FIXED.replace('I_EStop : BOOL := TRUE', 'I_EStop : BOOL').replace('I_DumpOk : BOOL := TRUE', 'I_DumpOk : BOOL')
    .replace('    tMove(IN := TRUE, PT := T#5s);\n', '').replace('CASE st OF', 'tMove(IN := st = 40, PT := T#5s);\nCASE st OF');
  await pg.fill('#code', CLEAN);
  await pg.click('button:has-text("靜態檢查")');
  await pg.waitForFunction("/✔ 檢查 0 錯 \\/ 0 警告/.test(document.getElementById('st_chk').textContent)", null, { timeout: 5000 });
  ok('E1UI-07 依建議改寫(計時器移到分支外、輸入預設 FALSE、刪除永假判斷)後 0 錯 0 警告', true);

  // ---- 3. 產生:error 回饋 LLM 修正,warning 只列出 ----
  await T('set');
  await pg.selectOption('#prov', 'claude'); await pg.fill('#model', 'claude-test');
  await pg.fill('#key', 'sk-ant-test-not-real'); await pg.fill('#base', `http://127.0.0.1:${STUB_PORT}`); await pg.fill('#rounds', '2');
  await T('gen');
  await pg.evaluate(() => { document.getElementById('usescn').checked = false; });
  await pg.fill('#req', '從 110 狀態啟動時先解除機構鎖定,再移動 5 秒');
  await pg.click('#genbtn');
  await pg.waitForFunction("document.getElementById('genst').textContent.includes('完成(')", null, { timeout: 15000 });
  const tl = await pg.innerText('#gentl');
  ok('E1UI-08 時間軸:初稿 ✘ 1 錯(永假分支)→ 第 1 輪修正 ✔(仍有 3 警告)', (await pg.locator('#gentl li[data-k]').count()) === 2 && tl.includes('✘ 1 錯') && tl.includes('✔ 通過 · 3 警告'), tl.replace(/\n/g, ' ').slice(0, 200));
  const rep = (prompts[1] || {}).user || '';
  ok('E1UI-09 修正 prompt 帶 safety error,不帶 warning', prompts.length === 2 && rep.includes("safety: condition 'st = 110' is always FALSE") && !rep.includes('TON tMove is only called') && !rep.includes('defaults to TRUE'));
  ok('E1UI-10 system prompt 含工控安全規則(計時器在分支外、CASE 選擇子、安全輸入預設 FALSE)', /OUTSIDE IF\/CASE branches/.test(prompts[0].system) && /fail-safe/.test(prompts[0].system));
  ok('E1UI-11 產生頁顯示「非安全等級控制邏輯」提示(ISO 13849 / IEC 61508)', await pg.isVisible('#gensafe') && /非安全等級.*ISO 13849 \/ IEC 61508/s.test(await pg.innerText('#gensafe')));
  const gbg = await pg.evaluate(() => { const b = document.querySelector('#genout .iss.wn'); if (!b) return 'none'; const cs = getComputedStyle(b); return cs.backgroundColor + '|' + (b.scrollWidth <= b.parentElement.clientWidth + 1); });
  ok('E1UI-11b 產生結果的警告清單以文字樣式顯示(原本是預設藍色按鈕、文字看不清楚),不超出卡片寬度', gbg === 'rgba(0, 0, 0, 0)|true', gbg);
  await pg.evaluate(() => document.getElementById('genout').scrollIntoView({ block: 'center' }));
  await shot('02_generate_repair_notice.png');

  // ---- 4. 匯出頁提示 ----
  await T('exp');
  await pg.waitForFunction("document.querySelectorAll('#expcards .xcard').length>=5", null, { timeout: 10000 });
  ok('E1UI-12 匯出頁顯示「非安全等級控制邏輯」提示', await pg.isVisible('#expsafe') && (await pg.innerText('#expsafe')).includes('Non-Safety-Rated'));
  await shot('03_export_notice.png');

  // ---- 5. 點位表預覽:安全提醒 ----
  await T('gen');
  await pg.fill('#tags', TAGS);
  await pg.waitForFunction("document.getElementById('tagpv').textContent.includes('安全提醒')", null, { timeout: 5000 });
  const pv = await pg.innerText('#tagpv');
  const warnRows = await pg.locator('#tagpv tr.warn').count();
  ok('E1UI-13 點位表預覽:⚠ 2 項安全提醒(I_EStop、%I 位址的 GuardLocked 預設 TRUE),仍可轉成 VAR 宣告', pv.includes('⚠ 2 項安全提醒') && warnRows === 2 && pv.includes('可轉成 VAR 宣告') && pv.includes('斷線'), pv.replace(/\n/g, ' ').slice(0, 200));
  await pg.evaluate(() => document.getElementById('tagpv').scrollIntoView({ block: 'center' }));
  await shot('04_tag_preview_warn.png');

  // ---- 6. U10 Gemini 預設模型 ----
  await T('set');
  await pg.fill('#model', '');
  await pg.selectOption('#prov', 'gemini');
  const ph = await pg.getAttribute('#model', 'placeholder');
  ok('E1UI-14 Provider 選 gemini 時 Model 欄顯示「預設 gemini-2.5-flash」(2.0 已下架)', ph === '預設 gemini-2.5-flash', ph);
  await pg.selectOption('#prov', 'openai');
  ok('E1UI-15 切換 provider 時預設模型跟著變(openai → gpt-4o)', (await pg.getAttribute('#model', 'placeholder')) === '預設 gpt-4o');
  await pg.selectOption('#prov', 'gemini');
  await pg.evaluate(() => document.getElementById('prov').closest('.card').scrollIntoView({ block: 'center' }));
  await shot('05_gemini_default_model.png');

  // ---- 7. 手機寬度 ----
  const m = await b.newContext({ viewport: { width: 390, height: 844 }, deviceScaleFactor: 2, isMobile: true, hasTouch: true });
  const mp = await m.newPage(); mp.on('pageerror', e => errs.push(String(e)));
  await mp.goto(URL0); await mp.waitForFunction("document.querySelectorAll('#profile option').length>3");
  await mp.evaluate(() => document.getElementById('gensafe').scrollIntoView({ block: 'center' }));
  const ow = await mp.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth + 1);
  ok('E1UI-16 手機寬度(390px)提示可讀且無水平捲動', ow && await mp.isVisible('#gensafe'));
  await mp.waitForTimeout(150); await mp.screenshot({ path: S + '06_mobile_notice.png' });
  await m.close();

  ok('E1UI-17 無 JS 例外', errs.length === 0, errs.join(' | ').slice(0, 200));
  await b.close(); stub.close();
  const fail = res.filter(r => !r.pass).length;
  console.log(`\n${res.length - fail}/${res.length} PASS`);
  fs.writeFileSync(S + 'results.json', JSON.stringify(res, null, 1));
  process.exit(fail ? 1 : 0);
})().catch(e => { console.error(e); stub.close(); process.exit(1); });

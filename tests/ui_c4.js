// C4 UI 測試:LLM 服務錯誤(額度用完 402、非 JSON 503)時,產生頁顯示服務端的錯誤說明,而不是只有「HTTP Error 402」。
// 以本機假 OpenAI 端點(127.0.0.1:8799)取代真實 API,結果固定、不需金鑰、不產生費用。
// 先啟動 `python -m plc_st serve --port 8765`,再執行:NODE_PATH=$(npm root -g) node tests/ui_c4.js [截圖資料夾]
const { chromium } = require('playwright');
const fs = require('fs');
const http = require('http');
const path = require('path');
const S = path.resolve(process.argv[2] || 'docs/screenshots/c4') + '/';
const URL0 = process.env.PLC_URL || 'http://127.0.0.1:8765/';
const STUB_PORT = +(process.env.STUB_PORT || 8799);
fs.mkdirSync(S, { recursive: true });

let mode = '402', calls = 0;
const GOOD = 'PROGRAM Main\nVAR_INPUT\n  start : BOOL;\n  stop : BOOL;\nEND_VAR\nVAR_OUTPUT\n  motor : BOOL;\nEND_VAR\nmotor := (start OR motor) AND NOT stop;\nEND_PROGRAM';
const stub = http.createServer((req, res) => {
  let body = ''; req.on('data', c => body += c);
  req.on('end', () => {
    calls++;
    if (mode === 'mid' && calls === 1) {  // 初稿有錯(未宣告變數)→ 第 1 輪修正時服務回 402
      res.writeHead(200, { 'Content-Type': 'application/json' });
      res.end(JSON.stringify({ choices: [{ message: { content: '```st\n' + GOOD.replace('END_PROGRAM', 'ghost := TRUE;\nEND_PROGRAM') + '\n```' } }] }));
    } else if (mode === '402' || mode === 'mid') {
      res.writeHead(402, { 'Content-Type': 'application/json' });
      res.end(JSON.stringify({ error: { code: 402, message: 'Your prepayment credits are depleted. Please go to the billing page to top up.', status: 'RESOURCE_EXHAUSTED' } }));
    } else if (mode === '503') {
      res.writeHead(503, { 'Content-Type': 'text/html' });
      res.end('<html><body>upstream busy, retry later</body></html>');
    } else {
      res.writeHead(200, { 'Content-Type': 'application/json' });
      res.end(JSON.stringify({ choices: [{ message: { content: '```st\n' + GOOD + '\n```' } }], usage: { prompt_tokens: 10, completion_tokens: 20 } }));
    }
  });
});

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

  await pg.fill('#req', '按下 start 馬達啟動並自保持,按下 stop 停止');
  await T('set');
  await pg.selectOption('#prov', 'openai'); await pg.fill('#model', 'gpt-test');
  await pg.fill('#key', 'sk-test-not-real'); await pg.fill('#base', `http://127.0.0.1:${STUB_PORT}/v1`); await pg.fill('#rounds', '1');
  await T('gen');
  await pg.evaluate(() => { document.getElementById('usescn').checked = false; });

  // ---- 1. 402 額度用完:顯示 HTTP 狀態 + 服務端說明 ----
  mode = '402';
  await pg.click('#genbtn');
  await pg.waitForFunction("!document.getElementById('genout').hidden && document.getElementById('genout').textContent.includes('HTTP')", null, { timeout: 15000 });
  const e402 = await pg.innerText('#genout');
  ok('C4UI-01 402 錯誤顯示 HTTP 狀態碼與原因', e402.includes('HTTP 402 Payment Required'), e402.slice(0, 160));
  ok('C4UI-02 顯示服務端說明(額度用完),使用者知道要去加值', e402.includes('prepayment credits are depleted'));
  ok('C4UI-03 錯誤訊息不含 API 金鑰', !e402.includes('sk-test-not-real'));
  ok('C4UI-04 失敗後產生鈕恢復、停止鈕隱藏', !(await pg.isDisabled('#genbtn')) && await pg.isHidden('#genstop'));
  const tl0 = await pg.innerText('#gentl');
  ok('C4UI-04b 產生流程不再停在「初稿產生中/進行中」,標示產生失敗', (await pg.locator('#gentl li.pend').count()) === 0 && !tl0.includes('進行中') && tl0.includes('產生失敗(初稿未完成)'), tl0.replace(/\n/g, ' ').slice(0, 120));
  await shot('01_api_402_credits_depleted.png', true);

  // ---- 2. 503 非 JSON 本文:顯示本文摘要 ----
  mode = '503';
  await pg.click('#genbtn');
  // 503 會先自動重試 3 次(等 2 + 4 + 8 = 14 秒,QA5)才顯示錯誤,時限要比這段等待多留餘裕
  await pg.waitForFunction("document.getElementById('genout').textContent.includes('HTTP 503')", null, { timeout: 45000 });
  const e503 = await pg.innerText('#genout');
  ok('C4UI-05 503 非 JSON 回應顯示本文摘要', e503.includes('HTTP 503 Service Unavailable') && e503.includes('upstream busy'), e503.slice(0, 160));
  await shot('02_api_503_html_body.png', true);

  // ---- 3. 初稿完成後、第 1 輪修正時服務錯誤:保留初稿、標示第 1 輪未完成 ----
  mode = 'mid'; calls = 0;
  await pg.click('#genbtn');
  await pg.waitForFunction("document.getElementById('genout').textContent.includes('HTTP 402')", null, { timeout: 15000 });
  const tl1 = await pg.innerText('#gentl');
  ok('C4UI-05b 修正輪中斷:保留初稿 1 輪、標示第 1 輪修正未完成、無進行中列', (await pg.locator('#gentl li[data-k]').count()) === 1 && tl1.includes('產生失敗(第 1 輪修正未完成)') && (await pg.locator('#gentl li.pend').count()) === 0 && (await pg.inputValue('#code')).includes('ghost := TRUE;'), tl1.replace(/\n/g, ' ').slice(0, 140));
  ok('C4UI-05c 狀態列「檢查」與最後一輪一致(1 錯),不是之前的舊狀態', (await pg.innerText('#st_chk')).includes('1 錯'), await pg.innerText('#st_chk'));
  await pg.evaluate(() => document.getElementById('gentl').scrollIntoView({ block: 'center' }));
  await shot('03_api_fail_during_repair.png');

  // ---- 4. 同一設定、服務恢復後正常產生 ----
  mode = 'ok';
  await pg.click('#genbtn');
  await pg.waitForFunction("document.getElementById('genst').textContent.includes('完成(')", null, { timeout: 15000 });
  ok('C4UI-06b 產生完成後狀態列「檢查」為 0 錯', (await pg.innerText('#st_chk')).includes('0 錯'), await pg.innerText('#st_chk'));
  ok('C4UI-06 服務恢復後同一設定產生成功、錯誤區塊清除', (await pg.inputValue('#code')).includes('motor := (start OR motor) AND NOT stop;') && (await pg.isHidden('#genout') || !(await pg.innerText('#genout')).includes('HTTP')));
  await shot('04_api_recovered.png');

  ok('C4UI-07 無 JS 例外', errs.length === 0, errs.join(' | ').slice(0, 200));
  await b.close(); stub.close();
  const fail = res.filter(r => !r.pass).length;
  console.log(`\n${res.length - fail}/${res.length} PASS`);
  fs.writeFileSync(S + 'results.json', JSON.stringify(res, null, 1));
  process.exit(fail ? 1 : 0);
})().catch(e => { console.error(e); stub.close(); process.exit(1); });

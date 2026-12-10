// E5 UI 測試(= D2c):
//  U4 依 Profile 把方言規則注入 system prompt —— 假 LLM 端點收到的 system 訊息含平台規則(Rockwell / S7-1200),
//     iec 沒有平台規則;產生時間軸顯示「<profile> 平台規則 N 條」徽章(滑過顯示全文)。
//  U3a 產生時間軸顯示每輪與總計 input/output tokens(服務端回報值);設定頁填入單價後估算費用(改單價即時重算、會記住);
//     服務未回報用量時明確顯示「未回報」;回應被截斷時,已消耗的 token(含失敗那一次)仍顯示;mock 不顯示 tokens。
// 以本機假 OpenAI 相容端點(127.0.0.1:8796)取代真實 API:結果固定、不需金鑰、不產生費用(不是 LLM 評測)。
// 先啟動 `python -m plc_st serve --port 8765`,再執行:NODE_PATH=$(npm root -g) node tests/ui_e5.js [截圖資料夾]
const { chromium } = require('playwright');
const fs = require('fs');
const http = require('http');
const path = require('path');
const S = path.resolve(process.argv[2] || 'docs/screenshots/e5') + '/';
const URL0 = process.env.PLC_URL || 'http://127.0.0.1:8765/';
const STUB_PORT = +(process.env.STUB_PORT || 8796);
fs.mkdirSync(S, { recursive: true });

const GOOD = 'PROGRAM Main\nVAR_INPUT\n  start : BOOL;\n  stop : BOOL;\nEND_VAR\nVAR_OUTPUT\n  motor : BOOL;\nEND_VAR\nmotor := (start OR motor) AND NOT stop;\nEND_PROGRAM';
const BAD = GOOD.replace('AND NOT stop;', 'AND NOT stop AND ghost;');  // 初稿引用未宣告變數 → 修正 1 輪
let mode = 'repair', n = 0;
const systems = [];  // 每次呼叫收到的 system 訊息
const stub = http.createServer((req, res) => {
  let body = ''; req.on('data', c => body += c);
  req.on('end', () => {
    let p = {}; try { p = JSON.parse(body); } catch (e) {}
    systems.push(((p.messages || [])[0] || {}).content || '');
    n++;
    const reply = (code, usage, finish = 'stop') => res.end(JSON.stringify({ choices: [{ message: { content: code }, finish_reason: finish }], ...(usage ? { usage } : {}) }));
    res.writeHead(200, { 'Content-Type': 'application/json' });
    if (mode === 'repair') reply('```st\n' + (n === 1 ? BAD : GOOD) + '\n```', n === 1 ? { prompt_tokens: 1200, completion_tokens: 150 } : { prompt_tokens: 1800, completion_tokens: 210 });
    else if (mode === 'nousage') reply('```st\n' + GOOD + '\n```', null);
    else if (mode === 'cut') reply('```st\nPROGRAM Main\nVAR_INPUT\n  start : BOOL;\n', { prompt_tokens: 1500, completion_tokens: 4096 }, 'length');
    else reply('```st\n' + GOOD + '\n```', { prompt_tokens: 900, completion_tokens: 125 });
  });
});

(async () => {
  await new Promise(r => stub.listen(STUB_PORT, '127.0.0.1', r));
  const b = await chromium.launch();
  const ctx = await b.newContext({ viewport: { width: 1440, height: 900 }, deviceScaleFactor: 2 });
  const pg = await ctx.newPage();
  const errs = []; pg.on('pageerror', e => errs.push(String(e)));
  const res = []; const ok = (nm, c, d = '') => { res.push({ name: nm, pass: !!c, detail: d }); console.log((c ? 'PASS ' : 'FAIL ') + nm + (d ? '  [' + d + ']' : '')); };
  const shot = async (f, p = pg, keepToast) => { if (!keepToast) await p.evaluate(() => { document.getElementById('toasts').innerHTML = ''; }); await p.waitForTimeout(150); await p.screenshot({ path: S + f }); };
  const T = async (t, p = pg) => { await p.click(`#nav button[data-t=${t}]`); };
  const ready = (p = pg) => p.waitForFunction("document.querySelectorAll('#profile option').length>3");
  await pg.goto(URL0); await ready();
  await pg.evaluate(() => { try { localStorage.clear(); } catch (e) {} });
  await pg.reload(); await ready();

  const setup = async (p = pg) => {
    await T('set', p);
    await p.selectOption('#prov', 'openai'); await p.fill('#model', 'gpt-test');
    await p.fill('#key', 'sk-test-not-real'); await p.fill('#base', `http://127.0.0.1:${STUB_PORT}/v1`); await p.fill('#rounds', '2');
    await T('gen', p);
    await p.evaluate(() => { document.getElementById('usescn').checked = false; });
  };
  const generate = async (m, profile, p = pg, expectFail) => {
    mode = m; n = 0;
    await p.selectOption('#profile', profile);
    await T('gen', p);
    await p.click('#genbtn');
    if (expectFail) await p.waitForFunction("!document.getElementById('genout').hidden && document.getElementById('genout').textContent.length>0 && document.getElementById('genstop').hidden", null, { timeout: 15000 });
    else await p.waitForFunction("document.getElementById('genst').textContent.includes('完成(')", null, { timeout: 15000 });
    return { head: await p.locator('#gentl .tlhead').innerText(), rows: await p.locator('#gentl li .hint').allInnerTexts() };
  };
  const tokText = async (p = pg) => (await p.locator('#tltok').count()) ? p.locator('#tltok').innerText() : '';

  await pg.fill('#req', '按下 start 馬達啟動並自保持,按下 stop 停止');
  await setup();
  ok('E5UI-00 設定頁有輸入 / 輸出單價欄位,預設空白(不內建價格)', (await pg.inputValue('#pricein')) === '' && (await pg.inputValue('#priceout')) === '' && (await pg.locator('#pricehint').innerText()).includes('官方價目'));

  // ---- 1. Rockwell:平台規則送到 LLM、時間軸 tokens ----
  let r = await generate('repair', 'rockwell');
  const sysR = systems[systems.length - 1];
  ok('E5UI-01 Rockwell:LLM 收到的 system prompt 含平台規則(DINT 毫秒、手寫 one-shot、0 起算陣列),修正輪也帶著同一份',
     systems.length >= 2 && systems[systems.length - 2] === sysR && sysR.includes('Platform rules for rockwell') && sysR.includes('DINT milliseconds') && sysR.includes('R_TRIG / F_TRIG') && sysR.includes('ARRAY[0..9]'), `calls=${systems.length}`);
  const tok1 = await tokText();
  ok('E5UI-02 時間軸標頭顯示總計 tokens 輸入 3,000 / 輸出 360,未填單價時不顯示費用', tok1.includes('tokens 輸入 3,000 / 輸出 360') && !tok1.includes('$'), tok1);
  ok('E5UI-03 每一輪顯示該輪 tokens(初稿 1,200 / 150、第 1 輪修正 1,800 / 210)', r.rows.length === 2 && r.rows[0].includes('1,200 / 150 tokens') && r.rows[1].includes('1,800 / 210 tokens'), r.rows.join(' | '));
  const badge = await pg.locator('#tlrules').innerText(), title = await pg.locator('#tlrules').getAttribute('title');
  ok('E5UI-04 時間軸顯示「rockwell 平台規則 9 條」徽章,滑過顯示規則全文', badge === 'rockwell 平台規則 9 條' && title.includes('DINT milliseconds') && title.split('\n').length === 9, badge);
  await pg.evaluate(() => document.getElementById('gentl').scrollIntoView({ block: 'center' }));
  await shot('01_timeline_tokens_rockwell.png');

  // ---- 2. 單價 → 估算費用,即時重算、會記住 ----
  await T('set');
  await pg.fill('#pricein', '2.5'); await pg.fill('#priceout', '10');
  await pg.evaluate(() => document.getElementById('pricein').closest('.card').scrollIntoView({ block: 'center' }));
  await shot('02_settings_price.png');
  const calls0 = systems.length;
  await T('gen');
  const tok2 = await tokText(), rows2 = await pg.locator('#gentl li .hint').allInnerTexts();
  ok('E5UI-05 填入單價後不必重新產生,標頭估算 $0.0111、每輪 $0.0045 / $0.0066(USD / 百萬 tokens)',
     tok2.includes('估算 $0.0111') && rows2[0].includes('$0.0045') && rows2[1].includes('$0.0066') && systems.length === calls0, tok2 + ' | ' + rows2.join(' | '));
  await pg.evaluate(() => document.getElementById('gentl').scrollIntoView({ block: 'center' }));
  await shot('03_timeline_cost.png');

  await pg.reload(); await ready(); await T('set');
  ok('E5UI-06 重新整理後記住單價 2.5 / 10,API Key 仍不記住', (await pg.inputValue('#pricein')) === '2.5' && (await pg.inputValue('#priceout')) === '10' && (await pg.inputValue('#key')) === '');

  // ---- 3. S7-1200 與 iec ----
  await setup();
  r = await generate('good', 'siemens-s7-1200');
  const sysS = systems[systems.length - 1];
  ok('E5UI-07 S7-1200:system prompt 含型別限制(LINT / LTIME / DT)與 PROGRAM → FB + DB + OB、TON_TIME 規則;徽章 8 條',
     sysS.includes('Platform rules for siemens-s7-1200') && /Never declare LINT, ULINT, LWORD, LTIME, DT/.test(sysS) && sysS.includes('"P_FB"') && sysS.includes('TON_TIME')
     && (await pg.locator('#tlrules').innerText()) === 'siemens-s7-1200 平台規則 8 條', (await pg.locator('#tlrules').innerText()));
  ok('E5UI-08 單輪通過:tokens 輸入 900 / 輸出 125 · 估算 $0.0035', (await tokText()).includes('tokens 輸入 900 / 輸出 125 · 估算 $0.0035'), await tokText());
  r = await generate('good', 'iec');
  const sysI = systems[systems.length - 1];
  ok('E5UI-09 iec:沒有平台規則段落、不顯示平台規則徽章(可攜性規則仍在)',
     sysI.includes('Target platform: iec') && !sysI.includes('Platform rules') && sysI.includes('END_IF; END_CASE;') && (await pg.locator('#tlrules').count()) === 0);

  // ---- 4. 服務未回報用量、回應被截斷、mock ----
  r = await generate('nousage', 'iec');
  ok('E5UI-10 服務端回應沒有附用量時,標頭與該輪明確顯示「tokens 未回報」(不顯示 0 或費用)', (await tokText()) === 'tokens 未回報' && r.rows[0].includes('tokens 未回報') && !r.head.includes('$'), r.head);
  r = await generate('cut', 'rockwell', pg, true);
  const tok4 = await tokText(), out4 = await pg.innerText('#genout');
  ok('E5UI-11 回應被截斷而產生失敗時,仍顯示已消耗的 tokens 與費用(輸入 1,500 / 輸出 4,096 · 估算 $0.0447)',
     r.head.includes('產生失敗') && tok4.includes('tokens 輸入 1,500 / 輸出 4,096') && tok4.includes('估算 $0.0447') && out4.includes('truncated'), tok4);
  await pg.evaluate(() => document.getElementById('gentl').scrollIntoView({ block: 'center' }));
  await shot('04_truncated_tokens.png');

  await T('set'); await pg.selectOption('#prov', 'mock'); await T('gen');
  mode = 'good';
  await pg.selectOption('#profile', 'iec');
  await pg.click('#genbtn');
  await pg.waitForFunction("document.getElementById('genst').textContent.includes('完成(')", null, { timeout: 15000 });
  ok('E5UI-12 mock(離線示範)不經 API,不顯示 tokens', (await pg.locator('#tltok').count()) === 0 && (await pg.locator('#gentl li').count()) >= 1);

  // ---- 5. 深色主題、手機版 ----
  await setup();
  await pg.evaluate(() => setTheme('dark'));
  r = await generate('repair', 'rockwell');
  const col = await pg.evaluate(() => { const e = document.querySelector('#tltok b'); return e ? getComputedStyle(e).color : ''; });
  ok('E5UI-13 深色主題下時間軸顯示 tokens 與費用', (await tokText()).includes('估算 $0.0111') && col !== '', col);
  await pg.evaluate(() => document.getElementById('gentl').scrollIntoView({ block: 'center' }));
  await shot('05_timeline_cost_dark.png');
  await pg.evaluate(() => setTheme('auto'));

  const mctx = await b.newContext({ viewport: { width: 390, height: 844 }, deviceScaleFactor: 2, isMobile: true, hasTouch: true });
  const mp = await mctx.newPage(); mp.on('pageerror', e => errs.push(String(e)));
  await mp.goto(URL0); await ready(mp);
  await mp.fill('#req', '按下 start 馬達啟動並自保持,按下 stop 停止');
  await setup(mp);
  await T('set', mp); await mp.fill('#pricein', '2.5'); await mp.fill('#priceout', '10'); await T('gen', mp);
  await generate('repair', 'rockwell', mp);
  await mp.evaluate(() => document.getElementById('gentl').scrollIntoView({ block: 'start' }));
  const ov = await mp.evaluate(() => ({ sw: document.documentElement.scrollWidth, cw: document.documentElement.clientWidth, head: Math.round(document.querySelector('#gentl .tlhead').getBoundingClientRect().right) }));
  ok('E5UI-14 手機版(390 px)時間軸標頭(tokens、費用、平台規則徽章)換行顯示,不造成水平捲動', ov.sw <= ov.cw + 1 && ov.head <= ov.cw && (await tokText(mp)).includes('$0.0111'), JSON.stringify(ov));
  await shot('06_timeline_mobile.png', mp);
  await mctx.close();

  ok('E5UI-15 全程無 JS 例外;錯誤訊息與畫面不含 API 金鑰', errs.length === 0 && !(await pg.content()).includes('sk-test-not-real'), errs.join(' | ').slice(0, 200));
  await b.close(); stub.close();
  const fail = res.filter(x => !x.pass).length;
  console.log(`\n${res.length - fail}/${res.length} PASS`);
  fs.writeFileSync(S + 'results.json', JSON.stringify(res, null, 1));
  process.exit(fail ? 1 : 0);
})().catch(e => { console.error(e); process.exit(1); });

// D2b UI 測試(使用者實測 P0):
//  U1 LLM 回應達到 max_tokens 被截斷 → 產生頁顯示明確原因(stop_reason、上限)與「調高最大輸出 tokens」按鈕;
//     設定頁可調上限、會送到 API、會被記住(API Key 仍不記住)。
//  U2 點位表預覽有錯誤時按「產生 ST」→ 不呼叫 LLM、列出錯誤、選取錯誤行並捲到預覽錯誤列;修正後才產生。
// 以本機假 Claude 端點(127.0.0.1:8798)取代真實 API,結果固定、不需金鑰、不產生費用。
// 先啟動 `python -m plc_st serve --port 8765`,再執行:NODE_PATH=$(npm root -g) node tests/ui_d2b.js [截圖資料夾]
const { chromium } = require('playwright');
const fs = require('fs');
const http = require('http');
const path = require('path');
const S = path.resolve(process.argv[2] || 'docs/screenshots/d2b') + '/';
const URL0 = process.env.PLC_URL || 'http://127.0.0.1:8765/';
const STUB_PORT = +(process.env.STUB_PORT || 8798);
fs.mkdirSync(S, { recursive: true });

const GOOD = 'PROGRAM Main\nVAR_INPUT\n  start : BOOL;\n  stop : BOOL;\nEND_VAR\nVAR_OUTPUT\n  motor : BOOL;\nEND_VAR\nmotor := (start OR motor) AND NOT stop;\nEND_PROGRAM';
// 模擬使用者實測:長程式輸出到一半達到上限(212 行地熱電廠聯鎖的縮小版)
const CUT = '```st\nPROGRAM Main\nVAR_INPUT\n  start : BOOL;\n  stop : BOOL;\nEND_VAR\nVAR_OUTPUT\n  motor : BOOL;\nEND_VAR\n(* 24 點位聯鎖 … *)\nmotor := (start OR mo';
let mode = 'cut';
const seen = [];  // 每次呼叫收到的 max_tokens
const stub = http.createServer((req, res) => {
  let body = ''; req.on('data', c => body += c);
  req.on('end', () => {
    let p = {}; try { p = JSON.parse(body); } catch (e) {}
    seen.push(p.max_tokens);
    res.writeHead(200, { 'Content-Type': 'application/json' });
    if (mode === 'cut') res.end(JSON.stringify({ content: [{ type: 'text', text: CUT }], stop_reason: 'max_tokens', usage: { input_tokens: 900, output_tokens: p.max_tokens } }));
    else res.end(JSON.stringify({ content: [{ type: 'text', text: '```st\n' + GOOD + '\n```' }], stop_reason: 'end_turn', usage: { input_tokens: 900, output_tokens: 120 } }));
  });
});

const BAD_TAGS = 'name,type,direction,init,comment\nstart,BOOL,IN,,啟動按鈕\nstop,BOOL,IN,,停止按鈕(NC,紅色)\nmotor,BOOL,OUT,,馬達接觸器';
const FIXED_TAGS = BAD_TAGS.replace('停止按鈕(NC,紅色)', '"停止按鈕(NC,紅色)"');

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

  const setup = async () => {
    await T('set');
    await pg.selectOption('#prov', 'claude'); await pg.fill('#model', 'claude-test');
    await pg.fill('#key', 'sk-ant-test-not-real'); await pg.fill('#base', `http://127.0.0.1:${STUB_PORT}`); await pg.fill('#rounds', '1');
    await T('gen');
    await pg.evaluate(() => { document.getElementById('usescn').checked = false; });
  };
  await pg.fill('#req', '按下 start 馬達啟動並自保持,按下 stop 停止');
  await setup();
  ok('D2BUI-00 設定頁有「最大輸出 tokens」欄位,預設空白(= Claude 32000)', await pg.locator('#maxtok').count() === 1 && (await pg.inputValue('#maxtok')) === '');

  // ---- 1. U1 回應被截斷:明確原因 + 調整入口 ----
  mode = 'cut';
  await pg.click('#genbtn');
  await pg.waitForFunction("!document.getElementById('genout').hidden && document.getElementById('genout').textContent.includes('max_tokens')", null, { timeout: 15000 });
  const e1 = await pg.innerText('#genout');
  ok('D2BUI-01 截斷時顯示「被截斷」與原因 stop_reason=max_tokens,不是 no ST code found', e1.includes('被截斷') && e1.includes('stop_reason=max_tokens') && !e1.includes('no ST code found'), e1.replace(/\n/g, ' ').slice(0, 200));
  ok('D2BUI-02 訊息顯示目前上限 32000,且送到 API 的 max_tokens 是 32000(原本寫死 4096,ISS-20261218-03 起 16384,U8 起 32000)', e1.includes('max_tokens=32000') && seen[seen.length - 1] === 32000, `seen=${seen}`);
  ok('D2BUI-03 截斷時不進入修正輪(只呼叫 1 次)、時間軸標示產生失敗', seen.length === 1 && (await pg.innerText('#gentl')).includes('產生失敗'));
  ok('D2BUI-04 顯示「調高最大輸出 tokens」按鈕;錯誤訊息不含 API 金鑰', await pg.isVisible('#gotomaxtok') && !e1.includes('sk-ant-test'));
  await shot('01_truncated_error.png', true);

  await pg.click('#gotomaxtok');
  ok('D2BUI-05 按鈕切到設定頁並把游標放在「最大輸出 tokens」', await pg.isVisible('#maxtok') && await pg.evaluate(() => document.activeElement && document.activeElement.id === 'maxtok'));
  await pg.fill('#maxtok', '16000');
  await pg.evaluate(() => document.getElementById('maxtok').closest('.card').scrollIntoView({ block: 'center' }));
  await shot('02_settings_max_tokens.png');

  // ---- 2. 調高後成功,上限確實送出 ----
  mode = 'ok';
  await T('gen');
  await pg.click('#genbtn');
  await pg.waitForFunction("document.getElementById('genst').textContent.includes('完成(')", null, { timeout: 15000 });
  ok('D2BUI-06 調高為 16000 後產生成功,API 收到 max_tokens=16000', seen[seen.length - 1] === 16000 && (await pg.inputValue('#code')).includes('END_PROGRAM'), `seen=${seen}`);

  await pg.reload(); await ready(); await T('set');
  ok('D2BUI-07 重新整理後記住「最大輸出 tokens」=16000,API Key 不記住', (await pg.inputValue('#maxtok')) === '16000' && (await pg.inputValue('#key')) === '');

  // ---- 3. U2 點位表有錯誤:不送 LLM ----
  await setup();
  await pg.fill('#tags', BAD_TAGS);
  await pg.waitForFunction("document.getElementById('tagpv').textContent.includes('處錯誤')", null, { timeout: 5000 });
  const n0 = seen.length;
  await pg.click('#genbtn');
  await pg.waitForFunction("!document.getElementById('genout').hidden && document.getElementById('genout').textContent.includes('點位表有')", null, { timeout: 10000 });
  await pg.waitForTimeout(300);
  const e3 = await pg.innerText('#genout');
  ok('D2BUI-08 點位表有錯誤時按「產生 ST」不呼叫 LLM', seen.length === n0, `calls ${n0} -> ${seen.length}`);
  ok('D2BUI-09 列出錯誤行與原因:第 3 行「comment」欄含逗號,示範用雙引號包住', e3.includes('已停止產生(未呼叫 LLM)') && e3.includes('第 3 行') && e3.includes('「comment」欄') && e3.includes('"停止按鈕(NC,紅色)"'), e3.replace(/\n/g, ' ').slice(0, 220));
  const sel = await pg.evaluate(() => { const t = document.getElementById('tags'); return t.value.slice(t.selectionStart, t.selectionEnd); });
  ok('D2BUI-10 點位表輸入框選取錯誤的那一行', sel === 'stop,BOOL,IN,,停止按鈕(NC,紅色)', sel);
  ok('D2BUI-11 預覽表錯誤列在畫面內、產生鈕恢復可按', await pg.locator('#tagpv tr.bad').isVisible() && !(await pg.isDisabled('#genbtn')) && await pg.isHidden('#genstop'));
  await shot('03_tag_errors_block_generate.png', true);

  // ---- 4. 修正(加雙引號)後正常產生 ----
  await pg.fill('#tags', FIXED_TAGS);
  await pg.waitForFunction("document.getElementById('tagpv').textContent.includes('可轉成 VAR 宣告')", null, { timeout: 5000 });
  await pg.click('#genbtn');
  await pg.waitForFunction("document.getElementById('genst').textContent.includes('完成(')", null, { timeout: 15000 });
  ok('D2BUI-12 依提示加上雙引號後,點位表通過並正常產生', seen.length === n0 + 1 && (await pg.isHidden('#genout') || !(await pg.innerText('#genout')).includes('點位表有')));
  await pg.evaluate(() => document.getElementById('tagpv').scrollIntoView({ block: 'center' }));
  await shot('04_tags_fixed_generated.png');

  // ---- 5. 手機寬度:錯誤清單仍可讀 ----
  const m = await b.newContext({ viewport: { width: 390, height: 844 }, deviceScaleFactor: 2, isMobile: true, hasTouch: true });
  const mp = await m.newPage(); mp.on('pageerror', e => errs.push(String(e)));
  await mp.goto(URL0); await mp.waitForFunction("document.querySelectorAll('#profile option').length>3");
  await mp.fill('#tags', BAD_TAGS);
  await mp.waitForFunction("document.getElementById('tagpv').textContent.includes('處錯誤')", null, { timeout: 5000 });
  await mp.click('#genbtn');
  await mp.waitForFunction("!document.getElementById('genout').hidden && document.getElementById('genout').textContent.includes('點位表有')", null, { timeout: 10000 });
  const ow = await mp.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth + 1);
  ok('D2BUI-13 手機寬度(390px)錯誤清單顯示且無水平捲動', ow && await mp.isVisible('#genout'));
  await mp.evaluate(() => { document.getElementById('toasts').innerHTML = ''; document.getElementById('genout').scrollIntoView({ block: 'center' }); });
  await mp.waitForTimeout(150); await mp.screenshot({ path: S + '05_mobile_tag_errors.png' });
  await m.close();

  ok('D2BUI-14 無 JS 例外', errs.length === 0, errs.join(' | ').slice(0, 200));
  await b.close(); stub.close();
  const fail = res.filter(r => !r.pass).length;
  console.log(`\n${res.length - fail}/${res.length} PASS`);
  fs.writeFileSync(S + 'results.json', JSON.stringify(res, null, 1));
  process.exit(fail ? 1 : 0);
})().catch(e => { console.error(e); stub.close(); process.exit(1); });

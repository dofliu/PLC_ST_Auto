// E10 UI 測試:U7 現場電氣 / 接線假設檢核卡。
// mock 產生(檔頭 (* ASSUMPTIONS: … *))→「產生」頁檢核卡逐項勾選 → 「匯出」頁同步、匯出卡片提示、下載提醒(不阻擋)→
// 依程式記住(重新整理保留、只改註解保留、改假設文字只清該項、改程式邏輯全部重新確認、改回原程式勾選回來)→
// 跳行、清除勾選、範例 sop_conveyor.st(中文檔頭小節 6 項)、匯出預覽帶入假設、沒有假設時的提示、清除記憶、深色主題、手機版。
// 先啟動 `python -m plc_st serve --port 8765`,再執行:NODE_PATH=$(npm root -g) node tests/ui_e10.js [截圖資料夾]
const { chromium } = require('playwright');
const fs = require('fs');
const path = require('path');
const S = path.resolve(process.argv[2] || 'docs/screenshots/e10') + '/';
const URL0 = process.env.PLC_URL || 'http://127.0.0.1:8765/';
const ROOT = path.resolve(__dirname, '..');
fs.mkdirSync(S, { recursive: true });

const CONV = fs.readFileSync(path.join(ROOT, 'examples/sop_conveyor.st'), 'utf8');
const MOTOR = fs.readFileSync(path.join(ROOT, 'examples/motor.st'), 'utf8');

(async () => {
  const b = await chromium.launch();
  const ctx = await b.newContext({ viewport: { width: 1440, height: 900 }, deviceScaleFactor: 2, acceptDownloads: true });
  const pg = await ctx.newPage();
  const errs = []; pg.on('pageerror', e => errs.push(String(e)));
  const res = []; const ok = (n, c, d = '') => { res.push({ name: n, pass: !!c, detail: d }); console.log((c ? 'PASS ' : 'FAIL ') + n + (d ? '  [' + d + ']' : '')); };
  const shot = async (f, p = pg) => { await p.evaluate(() => { document.getElementById('toasts').innerHTML = ''; }); await p.waitForTimeout(150); await p.screenshot({ path: S + f }); };
  const T = async (t, p = pg) => { await p.click(`#nav button[data-t=${t}]`); };
  const ready = (p = pg) => p.waitForFunction("document.querySelectorAll('#profile option').length>3");
  await pg.goto(URL0); await ready();
  await pg.evaluate(() => { try { localStorage.clear(); } catch (e) {} });
  await pg.reload(); await ready();
  // 等檢核卡反映目前編輯器內容(去抖動 600 ms + API)
  const settle = async (p = pg) => { await p.waitForTimeout(150); await p.evaluate(() => asmRefresh()); };
  const st = (sel, p = pg) => p.evaluate(s => {
    const box = document.querySelector(s);
    return { hidden: box.hidden, cls: box.className, n: box.querySelectorAll('.asmlist li').length, on: box.querySelectorAll('.asmlist li.on').length,
      badge: (box.querySelector('[data-asmn]') || {}).textContent || '', status: (box.querySelector('.asmst') || {}).textContent || '',
      text: [...box.querySelectorAll('.asmlist label span')].map(e => e.textContent), lines: [...box.querySelectorAll('.asmln')].map(e => +e.dataset.line) };
  }, sel);
  const setCode = async (src, p = pg) => { await p.evaluate(s => { document.getElementById('code').value = s; }, src); await settle(p); };
  const toastTexts = (p = pg) => p.evaluate(() => [...document.querySelectorAll('#toasts .toast')].map(t => t.className + ' ' + t.textContent));

  // ---- 1. 預設程式沒有假設:「產生」頁不顯示卡片、「匯出」頁顯示「未列出」提示 ----
  await settle();
  let g = await st('#genasm'), x = await st('#expasm');
  ok('E10UI-01 預設程式(沒有假設註解):「產生」頁不顯示檢核卡', g.hidden === true, JSON.stringify(g));
  ok('E10UI-02 「匯出」頁顯示「⚠️ 現場電氣 / 接線假設 · 未列出」與 (* ASSUMPTIONS: … *) 寫法提示', x.badge === '未列出' && x.cls.includes('none') &&
    (await pg.innerText('#expasm')).includes('(* ASSUMPTIONS: - … *)'), JSON.stringify(x));

  // ---- 2. mock 產生:檔頭列出假設 → 「產生」頁檢核卡 ----
  await T('set'); await pg.selectOption('#prov', 'mock'); await pg.fill('#key', ''); await T('gen');
  await pg.uncheck('#usescn');
  await pg.click('#genbtn');
  await pg.waitForFunction("document.getElementById('genst').textContent.includes('完成(') && !document.querySelector('#gentl li.pend')", null, { timeout: 15000 });
  await settle();
  g = await st('#genasm');
  const code0 = await pg.inputValue('#code');
  ok('E10UI-03 mock 產生的程式檔頭有 (* ASSUMPTIONS: … *) 區塊(system prompt 要求的固定格式)', /\(\* ASSUMPTIONS:\n\s+- start is a normally open/.test(code0), code0.split('\n').slice(0, 3).join(' | '));
  ok('E10UI-04 產生完成後「產生」頁顯示檢核卡:3 項、0 / 3 已確認、警告色', !g.hidden && g.n === 3 && g.badge === '0 / 3 已確認' && !g.cls.includes('done') && !g.cls.includes('none'), JSON.stringify(g));
  ok('E10UI-05 每項附行號(第 3、4、5 行),文字為假設內容(不含「- 」符號)', JSON.stringify(g.lines) === '[3,4,5]' && g.text[0].startsWith('start is a normally open (NO) push button'), JSON.stringify(g.lines));
  ok('E10UI-06 未全部確認的狀態:「⚠ 尚有 3 項未確認 — 建議全部確認後再匯出(不阻擋匯出)」', g.status.includes('尚有 3 項未確認') && g.status.includes('不阻擋'), g.status);
  ok('E10UI-07 檢核卡在「LLM 產生」卡片之後、「產生流程」之前', await pg.evaluate(() => {
    const c = document.getElementById('genasm'); return c.previousElementSibling.querySelector('#genbtn') !== null && c.nextElementSibling.textContent.includes('產生流程');
  }));
  await pg.click('#genasm [data-asmk] >> nth=0');
  g = await st('#genasm'); x = await st('#expasm');
  ok('E10UI-08 勾選第 1 項:1 / 3 已確認、該列標示已確認', g.badge === '1 / 3 已確認' && g.on === 1, JSON.stringify(g));
  ok('E10UI-09 「匯出」頁的檢核卡同步(同一份勾選)', x.badge === '1 / 3 已確認' && x.on === 1, JSON.stringify(x));
  await pg.evaluate(() => document.getElementById('genasm').scrollIntoView({ block: 'center' }));
  await shot('01_gen_assumptions_card.png');

  // ---- 3. 跳行 ----
  await pg.click('#genasm .asmln >> nth=2');
  ok('E10UI-10 點「第 5 行」→ 編輯器游標跳到第 5 行', await pg.evaluate(() => edLine()) === 5, String(await pg.evaluate(() => edLine())));

  // ---- 4. 匯出頁:匯出卡片提示、下載提醒(不阻擋) ----
  await T('exp');
  await pg.waitForFunction("document.querySelectorAll('#expcards .xcard').length>=6");
  await settle();
  const xh = await pg.evaluate(() => [...document.querySelectorAll('#expcards .xcard')].map(c => [c.dataset.fmt, c.classList.contains('ok'), (c.querySelector('.asmx') || {}).textContent || '']));
  ok('E10UI-11 可匯出的格式卡片都顯示「⚠ 尚有 2 項現場假設未確認 · 建議確認後再匯出」', xh.filter(r => r[1]).length >= 5 && xh.every(r => r[1] ? r[2].includes('尚有 2 項現場假設未確認') : r[2] === ''), JSON.stringify(xh.map(r => r[0] + ':' + (r[2] ? 'hint' : '-'))));
  ok('E10UI-12 檢核卡在匯出卡片上方', await pg.evaluate(() => document.getElementById('expasm').nextElementSibling.id === 'expcards'));
  await pg.evaluate(() => document.getElementById('toasts').innerHTML = '');
  let [dl] = await Promise.all([pg.waitForEvent('download'), pg.click('#expcards .xcard[data-fmt=scl] .xdl')]);
  await pg.waitForFunction("[...document.querySelectorAll('#toasts .toast')].some(t=>t.textContent.includes('現場電氣'))", null, { timeout: 5000 }).catch(() => {});
  let tt = await toastTexts();
  ok('E10UI-13 未全部確認時仍可下載(不阻擋),並以警告 toast 提醒尚有 2 項未確認', dl.suggestedFilename() === 'program.scl' && tt.some(t => t.includes('wn') && t.includes('尚有 2 項現場電氣 / 接線假設未確認')), tt.join(' / ').slice(0, 160));
  await pg.evaluate(() => document.getElementById('expasm').scrollIntoView({ block: 'start' }));
  await shot('02_export_unconfirmed.png');
  // 全部勾選
  for (const k of [1, 2]) await pg.click(`#expasm [data-asmk] >> nth=${k}`);
  x = await st('#expasm'); g = await st('#genasm');
  ok('E10UI-14 全部勾選:3 / 3 已確認、「✔ 現場假設已全部確認」、卡片改為綠色', x.badge === '3 / 3 已確認' && x.status.includes('已全部確認') && x.cls.includes('done') && g.cls.includes('done'), JSON.stringify(x));
  ok('E10UI-15 全部確認後匯出卡片的提示消失', await pg.evaluate(() => document.querySelectorAll('#expcards .asmx').length) === 0);
  await pg.evaluate(() => document.getElementById('toasts').innerHTML = '');
  [dl] = await Promise.all([pg.waitForEvent('download'), pg.click('#expcards .xcard[data-fmt=plcopen] .xdl')]);
  await pg.waitForTimeout(400);
  tt = await toastTexts();
  ok('E10UI-16 全部確認後下載不再出現提醒', dl.suggestedFilename() === 'program.xml' && !tt.some(t => t.includes('現場電氣')), tt.join(' / ').slice(0, 160));
  await shot('03_export_all_confirmed.png');

  // ---- 5. 依程式記住勾選 ----
  await pg.reload(); await ready(); await settle();
  x = await st('#expasm');
  ok('E10UI-17 重新整理後(程式碼草稿還原)勾選仍保留 3 / 3', x.badge === '3 / 3 已確認', JSON.stringify(x));
  const withComment = code0.replace('END_PROGRAM', '(* 只加一行註解:邏輯不變 *)\nEND_PROGRAM').replace('PROGRAM Main', 'PROGRAM   Main');
  await setCode(withComment);
  x = await st('#expasm');
  ok('E10UI-18 只改註解與排版(邏輯不變)→ 勾選保留 3 / 3', x.badge === '3 / 3 已確認', JSON.stringify(x));
  const textChanged = code0.replace('no feedback contact is wired.', 'a feedback contact is wired to I_Fb.');
  await setCode(textChanged);
  x = await st('#expasm');
  ok('E10UI-19 改了某一項假設文字 → 只有那一項要重新確認(2 / 3)', x.badge === '2 / 3 已確認' && x.on === 2 && x.text[2].includes('feedback contact is wired to I_Fb'), JSON.stringify(x));
  const logicChanged = code0.replace('AND NOT stop;', 'AND stop;');
  await setCode(logicChanged);
  await pg.evaluate(() => expRefresh());
  x = await st('#expasm');
  ok('E10UI-20 程式邏輯改變(停止條件反相)→ 全部要重新確認(0 / 3)', x.badge === '0 / 3 已確認' && x.on === 0, JSON.stringify(x));
  await pg.evaluate(() => document.getElementById('expasm').scrollIntoView({ block: 'start' }));
  await shot('04_logic_changed_reconfirm.png');
  await setCode(code0);
  x = await st('#expasm');
  ok('E10UI-21 改回原程式 → 勾選回來(依程式記住)3 / 3', x.badge === '3 / 3 已確認', JSON.stringify(x));
  await pg.click('#expasm [data-asmclr]');
  x = await st('#expasm');
  ok('E10UI-22 「清除勾選」→ 這支程式 0 / 3', x.badge === '0 / 3 已確認' && x.on === 0, JSON.stringify(x));

  // ---- 6. 範例 sop_conveyor.st:中文檔頭「現場假設」小節 ----
  await setCode(CONV);
  x = await st('#expasm');
  ok('E10UI-23 範例 sop_conveyor.st:檔頭「現場假設(…):」小節抽出 6 項(第 10–15 行),版本 / 注意等其他欄位不列入',
    x.n === 6 && JSON.stringify(x.lines) === '[10,11,12,13,14,15]' && x.text[1].startsWith('停止按鈕為常閉(NC)接線') && !x.text.some(t => t.includes('版本')), JSON.stringify(x.lines));
  await pg.click('#expcards .xcard[data-fmt=scl] button.s');
  await pg.waitForFunction("!document.getElementById('exppvbox').hidden && document.getElementById('exppv').textContent.includes('FUNCTION_BLOCK')");
  const pv = await pg.textContent('#exppv');
  ok('E10UI-24 SCL 匯出預覽:檔頭的假設帶進 PROGRAM 本體開頭(ASSUMPTIONS … confirm on site),6 項各出現一次',
    pv.includes('ASSUMPTIONS (field wiring / electrical; confirm on site before commissioning):') && (pv.match(/停止按鈕為常閉\(NC\)接線/g) || []).length === 1, pv.split('\n').find(l => l.includes('ASSUMPTIONS')) || '');
  await pg.click('#expasm [data-asmk] >> nth=0'); await pg.click('#expasm [data-asmk] >> nth=1');
  await pg.evaluate(async () => { await expRefresh(); await chk(true); });  // 匯出卡片 / 檢查的 700 ms 去抖動不等,直接更新後再截圖
  const sz = await pg.evaluate(() => +document.querySelector('#expcards .xcard[data-fmt=scl] .v').textContent.match(/([\d,]+) 字元/)[1].replace(/,/g, ''));
  ok('E10UI-24b 匯出卡片已更新為 sop_conveyor.st(SCL 輸出 > 3,000 字元;mock 程式只有約 1,000),可匯出的卡片顯示「尚有 4 項」提示',
    sz > 3000 && (await pg.evaluate(() => [...document.querySelectorAll('#expcards .asmx')].every(e => e.textContent.includes('尚有 4 項')))), String(sz));
  await pg.evaluate(() => document.getElementById('expasm').scrollIntoView({ block: 'start' }));
  await shot('05_sop_conveyor_export.png');

  // ---- 7. 沒有假設的程式 ----
  await setCode(MOTOR);
  g = await st('#genasm'); x = await st('#expasm');
  ok('E10UI-25 沒有假設的程式(重新整理後尚未產生):「產生」頁不顯示檢核卡、匯出頁「未列出」、匯出卡片沒有提示',
    g.hidden && x.badge === '未列出' && (await pg.evaluate(() => document.querySelectorAll('#expcards .asmx').length)) === 0, JSON.stringify([g.hidden, x.badge]));
  await T('gen');
  await pg.click('#genbtn');
  await pg.waitForFunction("document.getElementById('genst').textContent.includes('完成(') && !document.querySelector('#gentl li.pend')", null, { timeout: 15000 });
  await setCode(MOTOR);
  g = await st('#genasm');
  ok('E10UI-26 產生過後換成沒有假設的程式:「產生」頁檢核卡改為「未列出」與 (* ASSUMPTIONS: … *) 寫法提示',
    !g.hidden && g.badge === '未列出' && g.cls.includes('none') && (await pg.innerText('#genasm')).includes('(* ASSUMPTIONS: - … *)'), JSON.stringify(g));
  await T('exp');

  // ---- 8. 清除記憶 ----
  await setCode(CONV);
  ok('E10UI-27 前一步在 sop_conveyor.st 勾選的 2 項仍記得(2 / 6)', (await st('#expasm')).badge === '2 / 6 已確認');
  await pg.evaluate(() => clearMem());
  x = await st('#expasm');
  ok('E10UI-28 設定頁「清除介面記憶」也清除假設勾選(0 / 6、localStorage 無 plcst.asm)', x.badge === '0 / 6 已確認' && await pg.evaluate(() => localStorage.getItem('plcst.asm') === null), JSON.stringify(x));

  // ---- 9. 深色主題、雙頁籤 ----
  await pg.click('#expasm [data-asmk] >> nth=0'); await pg.click('#expasm [data-asmk] >> nth=2');
  await pg.evaluate(() => setTheme('dark'));
  await pg.evaluate(() => document.getElementById('expasm').scrollIntoView({ block: 'start' }));
  const dark = await pg.evaluate(() => { const li = document.querySelector('#expasm .asmlist li.on span'), bx = document.getElementById('expasm');
    return { fg: getComputedStyle(li).color, bg: getComputedStyle(bx).backgroundColor }; });
  ok('E10UI-29 深色主題:檢核卡使用深色底與淺色文字', /rgb\((2[0-9]|3[0-9]|[0-9]),/.test(dark.bg) && /rgb\((2[0-5][0-9]|1[5-9][0-9]),/.test(dark.fg), JSON.stringify(dark));
  await shot('06_export_dark.png');
  await pg.evaluate(() => setTheme('light'));

  // ---- 10. 手機版 ----
  const mctx = await b.newContext({ viewport: { width: 390, height: 844 }, deviceScaleFactor: 2, isMobile: true, hasTouch: true });
  const mp = await mctx.newPage(); mp.on('pageerror', e => errs.push('mobile: ' + String(e)));
  await mp.goto(URL0); await ready(mp);
  await mp.evaluate(s => { document.getElementById('code').value = s; }, CONV);
  await mp.evaluate(() => { if (typeof mview === 'function') mview('panel'); });
  await T('exp', mp); await settle(mp);
  await mp.evaluate(() => document.getElementById('expasm').scrollIntoView({ block: 'start' }));
  const mo = await mp.evaluate(() => ({ sw: document.documentElement.scrollWidth, cw: document.documentElement.clientWidth, n: document.querySelectorAll('#expasm .asmlist li').length,
    w: document.getElementById('expasm').getBoundingClientRect().width }));
  ok('E10UI-30 手機版(390 px):6 項檢核清單換行顯示、頁面不水平捲動', mo.n === 6 && mo.sw <= mo.cw + 1 && mo.w <= mo.cw, JSON.stringify(mo));
  await shot('07_export_mobile.png', mp);
  await mctx.close();

  ok('E10UI-31 全程無 JS 例外', errs.length === 0, errs.join(' | ').slice(0, 200));
  await b.close();
  const fail = res.filter(r => !r.pass).length;
  console.log(`\n${res.length - fail}/${res.length} PASS`);
  fs.writeFileSync(S + 'results.json', JSON.stringify(res, null, 1));
  process.exit(fail ? 1 : 0);
})().catch(e => { console.error(e); process.exit(1); });

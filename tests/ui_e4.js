// E4 UI 測試:CASE 狀態覆蓋率(U14)— 情境測試頁執行後顯示覆蓋率卡片(每個 CASE 的標籤 ✔ / ⚠)、
// 未覆蓋狀態提示、點標籤跳到該分支所在行、狀態列 pill 帶覆蓋率、100% 時轉為綠色、沒有 CASE 的程式、
// 沒有 ELSE 時未對應任何標籤的選擇子值、FUNCTION_BLOCK 實例陣列內的 CASE、執行期錯誤時隱藏、手機版與深色主題。
// 先啟動 `python -m plc_st serve --port 8765`,再執行:NODE_PATH=$(npm root -g) node tests/ui_e4.js [截圖資料夾]
const { chromium } = require('playwright');
const fs = require('fs');
const path = require('path');
const S = path.resolve(process.argv[2] || 'docs/screenshots/e4') + '/';
const URL0 = process.env.PLC_URL || 'http://127.0.0.1:8765/';
const ROOT = path.resolve(__dirname, '..');
fs.mkdirSync(S, { recursive: true });

const CLAMP = fs.readFileSync(path.join(ROOT, 'examples/clamp_resume.st'), 'utf8');
const FULL = JSON.parse(fs.readFileSync(path.join(ROOT, 'examples/clamp_resume.scenario.json'), 'utf8'));
// 只走正常流程(從 IDLE 出發):6/6 PASS,但走不到 RESUME(斷電再上電)與 ALARM
const HAPPY = JSON.parse(fs.readFileSync(path.join(ROOT, 'examples/clamp_resume.happy.json'), 'utf8'));
const MOTOR = fs.readFileSync(path.join(ROOT, 'examples/motor.st'), 'utf8');
const MOTOR_SC = fs.readFileSync(path.join(ROOT, 'examples/motor_scenario.json'), 'utf8');
// 實例陣列內的 CASE(沒有 ELSE),選擇子出現未定義的值 7
const FBSRC = `FUNCTION_BLOCK FB_Pump
VAR_INPUT cmd : INT; END_VAR
VAR_OUTPUT run : BOOL; END_VAR
CASE cmd OF
  0: run := FALSE;
  1: run := TRUE;
  2: run := NOT run;
END_CASE;
END_FUNCTION_BLOCK
PROGRAM Pumps
VAR_INPUT I_Cmd : INT; END_VAR
VAR p : ARRAY[1..3] OF FB_Pump; i : INT; END_VAR
FOR i := 1 TO 3 DO
  p[i](cmd := I_Cmd);
END_FOR;
END_PROGRAM`;
const FBSC = JSON.stringify({ scan_ms: 10, steps: [
  { name: '停', set: { I_Cmd: 0 }, cycles: 1, expect: { 'p[1].run': false } },
  { name: '運轉', set: { I_Cmd: 1 }, cycles: 1, expect: { 'p[3].run': true } },
  { name: '未定義命令', set: { I_Cmd: 7 }, cycles: 1, expect: { 'p[2].run': true } },
] }, null, 1);

(async () => {
  const b = await chromium.launch();
  const ctx = await b.newContext({ viewport: { width: 1440, height: 900 }, deviceScaleFactor: 2 });
  const pg = await ctx.newPage();
  const errs = []; pg.on('pageerror', e => errs.push(String(e)));
  const res = []; const ok = (n, c, d = '') => { res.push({ name: n, pass: !!c, detail: d }); console.log((c ? 'PASS ' : 'FAIL ') + n + (d ? '  [' + d + ']' : '')); };
  const shot = async (f, p = pg) => { await p.evaluate(() => { document.getElementById('toasts').innerHTML = ''; }); await p.waitForTimeout(150); await p.screenshot({ path: S + f }); };
  const T = async (t, p = pg) => { await p.click(`#nav button[data-t=${t}]`); };
  const ready = (p = pg) => p.waitForFunction("document.querySelectorAll('#profile option').length>3");
  await pg.goto(URL0); await ready();
  await pg.evaluate(() => { try { localStorage.clear(); } catch (e) {} });
  await pg.reload(); await ready();
  const run = async (code, scn, p = pg) => {
    await T('gen', p); await p.fill('#code', code);
    await T('test', p);
    await p.click('#scnmode_j'); await p.fill('#scn', typeof scn === 'string' ? scn : JSON.stringify(scn, null, 1));
    await p.click('#scnmode_t'); await p.waitForTimeout(150);
    await p.evaluate(() => { document.getElementById('tstout').textContent = ''; });
    await p.click('#tstbtn'); await p.waitForFunction("document.getElementById('tstout').textContent.length>0");
    await p.waitForTimeout(150);
    return p.evaluate(() => {
      const box = document.getElementById('tstcov');
      return { out: document.getElementById('tstout').innerText, hidden: box.hidden, text: box.innerText,
        badge: (document.getElementById('covbadge') || {}).className || '',
        chips: [...box.querySelectorAll('.cv')].map(c => (c.classList.contains('ok') ? 'ok:' : 'no:') + c.textContent.replace(/^[✔⚠]\s*/, '') + '@' + c.dataset.line),
        sites: [...box.querySelectorAll('.covsite')].map(c => c.textContent),
        pill: document.getElementById('st_tst').textContent, pillCls: document.getElementById('st_tst').className };
    });
  };

  // ---- 1. 只走正常流程:全部 PASS,但 RESUME / ALARM 未覆蓋 ----
  let r = await run(CLAMP, HAPPY);
  ok('E4UI-01 正常流程情境 6/6 PASS', r.out.trim().startsWith('PASS · 6/6 步驟'), r.out.slice(0, 80));
  ok('E4UI-02 覆蓋率卡片:5/7 個標籤 · 71.4%(黃色)', !r.hidden && /5\/7 個標籤 · 71\.4%/.test(r.text) && r.badge.includes('wn'), r.text.slice(0, 120));
  ok('E4UI-03 列出 CASE 位置 clamp_resume 第 46 行 CASE st', JSON.stringify(r.sites) === '["clamp_resume 第 46 行 CASE st"]', JSON.stringify(r.sites));
  ok('E4UI-04 標籤逐一標示:IDLE/CLAMP/LIFT/MOVE/RELEASE ✔、RESUME/ALARM ⚠(含行號)',
     JSON.stringify(r.chips) === JSON.stringify(['ok:E_Clamp#IDLE@47', 'ok:E_Clamp#CLAMP@51', 'ok:E_Clamp#LIFT@57', 'ok:E_Clamp#MOVE@63',
       'ok:E_Clamp#RELEASE@69', 'no:E_Clamp#RESUME@75', 'no:E_Clamp#ALARM@81']), JSON.stringify(r.chips));
  ok('E4UI-05 未覆蓋提示「⚠ 未覆蓋狀態:E_Clamp#RESUME, E_Clamp#ALARM」與補情境建議', /⚠ 未覆蓋狀態:E_Clamp#RESUME, E_Clamp#ALARM/.test(r.text) && /restart/.test(r.text), r.text.replace(/\n/g, ' | ').slice(0, 260));
  ok('E4UI-06 狀態列 pill:「✔ 情境 PASS 6/6 · CASE 71.4%」且為警告色', r.pill === '✔ 情境 PASS 6/6 · CASE 71.4%' && r.pillCls.includes('wn'), `${r.pill} (${r.pillCls})`);
  await pg.evaluate(() => document.getElementById('tstcov').scrollIntoView({ block: 'center' }));
  await shot('01_coverage_partial.png');

  // ---- 2. 點未覆蓋標籤 → 編輯器跳到該分支 ----
  await pg.click('#tstcov .cv.no >> nth=0');
  await pg.waitForTimeout(300);
  const sel = await pg.evaluate(() => { const ta = document.getElementById('code'); return { line: ta.value.slice(0, ta.selectionStart).split('\n').length, text: ta.value.slice(ta.selectionStart, ta.selectionEnd) }; });
  ok('E4UI-07 點「⚠ E_Clamp#RESUME」→ 編輯器選取第 75 行(RESUME 分支)', sel.line === 75 && sel.text.includes('E_Clamp#RESUME:'), JSON.stringify(sel));
  await shot('02_jump_to_uncovered.png');

  // ---- 3. 完整情境(含 warm restart 與逾時)→ 100% ----
  r = await run(CLAMP, FULL);
  ok('E4UI-08 完整情境(斷電再上電、逾時、急停)15/15 PASS', r.out.trim().startsWith('PASS · 15/15 步驟'), r.out.slice(0, 80));
  ok('E4UI-09 覆蓋率 7/7 = 100%(綠色)、沒有未覆蓋提示', /✔ 7\/7 個標籤 · 100%/.test(r.text) && r.badge.includes('ok') && !/未覆蓋狀態/.test(r.text) && r.chips.every(c => c.startsWith('ok:')), r.text.slice(0, 120));
  ok('E4UI-10 pill:「✔ 情境 PASS 15/15 · CASE 100%」綠色', r.pill === '✔ 情境 PASS 15/15 · CASE 100%' && r.pillCls.includes('ok'), `${r.pill} (${r.pillCls})`);
  const tip = await pg.getAttribute('#tstcov .cv >> nth=5', 'title');
  ok('E4UI-11 標籤提示顯示走過的掃描次數(RESUME)', /走過 \d+ 次/.test(tip || ''), tip);
  await pg.evaluate(() => document.getElementById('tstcov').scrollIntoView({ block: 'center' }));
  await shot('03_coverage_full.png');

  // ---- 4. 沒有 CASE 的程式 ----
  r = await run(MOTOR, MOTOR_SC);
  ok('E4UI-12 沒有 CASE 的程式:顯示「程式沒有 CASE 敘述」、pill 不帶覆蓋率', !r.hidden && /程式沒有 CASE 敘述/.test(r.text) && /^✔ 情境 PASS \d+\/\d+$/.test(r.pill), `${r.text} | ${r.pill}`);

  // ---- 5. FB 實例陣列內的 CASE、沒有 ELSE 的未定義值 ----
  r = await run(FBSRC, FBSC);
  ok('E4UI-13 FUNCTION_BLOCK 內的 CASE 以 FB 名稱列出(3 個實例合併):FB_Pump 第 4 行,標籤 2 未覆蓋',
     JSON.stringify(r.sites) === '["FB_Pump 第 4 行 CASE cmd"]' && /2\/3 個標籤/.test(r.text) && r.chips.includes('no:2@7'), `${JSON.stringify(r.sites)} ${JSON.stringify(r.chips)}`);
  ok('E4UI-14 沒有 ELSE:選擇子出現未定義值 7 → 提示「沒有對應標籤的值(無 ELSE…):7」', /沒有對應標籤的值\(無 ELSE,不執行任何分支\):7/.test(r.text), r.text.replace(/\n/g, ' | ').slice(0, 300));
  await pg.evaluate(() => document.getElementById('tstcov').scrollIntoView({ block: 'center' }));
  await shot('04_fb_array_unmatched.png');

  // ---- 6. 執行期錯誤時隱藏覆蓋率 ----
  await pg.click('#scnmode_j'); await pg.fill('#scn', JSON.stringify({ steps: [{ set: { nope: 1 } }] }));
  await pg.evaluate(() => { document.getElementById('tstout').textContent = ''; });
  await pg.click('#tstbtn'); await pg.waitForFunction("document.getElementById('tstout').textContent.length>0");
  const hid = await pg.evaluate(() => document.getElementById('tstcov').hidden);
  ok('E4UI-15 情境執行期錯誤 → 覆蓋率卡片隱藏(不顯示舊結果)', hid, String(hid));

  // ---- 7. 深色主題 ----
  await pg.evaluate(() => setTheme('dark'));
  r = await run(CLAMP, HAPPY);
  await pg.evaluate(() => document.getElementById('tstcov').scrollIntoView({ block: 'center' }));
  const contrast = await pg.evaluate(() => { const c = document.querySelector('#tstcov .cv.no'); const s = getComputedStyle(c); return s.color + ' on ' + s.backgroundColor; });
  ok('E4UI-16 深色主題下顯示覆蓋率卡片', /5\/7 個標籤/.test(r.text), contrast);
  await shot('05_coverage_dark.png');
  await pg.evaluate(() => setTheme('auto'));

  // ---- 8. 手機版 ----
  const mctx = await b.newContext({ viewport: { width: 390, height: 844 }, deviceScaleFactor: 2, isMobile: true, hasTouch: true });
  const mp = await mctx.newPage(); mp.on('pageerror', e => errs.push(String(e)));
  await mp.goto(URL0); await ready(mp);
  await mp.evaluate(src => { document.getElementById('code').value = src; document.getElementById('code').dispatchEvent(new Event('input')); }, CLAMP);
  await mp.evaluate(() => { if (typeof mview === 'function') mview('panel'); });
  await T('test', mp);
  await mp.click('#scnmode_j'); await mp.fill('#scn', JSON.stringify(HAPPY));
  await mp.click('#tstbtn'); await mp.waitForFunction("!document.getElementById('tstcov').hidden");
  await mp.evaluate(() => document.getElementById('tstcov').scrollIntoView({ block: 'center' }));
  const ov = await mp.evaluate(() => ({ sw: document.documentElement.scrollWidth, cw: document.documentElement.clientWidth, box: Math.round(document.getElementById('tstcov').getBoundingClientRect().right) }));
  ok('E4UI-17 手機版(390 px)覆蓋率卡片不造成水平捲動', ov.sw <= ov.cw + 1 && ov.box <= ov.cw, JSON.stringify(ov));
  await shot('06_coverage_mobile.png', mp);
  await mctx.close();

  ok('E4UI-18 全程無 JS 例外', errs.length === 0, errs.join(' | ').slice(0, 200));
  await b.close();
  const fail = res.filter(r => !r.pass).length;
  console.log(`\n${res.length - fail}/${res.length} PASS`);
  fs.writeFileSync(S + 'results.json', JSON.stringify(res, null, 1));
  process.exit(fail ? 1 : 0);
})().catch(e => { console.error(e); process.exit(1); });

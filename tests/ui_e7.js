// E7 UI 測試:設備回授模型(U19)— 「測試」頁的設備回授規則表(由情境 JSON 載入、編輯同步回 JSON、新增 / 刪除、延遲格式檢查)、
// 執行情境後顯示每條規則的觸發次數與「🔌 設備回授」摘要、步驟停用規則的 🔌 標記;「模擬」頁「套用設備回授規則」:
// 互動模擬 I/O 面板把被驅動的輸入標成「回授」且不可切換、回授依延遲自動跟隨、取消勾選後恢復可強制;
// 批次執行(一般 / 長時程)套用規則;深色主題與手機版。
// 先啟動 `python -m plc_st serve --port 8765`,再執行:NODE_PATH=$(npm root -g) node tests/ui_e7.js [截圖資料夾]
const { chromium } = require('playwright');
const fs = require('fs');
const path = require('path');
const S = path.resolve(process.argv[2] || 'docs/screenshots/e7') + '/';
const URL0 = process.env.PLC_URL || 'http://127.0.0.1:8765/';
const ROOT = path.resolve(__dirname, '..');
fs.mkdirSync(S, { recursive: true });

const LIFT = fs.readFileSync(path.join(ROOT, 'examples/brake_lift.st'), 'utf8');
const LIFT_SC = fs.readFileSync(path.join(ROOT, 'examples/brake_lift.scenario.json'), 'utf8');
const NSTEP = JSON.parse(LIFT_SC).steps.length;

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
  const setCode = async (src, p = pg) => { await T('gen', p); await p.fill('#code', src); };
  const loadScn = async (txt, p = pg) => { await T('test', p); await p.click('#scnmode_j'); await p.fill('#scn', txt); await p.click('#scnmode_t'); await p.waitForTimeout(150); };
  const scnJson = (p = pg) => p.evaluate(() => JSON.parse(document.getElementById('scn').value));

  // ---- 1. 規則表:由情境 JSON 載入 ----
  await setCode(LIFT);
  await loadScn(LIFT_SC);
  let t = await pg.evaluate(() => ({ open: document.getElementById('fbbox').open, n: document.getElementById('fbn').textContent,
    rows: [...document.querySelectorAll('#fbbody tr')].map(r => [...r.querySelectorAll('input')].map(i => i.value)),
    marks: [...document.querySelectorAll('#scnbody .pwr')].map(e => e.textContent) }));
  ok('E7UI-01 情境 JSON 的 4 條回授規則載入規則表(有規則時自動展開)', t.open && t.n === '4 條' && t.rows.length === 4, t.n);
  ok('E7UI-02 欄位:名稱 / 條件 / 目標 / ON 延遲 / OFF 延遲', JSON.stringify(t.rows[0]) === JSON.stringify(['煞車放開', 'Q_BrakeRelease', 'I_BrakeReleased', '500ms', '200ms']), JSON.stringify(t.rows[0]));
  ok('E7UI-03 停用 / 啟用規則的步驟有 🔌 標記', t.marks.filter(x => x.startsWith('🔌停')).length === 3 && t.marks.filter(x => x.startsWith('🔌啟')).length === 3, t.marks.join(' '));

  // ---- 2. 執行情境:觸發次數與摘要 ----
  await pg.evaluate(() => { document.getElementById('tstout').textContent = ''; });
  await pg.click('#tstbtn'); await pg.waitForFunction("document.getElementById('tstout').textContent.length>0", null, { timeout: 20000 });
  const out = await pg.textContent('#tstout');
  ok(`E7UI-04 brake_lift 情境 ${NSTEP}/${NSTEP} PASS(約 2 h,含 3 種故障注入)`, out.startsWith(`PASS · ${NSTEP}/${NSTEP} 步驟`), out.split('\n')[0]);
  ok('E7UI-05 結果顯示「🔌 設備回授 4 條規則 · 觸發 31 次(…)」', out.includes('🔌 設備回授 4 條規則 · 觸發 31 次(煞車放開 13、下降到底 6、上升到頂 8、夾爪夾緊 4)'), out.replace(/\n/g, ' | '));
  const fires = await pg.$$eval('#fbbody td.c-f', es => es.map(e => e.textContent));
  ok('E7UI-06 規則表「觸發」欄顯示每條規則的次數', JSON.stringify(fires) === JSON.stringify(['13 次', '6 次', '8 次', '4 次']), fires.join(','));
  const pill = await pg.textContent('#st_tst');
  ok('E7UI-07 狀態列 PASS 且 CASE 100%', pill === `✔ 情境 PASS ${NSTEP}/${NSTEP} · CASE 100%`, pill);
  await pg.evaluate(() => document.getElementById('fbbox').scrollIntoView({ block: 'center' }));
  await shot('01_rules_and_result.png');

  // ---- 3. 編輯規則同步回 JSON、延遲格式檢查、新增 / 刪除 ----
  const d = '#fbbody input[data-fi="0"][data-fk="delay"]';
  await pg.fill(d, '2s'); await pg.dispatchEvent(d, 'input');
  let j = await scnJson();
  ok('E7UI-08 修改 ON 延遲 → 情境 JSON 同步("delay": "2s"),其他欄位與步驟保留', j.feedback[0].delay === '2s' && j.feedback[0].off_delay === '200ms' && j.steps.length === NSTEP && j.invariants.length === 3, JSON.stringify(j.feedback[0]));
  await pg.fill(d, 'soon'); await pg.dispatchEvent(d, 'input');
  const bad = await pg.$eval(d, e => ({ bad: e.classList.contains('bad'), title: e.title }));
  ok('E7UI-09 延遲格式錯誤以紅框提示', bad.bad && bad.title.includes('500ms'), bad.title);
  await pg.fill(d, '500'); await pg.dispatchEvent(d, 'input');
  j = await scnJson();
  ok('E7UI-10 純數字延遲存成毫秒數字', j.feedback[0].delay === 500, String(j.feedback[0].delay));
  await pg.click('#fbbox .scnfoot button');
  await pg.fill('#fbbody input[data-fi="4"][data-fk="when"]', 'Q_Alarm'); await pg.dispatchEvent('#fbbody input[data-fi="4"][data-fk="when"]', 'input');
  await pg.fill('#fbbody input[data-fi="4"][data-fk="target"]', 'I_Reset'); await pg.dispatchEvent('#fbbody input[data-fi="4"][data-fk="target"]', 'input');
  j = await scnJson();
  ok('E7UI-11 「新增回授規則」新增第 5 條並寫入 JSON', j.feedback.length === 5 && j.feedback[4].when === 'Q_Alarm' && j.feedback[4].target === 'I_Reset' && j.feedback[4].delay === '500ms', JSON.stringify(j.feedback[4]));
  await pg.click('#fbbody button[data-fdel="4"]');
  j = await scnJson();
  ok('E7UI-12 刪除規則', j.feedback.length === 4 && (await pg.textContent('#fbn')) === '4 條', String(j.feedback.length));
  await loadScn(LIFT_SC);

  // ---- 4. 模擬頁:互動模擬套用回授規則 ----
  await T('sim');
  await pg.fill('#scan', '100');
  const info = await pg.evaluate(() => ({ chk: document.getElementById('usefb').checked, dis: document.getElementById('usefb').disabled, txt: document.getElementById('fbsim').textContent }));
  ok('E7UI-13 模擬頁顯示「套用設備回授規則」與測試頁的 4 條規則', info.chk && !info.dis && info.txt.startsWith('「測試」頁情境 4 條:I_BrakeReleased ← Q_BrakeRelease'), info.txt);
  await pg.click('#sim_reset'); await pg.waitForSelector('#io .ior');
  const io = await pg.evaluate(() => [...document.querySelectorAll('#io .iog[data-g=input] .ior')].map(r => ({ n: r.querySelector('.nm').textContent,
    fb: !!r.querySelector('.ad.fbd'), dis: r.querySelector('.sw') ? r.querySelector('.sw').disabled : null, on: r.querySelector('.sw') ? r.querySelector('.sw').getAttribute('aria-checked') : null })));
  const drv = io.filter(x => x.fb).map(x => x.n).sort();
  ok('E7UI-14 I/O 面板:4 個被驅動的輸入標「回授」且開關停用,其餘輸入可切換',
     JSON.stringify(drv) === JSON.stringify(['I_AtBottom', 'I_AtTop', 'I_BrakeReleased', 'I_Gripped']) && io.filter(x => x.fb).every(x => x.dis) && io.filter(x => !x.fb).every(x => !x.dis), JSON.stringify(io));
  ok('E7UI-15 初始穩態:上極限 I_AtTop 一開始為 ON(initial: true)', io.find(x => x.n === 'I_AtTop').on === 'true', JSON.stringify(io.find(x => x.n === 'I_AtTop')));
  const sw = n => `#io .sw[aria-label="${n}"]`;
  await pg.click(sw('I_EStopOk'));
  await pg.waitForFunction(s => document.querySelector(s).getAttribute('aria-checked') == 'true', sw('I_EStopOk'));
  const stepN = async (n) => { for (let i = 0; i < n; i++) { const c = await pg.innerText('#simclk'); await pg.click('#sim_step'); await pg.waitForFunction(c => document.getElementById('simclk').textContent != c, c); } };
  await stepN(1);
  await pg.click(sw('I_Start')); await stepN(1);
  await pg.click(sw('I_Start')); await stepN(7);
  const st1 = await pg.evaluate(() => ({ br: document.querySelector('#io .sw[aria-label="I_BrakeReleased"]').getAttribute('aria-checked'),
    md: document.querySelector('#io .lamp[aria-label="Q_MotorDown"]').classList.contains('on'), clk: document.getElementById('simclk').textContent }));
  ok('E7UI-16 互動模擬:放煞車 0.5 s 後 I_BrakeReleased 自動 ON、馬達開始下降', st1.br === 'true' && st1.md, JSON.stringify(st1));
  await pg.evaluate(() => document.querySelector('#tab_sim .card').scrollIntoView({ block: 'start' }));
  await shot('02_sim_driven_inputs.png');

  // ---- 5. 批次執行(長時程)套用回授規則 ----
  await pg.evaluate(() => { document.getElementById('batchbox').open = true; });
  await pg.fill('#dur', '2h'); await pg.dispatchEvent('#dur', 'input');
  if (!(await pg.isChecked('#longmode'))) await pg.click('#longmode');
  await pg.fill('#events', '1:I_EStopOk=true\n3:I_Start=true\n5:I_Start=false');
  await pg.evaluate(() => { document.getElementById('runst').textContent = ''; });
  await pg.click('#batchbtn');
  await pg.waitForFunction("document.getElementById('runst').textContent.trim().length>0", null, { timeout: 30000 });
  let r = await pg.evaluate(() => ({ st: document.getElementById('runst').textContent, rows: lastWave.rows.length, cols: lastWave.columns, last: lastWave.rows[lastWave.rows.length - 1] }));
  const col = n => r.cols.indexOf(n);
  ok('E7UI-17 長時程批次 2 h 套用 4 條規則:一個完整循環(nDone = 1、回到 IDLE),摘要列出觸發次數',
     r.st.includes('🔌 設備回授 4 條(觸發') && r.last[col('nDone')] === 1 && r.last[col('st')] === 0 && r.rows < 200, `${r.st} / rows ${r.rows}`);
  await pg.evaluate(() => wvFit && wvFit());
  await pg.evaluate(() => document.getElementById('wavebox').scrollIntoView({ block: 'center' }));
  await shot('03_long_batch_feedback.png');

  // ---- 6. 取消勾選:不套用規則,輸入恢復可強制 ----
  await pg.evaluate(() => document.getElementById('io').scrollIntoView({ block: 'start' }));
  await pg.click('#usefb');
  await pg.click('#sim_reset');
  await pg.waitForFunction(() => document.querySelector('#io .sw[aria-label="I_AtTop"]') && !document.querySelector('#io .ad.fbd'), null, { timeout: 5000 }).catch(() => {});
  const io2 = await pg.evaluate(() => ({ fb: document.querySelectorAll('#io .ad.fbd').length, dis: document.querySelector('#io .sw[aria-label="I_AtTop"]').disabled }));
  ok('E7UI-18 取消「套用設備回授規則」後重設:沒有「回授」標記、I_AtTop 可手動切換', io2.fb === 0 && !io2.dis, JSON.stringify(io2));
  await pg.click('#usefb');

  // ---- 7. 情境停用規則時 set 被驅動的輸入 → 步驟錯誤訊息 ----
  const badSc = JSON.parse(LIFT_SC); badSc.steps = [{ name: 'oops', set: { I_AtTop: false }, ms: 100 }];
  await loadScn(JSON.stringify(badSc));
  await pg.evaluate(() => { document.getElementById('tstout').textContent = ''; });
  await pg.click('#tstbtn'); await pg.waitForFunction("document.getElementById('tstout').textContent.length>0");
  const eo = await pg.textContent('#scnbody');
  ok('E7UI-19 啟用中規則的目標被 set:步驟列顯示錯誤並提示先停用規則', eo.includes("I_AtTop is driven by feedback rule '上升到頂'") && eo.includes('"feedback": {"上升到頂": false}'), eo.slice(0, 200));
  await loadScn(LIFT_SC);

  // ---- 8. 深色主題 ----
  await pg.evaluate(() => setTheme('dark'));
  await T('test');
  await pg.evaluate(() => { document.getElementById('tstout').textContent = ''; });
  await pg.click('#tstbtn'); await pg.waitForFunction("document.getElementById('tstout').textContent.startsWith('PASS')", null, { timeout: 20000 });
  await pg.evaluate(() => document.getElementById('fbbox').scrollIntoView({ block: 'center' }));
  const dark = await pg.$eval('#fbbox', e => getComputedStyle(e).backgroundColor);
  ok('E7UI-20 深色主題規則表', !/255, 255, 255/.test(dark), dark);
  await shot('04_rules_dark.png');
  await pg.evaluate(() => setTheme('auto'));

  // ---- 9. 手機版 ----
  const mctx = await b.newContext({ viewport: { width: 390, height: 844 }, deviceScaleFactor: 2, isMobile: true, hasTouch: true });
  const mp = await mctx.newPage(); mp.on('pageerror', e => errs.push(String(e)));
  await mp.goto(URL0); await ready(mp);
  await mp.evaluate(src => { document.getElementById('code').value = src; document.getElementById('code').dispatchEvent(new Event('input')); }, LIFT);
  await mp.evaluate(() => { if (typeof mview === 'function') mview('panel'); });
  await loadScn(LIFT_SC, mp);
  await mp.evaluate(() => document.getElementById('fbbox').scrollIntoView({ block: 'start' }));
  const ov = await mp.evaluate(() => ({ sw: document.documentElement.scrollWidth, cw: document.documentElement.clientWidth, rows: document.querySelectorAll('#fbbody tr').length,
    when: document.querySelector('#fbbody input[data-fk="when"]').getBoundingClientRect().width }));
  ok('E7UI-21 手機版(390 px)規則表在框內橫向捲動、條件欄可編輯、頁面不水平捲動', ov.rows === 4 && ov.sw <= ov.cw + 1 && ov.when > 100, JSON.stringify(ov));
  await shot('05_rules_mobile.png', mp);
  await mctx.close();

  ok('E7UI-22 全程無 JS 例外', errs.length === 0, errs.join(' | ').slice(0, 200));
  await b.close();
  const fail = res.filter(r => !r.pass).length;
  console.log(`\n${res.length - fail}/${res.length} PASS`);
  fs.writeFileSync(S + 'results.json', JSON.stringify(res, null, 1));
  process.exit(fail ? 1 : 0);
})().catch(e => { console.error(e); process.exit(1); });

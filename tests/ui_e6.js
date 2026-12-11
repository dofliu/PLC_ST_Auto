// E6 UI 測試:長時程模擬(U18)— 模擬頁批次執行的「時間長度」與「長時程模式」(計時器快轉、只保留變化點)、
// 以時間寫的輸入事件(600s: / 40min:)、超過 5,000 週期自動改用長時程模式、波形上快轉區間的虛線與經過時間、
// 游標讀值顯示時間、一般批次不受影響、情境測試頁顯示長時程摘要(與逐週期結果相同)、手機版與深色主題。
// 先啟動 `python -m plc_st serve --port 8765`,再執行:NODE_PATH=$(npm root -g) node tests/ui_e6.js [截圖資料夾]
const { chromium } = require('playwright');
const fs = require('fs');
const path = require('path');
const S = path.resolve(process.argv[2] || 'docs/screenshots/e6') + '/';
const URL0 = process.env.PLC_URL || 'http://127.0.0.1:8765/';
const ROOT = path.resolve(__dirname, '..');
fs.mkdirSync(S, { recursive: true });

const OVEN = fs.readFileSync(path.join(ROOT, 'examples/soak_oven.st'), 'utf8');
const OVEN_SC = fs.readFileSync(path.join(ROOT, 'examples/soak_oven.scenario.json'), 'utf8');
const MOTOR = fs.readFileSync(path.join(ROOT, 'examples/motor.st'), 'utf8');
// 升溫 → 40 min 後溫度到達 → 保溫 2 h → 冷卻 30 min → 完成;11600 s 再啟動,溫度一直未到 → 45 min 逾時警報
const EVENTS = `0:I_EStopOk=true
1:I_Start=true
3:I_Start=false
40min:I_TempReached=true
11500s:I_TempReached=false
11600s:I_Start=true
11600.3s:I_Start=false`;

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
  const batch = async (opt, p = pg) => {
    await T('sim', p);
    await p.evaluate(() => { document.getElementById('batchbox').open = true; });
    await p.fill('#scan', String(opt.scan || 10));
    await p.fill('#cycles', String(opt.cycles || 80));
    await p.fill('#dur', opt.dur || '');
    await p.dispatchEvent('#dur', 'input');
    const lm = await p.isChecked('#longmode');
    if (!!opt.long !== lm) await p.click('#longmode');
    await p.fill('#events', opt.events || '');
    await p.evaluate(() => { document.getElementById('runst').textContent = ''; });
    await p.click('#batchbtn');
    await p.waitForFunction("document.getElementById('runst').textContent.trim().length>0", null, { timeout: 30000 });
    await p.waitForTimeout(200);
    return p.evaluate(() => ({ st: document.getElementById('runst').textContent.trim(), cls: document.getElementById('runst').className,
      long: lastWave && lastWave.long || null, rows: lastWave ? lastWave.rows.length : 0, cols: lastWave ? lastWave.columns : [],
      last: lastWave ? lastWave.rows[lastWave.rows.length - 1] : null, cur: document.getElementById('wavecur').textContent,
      info: document.getElementById('durinfo').textContent, lm: document.getElementById('longmode').checked,
      pill: document.getElementById('st_run').textContent, toasts: document.getElementById('toasts').innerText }));
  };

  // ---- 1. 時間長度換算 ----
  await setCode(OVEN);
  await T('sim');
  await pg.evaluate(() => { document.getElementById('batchbox').open = true; });
  await pg.fill('#scan', '100'); await pg.fill('#dur', '4h'); await pg.dispatchEvent('#dur', 'input');
  let info = await pg.textContent('#durinfo');
  ok('E6UI-01 時間長度 4h、掃描 100 ms → 「= 144,000 個掃描週期(4 h 0 min 0 s)」並提示自動改用長時程模式',
     info.includes('= 144,000 個掃描週期(4 h 0 min 0 s)') && info.includes('自動改用長時程模式'), info);
  await pg.fill('#dur', '2 小時'); await pg.dispatchEvent('#dur', 'input');
  info = await pg.evaluate(() => ({ t: document.getElementById('durinfo').textContent, c: document.getElementById('durinfo').className }));
  ok('E6UI-02 無法辨識的時間長度 → 紅字說明格式', info.c.includes('er') && info.t.includes('無法辨識'), JSON.stringify(info));
  const ev = await pg.evaluate(() => parseEv('600s:a=true\n40min:b=1\n1.5h:c=false\n250ms:d=T#5s\n7:e=RUN', 100));
  ok('E6UI-03 事件可寫時間(600s / 40min / 1.5h / 250ms)換算為週期,原本的週期寫法不變',
     JSON.stringify(ev.map(e => e.cycle)) === '[6000,24000,54000,3,7]' && ev[3].value === 'T#5s' && ev[4].value === 'RUN', JSON.stringify(ev));
  const bad = await pg.evaluate(() => { try { parseEv('1.5:a=true', 100); return 'no error'; } catch (e) { return e.message; } });
  ok('E6UI-04 沒有單位的小數週期 → 事件格式錯誤', bad.includes('事件格式錯誤'), bad);

  // ---- 2. 4 h 長時程批次(超過 5,000 週期自動改用長時程模式) ----
  let r = await batch({ scan: 100, dur: '4h', events: EVENTS });
  ok('E6UI-05 144,000 週期 > 5,000:自動勾選長時程模式並提示', r.lm && /已改用長時程模式/.test(r.toasts), r.toasts.slice(0, 120));
  ok('E6UI-06 結果列:144,000 週期(4 h 0 min 0 s)· 快轉跳過 99.x% · 變化點 n 列 · 耗時',
     /^144,000 週期\(4 h 0 min 0 s\)· 快轉跳過 99\.\d+% · 變化點 \d+ 列 · 耗時 [\d.]+ s$/.test(r.st) && r.long && r.long.skipped > 143000, r.st);
  const last = Object.fromEntries(r.cols.map((c, i) => [c, r.last[i]]));
  ok('E6UI-07 最終狀態:第 144,000 週期、14,400,000 ms、升溫逾時 → 警報(st = ALARM)',
     last.cycle === 144000 && last.time_ms === 14400000 && last.Q_Alarm === true && last.Q_Heater === false && last.st === 900, JSON.stringify(last));
  ok('E6UI-08 波形只有變化點(< 40 列),狀態列 pill「✔ 模擬 4 h 0 min 0 s」', r.rows < 40 && r.pill === '✔ 模擬 4 h 0 min 0 s', `${r.rows} 列 · ${r.pill}`);
  ok('E6UI-09 波形說明:「n 個變化點 · 虛線 = 快轉/無變化區間」', /\d+ 個變化點 · 虛線 = 快轉\/無變化區間/.test(r.cur), r.cur);
  // 經過時間標籤:以波形資料計算應出現的「+2 h …」區間(保溫)
  const gaps = await pg.evaluate(() => { const R = lastWave.rows, out = []; for (let i = 1; i < R.length; i++) if (R[i][0] - R[i - 1][0] > 1) out.push(fmtDur(R[i][1] - R[i - 1][1])); return out; });
  ok('E6UI-10 快轉區間含保溫 2 h、升溫 40 min、冷卻 30 min、逾時 45 min(波形軸標示 +2h / +40m / +30m / +45m)',
     ['2 h 0 min 0 s', '40 min 0 s', '30 min 0 s', '45 min 0 s'].every(x => gaps.includes(x)) &&
     JSON.stringify(await pg.evaluate(() => [7200200, 2399700, 1800100, 2700000, 100000, 300].map(fmtDurS))) === '["2h","40m","30m","45m","1m40s","300ms"]', JSON.stringify(gaps));
  await pg.evaluate(() => document.getElementById('batchbox').scrollIntoView({ block: 'start' }));
  await shot('01_long_batch.png');
  // 游標讀值:時間以 h/min/s 顯示
  const box = await pg.locator('#wave').boundingBox();
  await pg.mouse.move(box.x + box.width * 0.55, box.y + 20);
  await pg.waitForTimeout(200);
  const cur = await pg.textContent('#wavecur');
  ok('E6UI-11 游標讀值顯示「游標 週期 n · x h y min z s」', /^游標 週期 \d+ · (\d+ h )?\d+ min [\d.]+ s$/.test(cur), cur);
  await shot('02_long_cursor.png');
  await pg.mouse.move(box.x - 50, box.y - 50);

  // ---- 3. 一般批次不受影響 ----
  await setCode(MOTOR);
  r = await batch({ scan: 10, cycles: 80, events: '2:start=true\n40:start=false\n60:stop=true', long: false });
  ok('E6UI-12 一般批次(80 週期、未勾長時程):逐週期 80 列、結果文字與之前相同', r.st === '80 週期' && r.rows === 80 && !r.long, `${r.st} / ${r.rows}`);
  r = await batch({ scan: 10, cycles: 80, events: '2:start=true\n40:start=false\n60:stop=true', long: true });
  ok('E6UI-13 同一批次勾選長時程:只有變化點、最終狀態與逐週期相同', r.long && r.rows < 80 && r.last[0] === 80, `${r.st} / ${r.rows}`);

  // ---- 4. 情境測試頁:長時程摘要 ----
  await setCode(OVEN);
  await T('test');
  await pg.click('#scnmode_j'); await pg.fill('#scn', OVEN_SC);
  await pg.click('#scnmode_t'); await pg.waitForTimeout(150);
  await pg.evaluate(() => { document.getElementById('tstout').textContent = ''; });
  const t0 = Date.now();
  await pg.click('#tstbtn'); await pg.waitForFunction("document.getElementById('tstout').textContent.length>0");
  const secs = (Date.now() - t0) / 1000;
  const out = await pg.textContent('#tstout');
  ok('E6UI-14 soak_oven 情境(約 4 h)12/12 PASS,數秒內完成', out.startsWith('PASS · 12/12 步驟') && secs < 5, `${out.split('\n')[0]} · ${secs}s`);
  ok('E6UI-15 結果顯示「⏩ 長時程:模擬 4 h 5 min 1 s(147,011 個掃描週期,快轉跳過 … 個,結果與逐週期相同)」',
     /⏩ 長時程:模擬 4 h 5 min 1 s\(147,011 個掃描週期,快轉跳過 [\d,]+ 個,結果與逐週期相同\)/.test(out), out.replace(/\n/g, ' | '));
  const pill = await pg.textContent('#st_tst');
  ok('E6UI-16 狀態列「✔ 情境 PASS 12/12 · CASE 100%」', pill === '✔ 情境 PASS 12/12 · CASE 100%', pill);
  await pg.evaluate(() => document.getElementById('tstout').scrollIntoView({ block: 'center' }));
  await shot('03_long_scenario.png');

  // ---- 5. 深色主題 ----
  await pg.evaluate(() => setTheme('dark'));
  await setCode(OVEN);
  r = await batch({ scan: 100, dur: '4h', events: EVENTS, long: true });
  ok('E6UI-17 深色主題長時程波形', r.long && r.rows < 40, r.st);
  await pg.evaluate(() => document.getElementById('batchbox').scrollIntoView({ block: 'start' }));
  await shot('04_long_batch_dark.png');
  await pg.evaluate(() => setTheme('auto'));

  // ---- 6. 手機版 ----
  const mctx = await b.newContext({ viewport: { width: 390, height: 844 }, deviceScaleFactor: 2, isMobile: true, hasTouch: true });
  const mp = await mctx.newPage(); mp.on('pageerror', e => errs.push(String(e)));
  await mp.goto(URL0); await ready(mp);
  await mp.evaluate(src => { document.getElementById('code').value = src; document.getElementById('code').dispatchEvent(new Event('input')); }, OVEN);
  await mp.evaluate(() => { if (typeof mview === 'function') mview('panel'); });
  r = await batch({ scan: 100, dur: '4h', events: EVENTS, long: true }, mp);
  await mp.evaluate(() => document.getElementById('batchbox').scrollIntoView({ block: 'start' }));
  const ov = await mp.evaluate(() => ({ sw: document.documentElement.scrollWidth, cw: document.documentElement.clientWidth }));
  ok('E6UI-18 手機版(390 px)長時程批次可執行、不造成水平捲動', r.long && ov.sw <= ov.cw + 1, JSON.stringify(ov) + ' ' + r.st);
  await shot('05_long_mobile.png', mp);
  await mctx.close();

  ok('E6UI-19 全程無 JS 例外', errs.length === 0, errs.join(' | ').slice(0, 200));
  await b.close();
  const fail = res.filter(r => !r.pass).length;
  console.log(`\n${res.length - fail}/${res.length} PASS`);
  fs.writeFileSync(S + 'results.json', JSON.stringify(res, null, 1));
  process.exit(fail ? 1 : 0);
})().catch(e => { console.error(e); process.exit(1); });

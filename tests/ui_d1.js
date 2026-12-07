// D1 UI 測試:安裝版(pip install . / Docker 映像)的 Web UI。
// 預設連 http://127.0.0.1:8765/;測 Docker 容器時:
//   docker run -d -p 127.0.0.1:8765:8765 plc-st
//   NODE_PATH=$(npm root -g) node tests/ui_d1.js [截圖資料夾]
// 環境變數 PLC_URL 可改位址。版本號以 repo 的 plc_st/__init__.py 為準(確認跑的是這一版)。
const { chromium } = require('playwright');
const fs = require('fs');
const path = require('path');
const R = path.resolve(__dirname, '..') + '/';
const S = path.resolve(process.argv[2] || 'docs/screenshots/D1') + '/';
const URL0 = process.env.PLC_URL || 'http://127.0.0.1:8765/';
const BM = R + 'plc_st/benchmark_tasks/';
const VER = /__version__\s*=\s*"([^"]+)"/.exec(fs.readFileSync(R + 'plc_st/__init__.py', 'utf8'))[1];
fs.mkdirSync(S, { recursive: true });
(async () => {
  const b = await chromium.launch();
  const ctx = await b.newContext({ viewport: { width: 1440, height: 900 }, deviceScaleFactor: 2 });
  const pg = await ctx.newPage();
  const errs = []; pg.on('pageerror', e => errs.push(String(e)));
  const res = []; const ok = (n, c, d = '') => { res.push(!!c); console.log((c ? 'PASS ' : 'FAIL ') + n + (d ? '  [' + d + ']' : '')); };
  const T = async t => { await pg.click(`#nav button[data-t=${t}]`); };
  const shot = async (p, f) => { await p.evaluate(() => { document.getElementById('toasts').innerHTML = ''; }); await p.waitForTimeout(150); await p.screenshot({ path: S + f }); };
  const ready = p => p.waitForFunction("document.querySelectorAll('#profile option').length>3");
  const rd = f => fs.readFileSync(BM + f, 'utf8');

  await pg.goto(URL0); await ready(pg);
  await pg.evaluate(() => { try { localStorage.clear(); } catch (e) {} });
  await pg.reload(); await ready(pg);

  // 1. 設定頁「關於」顯示版本(/api/version)
  await T('set');
  await pg.waitForFunction("document.getElementById('ver').textContent!=='—'", null, { timeout: 5000 });
  const ver = await pg.innerText('#ver');
  ok(`D1-01 設定頁「關於」顯示版本 v${VER}`, ver === 'v' + VER, ver);
  ok('D1-02 顯示伺服器 Python 版本', /^\d+\.\d+\.\d+/.test(await pg.innerText('#pyver')), await pg.innerText('#pyver'));
  await pg.locator('#aboutcard').scrollIntoViewIfNeeded();
  await shot(pg, '01_about_version.png');

  // 2. 題庫題目在安裝版的測試頁執行:BM-04 交通號誌參考解 PASS(逐週期不變式)
  await pg.fill('#code', rd('04_traffic_light/reference.st'));
  await T('test'); await pg.click('#scnmode_j'); await pg.fill('#scn', rd('04_traffic_light/scenario.json'));
  await pg.click('#scnmode_t'); await pg.waitForTimeout(200);
  await pg.evaluate(() => { document.getElementById('tstout').textContent = ''; });
  await pg.click('#tstbtn'); await pg.waitForFunction("document.getElementById('tstout').textContent.length>0");
  const o2 = await pg.innerText('#tstout');
  ok('D1-03 BM-04 交通號誌參考解情境 PASS', o2.trim().startsWith('PASS'), o2.slice(0, 120));
  await shot(pg, '02_bm04_scenario_pass.png');

  // 3. 模擬:批次執行並繪製波形
  await T('sim');
  await pg.evaluate(() => { document.getElementById('batchbtn').closest('details').open = true; });
  await pg.fill('#events', '0:run=true\n150:run=false'); await pg.fill('#scan', '100'); await pg.fill('#cycles', '200');
  await pg.click('#batchbtn'); await pg.waitForFunction("document.getElementById('simmode').textContent=='批次回放'", null, { timeout: 10000 });
  ok('D1-04 批次模擬完成並顯示波形', await pg.evaluate(() => !document.getElementById('wavebox').hidden));
  await shot(pg, '03_bm04_sim_wave.png');

  // 4. 匯出頁:PLCopen 卡片可匯出(安裝版含 TC6 XSD)
  await T('exp');
  await pg.waitForFunction("document.querySelectorAll('#tab_exp .xcard').length>=5", null, { timeout: 10000 });
  const nOk = await pg.evaluate(() => document.querySelectorAll('#tab_exp .xcard.ok').length);
  ok('D1-05 匯出頁:BM-04 至少 5 種格式可匯出', nOk >= 5, nOk + ' ok');
  await shot(pg, '04_export_cards.png');

  // 5. 手機寬度:關於卡片可見、整頁不橫向捲動
  const mp = await ctx.newPage(); mp.on('pageerror', e => errs.push(String(e)));
  await mp.setViewportSize({ width: 390, height: 844 });
  await mp.goto(URL0); await ready(mp);
  await mp.click('#nav button[data-t=set]');
  await mp.waitForFunction("document.getElementById('ver').textContent!=='—'", null, { timeout: 5000 });
  await mp.locator('#aboutcard').scrollIntoViewIfNeeded();
  ok('D1-06 手機 390px 關於卡片可見', await mp.locator('#aboutcard').isVisible());
  ok('D1-07 手機 390px 整頁無橫向捲動', await mp.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth + 1));
  await shot(mp, '05_mobile_about.png');

  ok('D1-08 全程無 JS 錯誤', errs.length === 0, errs.join(' | '));
  await b.close();
  const n = res.filter(Boolean).length;
  console.log(`${n}/${res.length} PASS`);
  process.exit(n === res.length ? 0 : 1);
})().catch(e => { console.error(e); process.exit(1); });

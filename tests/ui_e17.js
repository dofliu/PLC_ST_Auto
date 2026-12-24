// E17 從客戶需求到 PLC(examples/geothermal/)在 Web UI 走一遍:範例需求 → AI 草稿(內建的真實 LLM 草稿,離線)→ 逐題回答 → 雙線圈被擋下
// → 定稿規格 → 工作區範例(規格 + 機架 + 點位表一起套用)→ 逐一驗證 → 測試 → 機架模擬 → 匯出。
// 先啟動 `python -m plc_st serve --port 8765`,再執行:NODE_PATH=$(npm root -g) node tests/ui_e17.js [截圖資料夾]
const { chromium } = require('playwright');
const fs = require('fs');
const path = require('path');
const S = path.resolve(process.argv[2] || 'docs/screenshots/e17') + '/';
const URL0 = process.env.PLC_URL || 'http://127.0.0.1:8765/';
const G = path.join(__dirname, '..', 'examples', 'geothermal') + '/';
fs.mkdirSync(S, { recursive: true });
const ANS = Object.fromEntries(fs.readFileSync(G + '02_answers.txt', 'utf8').split('\n').map(l => /^(Q\d+): (.*)$/.exec(l)).filter(Boolean).map(m => [m[1], m[2]]));

(async () => {
  const b = await chromium.launch();
  const pg = await (await b.newContext({ viewport: { width: 1440, height: 900 }, deviceScaleFactor: 2 })).newPage();
  const errs = []; pg.on('pageerror', e => errs.push(String(e)));
  const dlgs = []; pg.on('dialog', d => { dlgs.push(d.message()); d.accept(); });
  const res = []; const ok = (n, c, d = '') => { res.push({ name: n, pass: !!c, detail: String(d) }); console.log((c ? 'PASS ' : 'FAIL ') + n + (d !== '' ? '  [' + String(d).replace(/\n/g, ' ').slice(0, 240) + ']' : '')); };
  const T = t => pg.click(`#nav button[data-t=${t}]`);
  const ready = () => pg.waitForFunction("document.querySelectorAll('#profile option').length>3");
  const txt = sel => pg.evaluate(s => { const e = document.querySelector(s); return e ? e.innerText : ''; }, sel);
  const shot = async (name, top) => { if (top) await pg.evaluate(s => document.querySelector(s).scrollIntoView({ block: 'start' }), top); await pg.waitForTimeout(200); await pg.evaluate(() => { document.getElementById('toasts').innerHTML = ''; }); await pg.screenshot({ path: S + name }); };
  await pg.goto(URL0); await ready(); await pg.evaluate(() => localStorage.clear()); await pg.reload(); await ready();
  await pg.evaluate(() => setSplit(30));

  // ---- 1. 範例需求 ----
  await T('spec'); await pg.waitForFunction(() => document.querySelectorAll('#spreqsel option').length === 2);
  await pg.selectOption('#spreqsel', 'geothermal'); await pg.click('text=載入範例需求');
  await pg.waitForFunction(() => document.getElementById('spreq').value.includes('汽水分離器'));
  ok('E17UI-01 範例需求選單:載入地熱輔機的客戶需求(= examples/geothermal/request.txt)', (await pg.inputValue('#spreq')).trim() === fs.readFileSync(G + 'request.txt', 'utf8').trim());
  await pg.selectOption('#spreqsel', 'cooling_loop'); await pg.click('text=載入範例需求');
  await pg.waitForFunction(() => document.getElementById('spreq').value.includes('冷卻'));
  ok('E17UI-02 切換另一份範例需求不必確認(目前是範例內容,沒有自己的文字)', dlgs.length === 0);
  await pg.selectOption('#spreqsel', 'geothermal'); await pg.click('text=載入範例需求'); await pg.waitForFunction(() => document.getElementById('spreq').value.includes('汽水分離器'));

  // ---- 2. AI 草稿(內建的真實 LLM 草稿)----
  await pg.selectOption('#spexsel', 'geothermal_draft'); await pg.click('text=載入範例規格'); await pg.waitForFunction(() => sp.res && sp.res.units.length === 4);
  const p0 = await txt('#sppct');
  ok('E17UI-03 載入 AI 草稿:4 個單元、37 題未回答、17 項改回 TBD', (await txt('#spqn')) === '未回答 37 / 37' && (await txt('#spsum')).includes('已改回 TBD(17 項)'), p0);
  await shot('01_draft.png', '#spsum');

  // ---- 3. 逐題回答 → 帶入 ----
  await pg.evaluate(a => { for (const [q, t] of Object.entries(a)) { const e = document.getElementById('spq_' + q); e.value = t; e.dispatchEvent(new Event('input', { bubbles: true })); } }, ANS);
  await shot('02_answers.png', '#spqcard');
  await pg.click('#sprefbtn'); await pg.waitForFunction(() => /寫回|✘/.test(document.getElementById('sprefst').textContent), null, { timeout: 15000 });
  ok('E17UI-04 37 題回答帶入:寫回 62 項,Q36(不能寫成互鎖的條件)列為未採用並說明', (await txt('#sprefst')).includes('寫回 62 項') && (await txt('#spnotapp')).includes('Q36') && await pg.$$eval('#spnotapp li', x => x.length) === 1, await txt('#sprefst'));

  // ---- 4. 草稿的雙線圈 → 不能建立工作區 ----
  const errn = await pg.evaluate(() => sp.res.check.errors);
  ok('E17UI-05 帶入後仍有錯誤(REAL 放不進類比通道)→ 用規格產生停用,清單指出原因', errn >= 3 && await pg.isDisabled('#spwsbtn') && (await txt('#spisslist')).includes('放不進位址') && (await txt('#spisslist')).includes('MainSteamValveCmd'), errn);
  await shot('03_after_answers.png', '#spcheck');

  // ---- 5. 定稿 ----
  await pg.selectOption('#spexsel', 'geothermal'); await pg.click('text=載入範例規格'); await pg.waitForFunction(() => sp.res.units[1].name === 'PlantMaster');
  ok('E17UI-06 定稿規格:完整度 100%、已簽核(示範工程師)、可以產生', (await txt('#sppct')).startsWith('100%') && (await txt('#spsignst')).includes('示範工程師 於 2026-12-23 簽核') && await pg.isEnabled('#spwsbtn'), await txt('#sppct'));
  const v = await txt('#spview');
  ok('E17UI-07 單元間訊號顯示來源單元,不要求接點極性', v.includes('← Separator') && v.includes('← CoolingWaterPumpSet') && await pg.$$eval('#spview .tbdb', x => x.length) === 0);
  await shot('04_final_spec.png', '#spview');
  await pg.click('#spwsbtn'); await pg.waitForFunction(() => ws.pous.length === 5 && document.getElementById('tab_gen').classList.contains('on'));
  ok('E17UI-08 依單元建立工作區:4 個 FB(由 LLM 產生)+ 自動接線主程式;提醒有一條互鎖只在單元情境檢查', await pg.evaluate(() => ws.pous.filter(p => p.src === 'llm').length === 4 && ws.pous[4].code.includes('u_CoolingWaterPumpSet(') && sp.out.html.includes('晚一個掃描週期')));

  // ---- 6. 工作區範例(參考解)----
  await pg.selectOption('#wsexsel', 'geothermal'); dlgs.length = 0; await pg.click('#wsexbtn'); await pg.waitForFunction(() => ws.pous[0] && ws.pous[0].src === 'code' && ws.pous[0].name === 'FB_Separator' && rk.res);
  ok('E17UI-09 載入工作區範例:規格、機架、點位表一起套用,POU 對應規格單元;先列出會取代的內容', await pg.isChecked('#usespec') && (await txt('#usespecst')).includes('✔ 已簽核') && await pg.evaluate(() => ws.pous.slice(0, 4).every(p => p.unit) && rk.cfg.slots['3'].model === 'SM 1231 AI4' && document.getElementById('tags').value.includes('SeparatorLevel')) && dlgs.length === 1 && dlgs[0].includes('工作區'), dlgs.join('/'));
  await pg.click('#genbtn'); await pg.waitForFunction(() => genCtl === null && /工作區完成|✘/.test(document.getElementById('genst').textContent), null, { timeout: 60000 });
  const w = await pg.evaluate(() => ({ st: ws.pous.map(p => p.st), sc: ws.pous.map(p => p.res.scenario.steps + (p.res.scenario.passed ? '✔' : '✘')), cov: ws.pous.map(p => p.res.scenario.coverage.percent), same: document.getElementById('code').value }));
  ok('E17UI-10 逐一驗證:單元情境 20 / 48 / 23 / 16 步、整合情境 67 步全部通過,CASE 100%', w.st.every(s => s === 'ok') && w.sc.join() === '20✔,48✔,23✔,16✔,67✔' && w.cov.filter(x => x !== null).every(x => x === 100), JSON.stringify(w.sc) + JSON.stringify(w.cov));
  ok('E17UI-11 合併結果 = examples/geothermal/geothermal.st(檔頭附四個單元的極性與安全責任)', w.same === fs.readFileSync(G + 'geothermal.st', 'utf8'));
  await pg.click('#wstabs button[data-i="4"]'); await shot('05_workspace_verified.png', '#wsbox');

  // ---- 7. 測試 / 模擬 / 匯出 ----
  await T('test'); await pg.click('#tab_test button:has-text("執行情境")'); await pg.waitForFunction(() => /PASS|FAIL/.test(document.getElementById('tstout').textContent), null, { timeout: 30000 });
  ok('E17UI-12 整合情境:67 步通過、模擬 8 小時以上、CASE 10/10', (await txt('#tstout')).includes('PASS · 67/67') && /8 h 1\d min/.test(await txt('#tstout')) && (await txt('#covbadge')).includes('10/10'), await txt('#tstout'));
  await shot('06_test_pass.png');
  await T('sim'); await pg.waitForFunction(() => document.getElementById('rkbadge').textContent.includes('已綁定'));
  await pg.evaluate(() => { document.getElementById('events').value = ['0:StopPB=true', '0:EStopOK=true', '0:HighPressureRelayOK=true', '0:Pump1OverloadOK=true', '0:Pump2OverloadOK=true', '0:TankPumpLevelOK=true', '0:SeparatorLevel=9677', '0:SeparatorPressure=16589', '0:ReturnWaterTemperature=9677', '5:StartPB=true', '8:StartPB=false'].join('\n'); document.getElementById('scan').value = 100; document.getElementById('cycles').value = 120; document.getElementById('batchbox').open = true; document.getElementById('rkcfgbox').open = false; });
  await pg.click('#batchbtn');
  await pg.waitForFunction(() => lastWave && lastWave.rows && lastWave.rows.length > 100, null, { timeout: 20000 });
  const last = await pg.evaluate(() => { const r = lastWave.rows[lastWave.rows.length - 1]; return Object.fromEntries(lastWave.meta.map((m, k) => [m.name, r[k + 2]])); });
  ok('E17UI-13 機架模擬:啟動 → 1 號泵、建壓後開主汽閥、開到位後運轉燈、33–35 °C 風扇運轉', [last.Pump1RunCmd, last.MainSteamValveCmd, last.RunLamp, last.CoolingTowerFanCmd].every(Boolean) && !last.AlarmLamp, JSON.stringify({ p: last.Pump1RunCmd, v: last.MainSteamValveCmd, r: last.RunLamp, f: last.CoolingTowerFanCmd }));
  await shot('07_rack_sim.png', '#rackcard');
  await T('exp'); await pg.waitForFunction(() => document.querySelectorAll('.xcard').length >= 6);
  ok('E17UI-14 匯出:SCL / PLCopen / ST 可匯出;假設檢核卡列出 23 項(含安全責任)', await pg.evaluate(() => ['scl', 'plcopen', 'st'].every(f => document.querySelector(`.xcard[data-fmt=${f}]`).classList.contains('ok'))) && (await txt('#tab_exp')).includes('0 / 23'), (await txt('#tab_exp')).slice(0, 80));
  await shot('08_export.png');
  ok('E17UI-15 沒有頁面錯誤', errs.length === 0, errs.join(' | '));
  const fail = res.filter(r => !r.pass).length;
  fs.writeFileSync(S + 'results.json', JSON.stringify(res, null, 1));
  console.log(`\n${res.length - fail}/${res.length} PASS`);
  await b.close();
  process.exit(fail ? 1 : 0);
})().catch(e => { console.error('ERROR', e); process.exit(2); });

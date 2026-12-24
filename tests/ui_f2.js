// F2 完整功能測試發現的介面缺陷 → 回歸:連按「執行」/ 執行中單步、斷電重啟不弄壞虛擬 PLC、掃描週期與批次週期數檢查、事件值依型別解析、
// 執行期錯誤標到行、REAL 溢位顯示、×1 速度準確、輸入值範圍、Big5 / 二進位檔案、多份文件部分失敗。離線執行,不需金鑰。
// 先啟動 `python -m plc_st serve --port 8765`,再執行:NODE_PATH=$(npm root -g) node tests/ui_f2.js [截圖資料夾]
const { chromium } = require('playwright');
const fs = require('fs');
const os = require('os');
const path = require('path');
const S = path.resolve(process.argv[2] || 'docs/screenshots/f2') + '/';
const URL0 = process.env.PLC_URL || 'http://127.0.0.1:8765/';
const R = path.join(__dirname, '..') + '/';
fs.mkdirSync(S, { recursive: true });
const read = p => fs.readFileSync(R + p, 'utf8');

(async () => {
  const b = await chromium.launch();
  const pg = await (await b.newContext({ viewport: { width: 1440, height: 900 }, deviceScaleFactor: 2 })).newPage();
  const errs = []; pg.on('pageerror', e => errs.push(String(e))); pg.on('dialog', d => d.accept());
  const res = []; const ok = (n, c, d = '') => { res.push({ name: n, pass: !!c, detail: String(d) }); console.log((c ? 'PASS ' : 'FAIL ') + n + (d !== '' ? '  [' + String(d).replace(/\n/g, ' ').slice(0, 260) + ']' : '')); };
  const T = t => pg.click(`#nav button[data-t=${t}]`);
  const ready = () => pg.waitForFunction("document.querySelectorAll('#profile option').length>3");
  const txt = sel => pg.evaluate(s => { const e = document.querySelector(s); return e ? e.innerText : ''; }, sel);
  // 一次設定整段(等同貼上);Playwright 的 fill 會逐行插入,361 行在較慢的 CI 機器上超過 30 秒(使用者貼上只要 0.1 秒)
  const setCode = async c => { await pg.evaluate(x => { const e = document.getElementById('code'); e.value = x; e.dispatchEvent(new Event('input', { bubbles: true })); }, c); await pg.waitForTimeout(80); };
  const toasts = () => txt('#toasts');
  const clear = () => pg.evaluate(() => { document.getElementById('toasts').innerHTML = ''; });
  const shot = async (name, sel) => { if (sel) await pg.evaluate(s => document.querySelector(s).scrollIntoView({ block: 'center' }), sel); await pg.waitForTimeout(150); await pg.screenshot({ path: S + name }); };
  await pg.goto(URL0); await ready(); await pg.evaluate(() => localStorage.clear()); await pg.reload(); await ready();

  // ---- 1. 互動模擬:請求不重疊 ----
  await T('sim'); await pg.selectOption('#profile', 'siemens-s7-1200'); await setCode(read('examples/multiaxis/lift4.st'));
  await pg.selectOption('#simspeed', '10');
  await pg.dblclick('#sim_run'); await pg.waitForTimeout(1500);
  let s = await pg.evaluate(() => ({ mode: sim.mode, cyc: sim.rows[sim.rows.length - 1][0] }));
  ok('F2UI-01 連按兩次「執行」:只有一個執行迴圈,多軸範例照常執行(原本 1 秒內出現假的執行期錯誤)', s.mode === 'run' && s.cyc > 200 && !(await toasts()).includes('模擬錯誤'), JSON.stringify(s));
  for (let i = 0; i < 4; i++) { await pg.click('#sim_power'); await pg.waitForTimeout(250); }
  s = await pg.evaluate(() => ({ mode: sim.mode, run: sim.run }));
  ok('F2UI-02 ×10 執行中連續斷電重啟 4 次:仍在執行、沒有錯誤', s.mode === 'run' && s.run && !(await toasts()).includes('模擬錯誤'), JSON.stringify(s));
  await pg.click('#simclk'); await pg.keyboard.press('Alt+s'); await pg.waitForTimeout(500);
  const c1 = await pg.evaluate(() => sim.rows[sim.rows.length - 1][0]); await pg.waitForTimeout(600);
  const c2 = await pg.evaluate(() => sim.rows[sim.rows.length - 1][0]);
  ok('F2UI-03 執行中按 Alt+S(單步):停下來並前進一個週期,之後不再自己跑', c1 === c2 && await pg.evaluate(() => sim.mode === 'pause' && !sim.run), `${c1} → ${c2}`);
  await pg.click('#sim_reset'); await pg.waitForFunction(() => sim.rows.length === 1);

  // ---- 2. ×1 速度 ----
  await pg.selectOption('#profile', 'iec'); await setCode('PROGRAM P\nVAR n : DINT; END_VAR\nn := n + 1;\nEND_PROGRAM\n'); await pg.selectOption('#simspeed', '1');
  const speeds = {};
  for (const ms of [20, 35]) {
    await pg.fill('#scan', String(ms)); await pg.click('#sim_reset'); await pg.waitForFunction(() => sim.rows.length === 1); await pg.click('#sim_run'); await pg.waitForFunction(() => sim.rows.length > 3);
    const m = await pg.evaluate(() => [performance.now(), sim.rows[sim.rows.length - 1][1]]); await pg.waitForTimeout(2500);
    const n = await pg.evaluate(() => [performance.now(), sim.rows[sim.rows.length - 1][1]]); await pg.click('#sim_pause');
    speeds[ms] = +((n[1] - m[1]) / (n[0] - m[0])).toFixed(2);
  }
  ok('F2UI-04 ×1「即時」速度誤差 8 % 以內:掃描週期 20 ms 與 35 ms(原本快 20 %、慢 30 %)', Object.values(speeds).every(v => v > 0.92 && v < 1.08), JSON.stringify(speeds));

  // ---- 3. 掃描週期、週期數 ----
  await pg.evaluate(() => { document.getElementById('batchbox').open = true; });
  const batch = async (scan, cycles, ev) => { await clear(); await pg.fill('#scan', scan); await pg.fill('#cycles', cycles); await pg.fill('#events', ev || ''); await pg.evaluate(() => { document.getElementById('runst').textContent = ''; }); await pg.click('#batchbtn'); await pg.waitForFunction(() => document.getElementById('runst').textContent); return (await txt('#runst')).trim(); };
  const bad = []; for (const v of ['', '0', '-10', '0.5']) bad.push(await batch(v, '80'));
  ok('F2UI-05 掃描週期空白 / 0 / 負值 / 小數 → 說明要填什麼,不執行(原本顯示執行成功,計時器卻停住)', bad.every(x => x.includes('掃描週期要填 1 以上的整數')), bad[1]);
  await shot('01_scan_check.png', '#batchbox');
  const bc = await batch('10', '0');
  ok('F2UI-06 批次週期數 0 → 說明', bc.includes('批次週期數要填 1 以上的整數'), bc);

  // ---- 4. 事件值依型別 ----
  await setCode("PROGRAM P\nVAR_INPUT s : STRING; u : ULINT; b : BOOL; w : WORD; END_VAR\nEND_PROGRAM\n");
  const last = () => pg.evaluate(() => { const r = lastWave.rows[lastWave.rows.length - 1]; return lastWave.columns.map((c, i) => c + '=' + JSON.stringify(r[i])).slice(2).join(' '); });
  await batch('10', '3', "1:s='HELLO WORLD'\n1:u=18446744073709551615\n1:b=TRUE\n1:w=16#00FF");
  let v = await last();
  ok("F2UI-07 事件值依型別解析:'HELLO WORLD'、ULINT 最大值、16#00FF(原本為 None、384、錯誤)", v.includes('s="HELLO WORLD"') && v.includes('w=255') && v.includes('u="18446744073709551615"'), v);
  const eb = await batch('10', '3', '1:b=TRUE;');
  ok('F2UI-08 打錯的值「TRUE;」→ 指出變數與型別(原本默默變成 FALSE)', eb.includes("b is BOOL; cannot set it to 'TRUE;'"), eb);

  // ---- 5. 執行期錯誤標到行 ----
  await setCode('PROGRAM P\nVAR a : ARRAY[1..3] OF INT; i : INT; hit : BOOL; END_VAR\ni := i + 1;\nIF a[i] > 0 THEN\n  hit := TRUE;\nEND_IF;\nEND_PROGRAM\n');
  await clear(); await pg.click('#sim_run'); await pg.waitForFunction(() => sim.mode === 'err');
  v = await pg.evaluate(() => [...document.querySelectorAll('#gutter div')].map((d, i) => d.classList.contains('er') ? i + 1 : 0).filter(Boolean).join());
  ok('F2UI-09 IF 條件的陣列索引超出範圍 → 編輯器標示第 4 行', v === '4' && (await toasts()).includes('line 4: array index 4 out of range'), v);
  await shot('02_error_line.png');

  // ---- 6. REAL 溢位 ----
  await setCode('PROGRAM Integrator\nVAR_OUTPUT y : REAL := 1.0; END_VAR\ny := y * 10.0;\nEND_PROGRAM\n');
  const ov = await batch('10', '60');
  v = await pg.evaluate(() => { const e = document.querySelector('#io .val'); return [e.textContent, e.classList.contains('ovf'), e.title].join('|'); });
  ok('F2UI-10 REAL 溢位:批次照常完成,面板顯示 +∞(紅字)與說明(原本整份結果解析失敗)', ov.startsWith('60 週期') && v.startsWith('+∞|true|'), v);
  await shot('03_real_overflow.png', '#io');

  // ---- 7. I/O 面板輸入 ----
  await setCode('PROGRAM P\nVAR_INPUT n : INT; w : WSTRING; END_VAR\nVAR_OUTPUT m : INT; END_VAR\nm := n;\nEND_PROGRAM\n');
  await pg.click('#sim_reset'); await pg.waitForFunction(() => sim.rows.length === 1 && sim.meta.length === 3); await clear();
  await pg.fill('#io input[aria-label=n]', '70000'); await pg.dispatchEvent('#io input[aria-label=n]', 'change');
  ok('F2UI-11 INT 輸入 70000 → 說明範圍,不寫入(原本默默變成 4464)', (await toasts()).includes('n 是 INT,可輸入 -32,768 ~ 32,767') && await pg.evaluate(() => !Object.keys(sim.pend).length), await toasts());
  await pg.fill('#io input[aria-label=n]', '1234'); await pg.dispatchEvent('#io input[aria-label=n]', 'change'); await pg.fill('#io input[aria-label=w]', '中文 A'); await pg.dispatchEvent('#io input[aria-label=w]', 'change');
  await pg.click('#sim_step'); await pg.waitForFunction(() => sim.rows.length === 2);
  v = JSON.stringify(await pg.evaluate(() => sim.rows[1].slice(2)));
  ok('F2UI-12 INT 1234 與 WSTRING「中文 A」正確寫入', v === '[1234,"中文 A",1234]', v);

  // ---- 8. 檔案編碼 ----
  const D = fs.mkdtempSync(path.join(os.tmpdir(), 'plcst-'));
  const csv = 'name,type,direction,init,comment,address\r\nstart,BOOL,IN,,\xb1\xd2\xb0\xca\xab\xf6\xb6s,%IX0.0\r\nmotor,BOOL,OUT,,\xb0\xa8\xb9F,%QX0.0\r\n';      // Big5:啟動按鈕、馬達
  fs.writeFileSync(D + '/big5.csv', Buffer.from(csv, 'latin1')); fs.writeFileSync(D + '/pic.csv', Buffer.from([0x89, 0x50, 0x4e, 0x47, 0, 0, 0, 1]));
  await T('gen'); await pg.setInputFiles('#tagsfile', D + '/big5.csv'); await pg.waitForFunction(() => document.getElementById('tags').value.includes('start'));
  ok('F2UI-13 上傳 Excel 存出的 Big5 點位表 → 中文註解正確', (await pg.inputValue('#tags')).includes('啟動按鈕') && (await pg.inputValue('#tags')).includes('馬達'));
  await clear(); await pg.setInputFiles('#tagsfile', D + '/pic.csv'); await pg.waitForFunction(() => document.getElementById('toasts').innerText);
  ok('F2UI-14 上傳不是文字的檔案 → 說明,原本的點位表不變', (await toasts()).includes('無法辨識文字編碼') && (await pg.inputValue('#tags')).includes('啟動按鈕'), await toasts());

  // ---- 9. 多份文件部分失敗 ----
  fs.writeFileSync(D + '/a.md', '冷卻水泵啟動前,警報喇叭必須先響 3 秒。'); fs.writeFileSync(D + '/bad.docx', 'not a zip'); fs.writeFileSync(D + '/c.txt', Buffer.from('\xc4\xb5\xb3\xf8', 'latin1'));
  await T('rag'); await pg.evaluate(() => ragClear()); await clear(); await pg.setInputFiles('#ragfile', [D + '/bad.docx', D + '/a.md', D + '/c.txt']); await pg.click('button:has-text("加入索引")');
  await pg.waitForFunction(() => document.getElementById('ragst').textContent.includes('沒有加入'));
  v = await txt('#ragst');
  ok('F2UI-15 三份文件其中一份損壞:另外兩份照常加入,並說明哪一份為什麼失敗(原本第一份失敗就全部中止)', v.includes('索引共 2 個片段') && v.includes('1 份沒有加入 — bad.docx:不是有效的 Word 文件'), v);
  await shot('04_rag_partial.png', '#ragst');
  fs.rmSync(D, { recursive: true, force: true });

  // ---- 10. 大量編輯 ----
  await pg.evaluate(x => { document.getElementById('code').value = x; }, read('examples/multiaxis/lift4.st')); await pg.focus('#code'); await pg.keyboard.press('Control+A');
  const t0 = Date.now(); await pg.keyboard.press('Tab'); const ms = Date.now() - t0, ind = await pg.evaluate(() => document.getElementById('code').value.split('\n').filter(l => l.trim()).every(l => l.startsWith('    ')));
  await pg.keyboard.press('Control+Z');
  ok('F2UI-16 全選 360 行按 Tab 縮排:2 秒內完成(原本約 9 秒)、可復原', ind && ms < 2000 && await pg.evaluate(() => /^\S/m.test(document.getElementById('code').value)), ms + ' ms');

  ok('F2UI-17 全程沒有 JS 例外', errs.length === 0, errs.join(' / '));
  fs.writeFileSync(S + 'results.json', JSON.stringify(res, null, 1) + '\n');
  console.log(`\n${res.filter(r => r.pass).length}/${res.length} PASS`);
  await b.close();
  process.exit(res.every(r => r.pass) ? 0 : 1);
})().catch(e => { console.error(e); process.exit(1); });

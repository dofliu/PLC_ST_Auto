// E2a UI 測試:列舉型別(U15)— 靜態檢查的列舉規則、I/O 面板顯示成員名稱與下拉選單強制、波形以名稱標示、
// 情境測試以名稱給值/比對與失敗訊息顯示名稱、批次事件寫名稱、U11 安全 lint 訊息使用列舉名稱、匯出頁 E2b 前的說明。
// 先啟動 `python -m plc_st serve --port 8765`,再執行:NODE_PATH=$(npm root -g) node tests/ui_e2a.js [截圖資料夾]
const { chromium } = require('playwright');
const fs = require('fs');
const path = require('path');
const S = path.resolve(process.argv[2] || 'docs/screenshots/e2a') + '/';
const URL0 = process.env.PLC_URL || 'http://127.0.0.1:8765/';
fs.mkdirSync(S, { recursive: true });

// 匿名示範:夾爪工站(自行撰寫);E_Mode 為輸入(I/O 面板下拉選單),seq 為內部狀態
const SRC = `TYPE E_Step : (IDLE := 0, CLAMP := 10, WORK := 20, UNCLAMP := 30, FAULT := 99); END_TYPE
TYPE E_Mode : (MAN, AUTO); END_TYPE
PROGRAM Station
VAR_INPUT
  I_Mode : E_Mode;
  I_Start : BOOL;
  I_Clamped : BOOL;
  I_Done : BOOL;
  I_Fault : BOOL;
END_VAR
VAR_OUTPUT
  Q_Clamp : BOOL;
  Q_Work : BOOL;
END_VAR
VAR
  seq : E_Step;
END_VAR
IF I_Fault THEN
  seq := E_Step#FAULT;
END_IF;
CASE seq OF
  IDLE:
    IF I_Start AND I_Mode = AUTO THEN seq := CLAMP; END_IF;
  E_Step.CLAMP:
    Q_Clamp := TRUE;
    IF I_Clamped THEN seq := WORK; END_IF;
  WORK:
    Q_Work := TRUE;
    IF I_Done THEN Q_Work := FALSE; seq := UNCLAMP; END_IF;
  UNCLAMP:
    Q_Clamp := FALSE;
    IF NOT I_Clamped THEN seq := IDLE; END_IF;
  FAULT:
    Q_Clamp := FALSE;
    Q_Work := FALSE;
    IF NOT I_Fault THEN seq := IDLE; END_IF;
END_CASE;
END_PROGRAM`;
const SCN = JSON.stringify({ scan_ms: 10, steps: [
  { name: '待機', cycles: 1, expect: { seq: 'IDLE', Q_Clamp: false } },
  { name: '自動啟動', set: { I_Mode: 'AUTO', I_Start: true }, cycles: 2, expect: { seq: 'E_Step#CLAMP', Q_Clamp: true } },
  { name: '夾緊', set: { I_Start: false, I_Clamped: true }, cycles: 1, expect: { seq: 'WORK' } },
  { name: '加工完成', set: { I_Done: true }, cycles: 1, expect: { seq: 'UNCLAMP', Q_Work: false } },
  { name: '鬆開', set: { I_Clamped: false, I_Done: false }, cycles: 1, expect: { seq: 'IDLE' } },
], invariants: [{ name: '未夾緊不加工', expr: 'NOT Q_Work OR seq = WORK' }] }, null, 1);

(async () => {
  const b = await chromium.launch();
  const ctx = await b.newContext({ viewport: { width: 1440, height: 900 }, deviceScaleFactor: 2 });
  const pg = await ctx.newPage();
  const errs = []; pg.on('pageerror', e => errs.push(String(e)));
  const res = []; const ok = (n, c, d = '') => { res.push({ name: n, pass: !!c, detail: d }); console.log((c ? 'PASS ' : 'FAIL ') + n + (d ? '  [' + d + ']' : '')); };
  const shot = async f => { await pg.evaluate(() => { document.getElementById('toasts').innerHTML = ''; }); await pg.waitForTimeout(150); await pg.screenshot({ path: S + f }); };
  const T = async t => { await pg.click(`#nav button[data-t=${t}]`); };
  const ready = () => pg.waitForFunction("document.querySelectorAll('#profile option').length>3");
  await pg.goto(URL0); await ready();
  await pg.evaluate(() => { try { localStorage.clear(); } catch (e) {} });
  await pg.reload(); await ready();
  const check = async code => {
    await T('gen'); await pg.fill('#code', code);
    await pg.evaluate(() => { document.getElementById('st_chk').textContent = ''; });
    await pg.click('button:has-text("靜態檢查")');
    await pg.waitForFunction("/檢查 \\d+ 錯/.test(document.getElementById('st_chk').textContent)", null, { timeout: 5000 });
    if (await pg.isHidden('#chkout')) await pg.click('#drawer [role=button]');
    return pg.innerText('#chkout');
  };

  // ---- 1. 靜態檢查 ----
  await check(SRC);
  const pill = await pg.innerText('#st_chk');
  ok('E2aUI-01 列舉範例(E_Step#X、E_Step.X、裸名稱、:= 給值)靜態檢查 0 錯 0 警告', /檢查 0 錯 \/ 0 警告/.test(pill), pill);
  const bad = SRC.replace('    IF I_Clamped THEN seq := WORK; END_IF;', '    IF I_Clamped THEN seq := 25; END_IF;\n    IF I_Mode = E_Step#WORK THEN seq := 20; END_IF;');
  const dw = await check(bad);
  ok('E2aUI-02 整數 25 不是 E_Step 成員 → error(列出成員與數值)', /error\s+line 26: 25 is not a value of E_Step \(IDLE=0, CLAMP=10, WORK=20, UNCLAMP=30, FAULT=99\)/.test(dw), dw.replace(/\n/g, ' | ').slice(0, 220));
  ok('E2aUI-03 不同列舉互相比較 → error(IF 條件也有行號);整數 20 是成員 → warning 建議 E_Step#WORK',
     /error\s+line 27: type mismatch: E_Step value compared with E_Mode/.test(dw) && /warning\s+line 27: integer 20 used for E_Step; write E_Step#WORK/.test(dw), dw.replace(/\n/g, ' | ').slice(0, 300));
  await shot('01_check_enum_rules.png');

  // ---- 2. U11 安全 lint 以列舉名稱說明 ----
  const lint = SRC.replace('    Q_Work := TRUE;\n', '    Q_Work := TRUE;\n    IF seq = E_Step#FAULT THEN Q_Work := FALSE; END_IF;\n');
  const dl = await check(lint);
  ok('E2aUI-04 U11:WORK 分支內比對 E_Step#FAULT 永遠為 FALSE(訊息用列舉名稱)',
     /error\s+line 29: safety: condition 'seq = E_Step#FAULT' is always FALSE inside CASE seq branch E_Step#WORK \(seq is E_Step#WORK here, never E_Step#FAULT/.test(dl), dl.replace(/\n/g, ' | ').slice(0, 260));
  await shot('02_safety_lint_enum.png');

  // ---- 3. 模擬:I/O 面板 ----
  await pg.fill('#code', SRC);
  await T('sim');
  await pg.click('#sim_step'); await pg.waitForSelector('#io .ior');
  const row = n => pg.evaluate(n => { const r = [...document.querySelectorAll('#io .ior')].find(e => e.querySelector('.nm').textContent == n); if (!r) return null; const s = r.querySelector('select'), v = r.querySelector('.val'), l = r.querySelector('.lamp'); return { ty: r.querySelector('.ty').textContent, sel: s ? s.value : null, opts: s ? [...s.options].map(o => o.textContent) : null, val: v ? v.textContent : l ? (l.classList.contains('on') ? 'TRUE' : 'FALSE') : null }; }, n);
  let seq = await row('seq'), mode = await row('I_Mode');
  ok('E2aUI-05 內部變數 seq 顯示成員名稱 IDLE、型別欄顯示 E_Step', seq && seq.val === 'IDLE' && seq.ty === 'E_Step', JSON.stringify(seq));
  ok('E2aUI-06 列舉輸入 I_Mode 以下拉選單呈現(MAN (0) / AUTO (1)),目前值 MAN', mode && mode.sel === 'MAN' && JSON.stringify(mode.opts) === '["MAN (0)","AUTO (1)"]', JSON.stringify(mode));
  await pg.selectOption('#io select[aria-label="I_Mode"]', 'AUTO');
  await pg.click('#io .sw[aria-label="I_Start"]');
  await pg.waitForFunction("document.querySelector('#io .sw[aria-label=\"I_Start\"]').getAttribute('aria-checked')=='true'");
  await pg.click('#sim_step'); await pg.waitForTimeout(300);
  await pg.click('#sim_step'); await pg.waitForTimeout(400);
  seq = await row('seq'); mode = await row('I_Mode');
  ok('E2aUI-07 下拉選 AUTO + 啟動 → seq 變 CLAMP、Q_Clamp 亮、I_Mode 保持 AUTO', seq.val === 'CLAMP' && (await row('Q_Clamp')).val === 'TRUE' && mode.sel === 'AUTO', `${JSON.stringify(seq)} ${JSON.stringify(mode)}`);
  await pg.evaluate(() => document.getElementById('io').scrollIntoView({ block: 'start' }));
  await shot('03_sim_io_enum.png');

  // ---- 4. 批次波形:事件寫名稱、seq 以匯流排顯示成員名稱 ----
  await pg.click('#sim_reset').catch(() => {});
  await pg.evaluate(() => { document.getElementById('batchbox').open = true; });
  await pg.fill('#cycles', '40');
  await pg.fill('#events', '2:I_Mode=AUTO\n3:I_Start=true\n8:I_Start=false\n10:I_Clamped=true\n18:I_Done=true\n20:I_Clamped=false\n21:I_Done=false\n30:I_Fault=true\n34:I_Fault=false');
  await pg.click('#batchbtn');
  await pg.waitForFunction("lastWave&&lastWave.rows&&lastWave.rows.length==40", null, { timeout: 8000 });
  const lane = await pg.evaluate(() => { const l = wv.lanes.find(x => x.nm == 'seq'), m = wv.lanes.find(x => x.nm == 'I_Mode'); const names = [...new Set(l.vals.map(v => fmtV(v, l.m.type)))]; return { kind: l.kind, mk: m.kind, names }; });
  ok('E2aUI-08 波形:seq / I_Mode 以匯流排(文字)顯示,依序出現 IDLE→CLAMP→WORK→UNCLAMP→IDLE→FAULT',
     lane.kind === 'str' && lane.mk === 'str' && JSON.stringify(lane.names) === '["IDLE","CLAMP","WORK","UNCLAMP","FAULT"]', JSON.stringify(lane));
  await pg.evaluate(() => document.getElementById('wavebox').scrollIntoView({ block: 'center' }));
  const box = await pg.$('#wave'); const bb = await box.boundingBox();
  await pg.mouse.move(bb.x + 132 + (bb.width - 142) * 14.5 / 40, bb.y + 30);
  await pg.waitForTimeout(200);
  await shot('04_wave_enum.png');

  // ---- 5. 情境測試 ----
  await T('test');
  await pg.click('#scnmode_j'); await pg.fill('#scn', SCN);
  await pg.click('#scnmode_t'); await pg.waitForTimeout(200);  // 表格模式執行,逐步結果留在表格中
  await pg.click('#tstbtn'); await pg.waitForFunction("document.getElementById('tstout').textContent.length>0");
  const out = await pg.innerText('#tstout');
  ok('E2aUI-09 情境以成員名稱給值與比對(AUTO、E_Step#CLAMP、WORK)全部通過', out.trim().startsWith('PASS'), out.slice(0, 160));
  const cells = await pg.evaluate(() => [...document.querySelectorAll('#scnbody .ck.ok')].map(e => e.textContent).filter(t => t.includes('seq')));
  ok('E2aUI-10 逐步結果顯示 seq=IDLE / seq=CLAMP(名稱而非數值)', cells.some(t => t.includes('seq=IDLE')) && cells.some(t => t.includes('seq=CLAMP')), cells.join(' | '));
  await shot('05_scenario_pass.png');
  // 表格模式直接輸入名稱
  const exp = await pg.$('#scnbody input[data-i="2"][data-k="expect"]');
  await exp.fill('seq=UNCLAMP'); await exp.dispatchEvent('input'); await exp.dispatchEvent('change');
  ok('E2aUI-11 表格模式期望值可直接寫列舉名稱 seq=UNCLAMP(不被判為格式錯誤)', !(await exp.getAttribute('class') || '').includes('bad'), await exp.getAttribute('title') || '');
  await pg.click('#tstbtn'); await pg.waitForFunction("document.getElementById('tstout').textContent.includes('FAIL')");
  const fo = await pg.innerText('#tstout');
  const fcell = await pg.evaluate(() => [...document.querySelectorAll('#scnbody .ck.er')].map(e => e.textContent).join(' | '));
  ok('E2aUI-12 失敗時以名稱說明:seq=WORK(預期 UNCLAMP)', /seq=WORK \(預期 'UNCLAMP'\)/.test(fcell) && /got "WORK"/.test(fo), `${fcell} || ${fo.slice(0, 120)}`);
  await pg.evaluate(() => { const r = document.querySelector('#scnbody tr.fail'); if (r) r.scrollIntoView({ block: 'center' }); });
  await shot('06_scenario_fail_names.png');
  await pg.click('#scnmode_j'); await pg.fill('#scn', SCN.replace('"seq": "WORK"', '"seq": "WORKING"'));
  await pg.click('#tstbtn'); await pg.waitForFunction("document.getElementById('tstout').textContent.includes('WORKING')");
  const eo = await pg.innerText('#tstout');
  ok('E2aUI-13 不存在的成員名稱 → 明確錯誤(列出可用成員)', /WORKING is not a value of E_Step \(IDLE, CLAMP, WORK, UNCLAMP, FAULT\)/.test(eo), eo.slice(0, 160));

  // ---- 6. 匯出頁:E2b 前非 st 格式說明 ----
  await T('exp');
  await pg.waitForSelector('#expcards .xcard[data-fmt=plcopen]'); await pg.waitForTimeout(900);
  const card = f => pg.evaluate(f => { const c = document.querySelector(`#expcards .xcard[data-fmt=${f}]`); return { ok: c.classList.contains('ok'), text: c.innerText }; }, f);
  const cs = await Promise.all(['plcopen', 'scl', 'l5x', 'gxworks', 'sysmac', 'st'].map(card));
  ok('E2aUI-14 匯出卡片:5 種廠牌格式說明「列舉匯出排定 E2b」,純 ST 可匯出',
     cs.slice(0, 5).every(c => !c.ok && /列舉型別/.test(c.text)) && cs[5].ok, cs.map(c => c.ok + ':' + c.text.replace(/\n/g, ' ').slice(0, 40)).join(' | '));
  await shot('07_export_interim.png');

  ok('E2aUI-15 全程無 JS 例外', errs.length === 0, errs.join(' | ').slice(0, 200));
  await b.close();
  const fail = res.filter(r => !r.pass).length;
  console.log(`\n${res.length - fail}/${res.length} PASS`);
  fs.writeFileSync(S + 'results.json', JSON.stringify(res, null, 1));
  process.exit(fail ? 1 : 0);
})().catch(e => { console.error(e); process.exit(1); });

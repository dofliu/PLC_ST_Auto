// F2a 審查意見修正在 Web UI 的驗證:單元改名 → 工作區對應跟著改;對應到不存在的單元 → 報錯;同名點位位址衝突擋下;
// 只寫接點型式的輸入會出題;急停一解除、主汽閥還沒關到位時泵與風扇不會自己恢復。
// 先啟動 `python -m plc_st serve --port 8765`,再執行:NODE_PATH=$(npm root -g) node tests/ui_f2a.js [截圖資料夾]
const { chromium } = require('playwright');
const fs = require('fs');
const path = require('path');
const S = path.resolve(process.argv[2] || 'docs/screenshots/f2a') + '/';
const URL0 = process.env.PLC_URL || 'http://127.0.0.1:8765/';
fs.mkdirSync(S, { recursive: true });

(async () => {
  const b = await chromium.launch();
  const pg = await (await b.newContext({ viewport: { width: 1440, height: 900 }, deviceScaleFactor: 2 })).newPage();
  const errs = []; pg.on('pageerror', e => errs.push(String(e)));
  pg.on('dialog', d => d.accept());
  const res = []; const ok = (n, c, d = '') => { res.push({ name: n, pass: !!c }); console.log((c ? 'PASS ' : 'FAIL ') + n + (d !== '' ? '  [' + String(d).replace(/\n/g, ' ').slice(0, 260) + ']' : '')); };
  const T = t => pg.click(`#nav button[data-t=${t}]`);
  const ready = () => pg.waitForFunction("document.querySelectorAll('#profile option').length>3");
  const txt = sel => pg.evaluate(s => { const e = document.querySelector(s); return e ? e.innerText : ''; }, sel);
  const shot = async (name, top) => { if (top) await pg.evaluate(s => document.querySelector(s).scrollIntoView({ block: 'start' }), top); await pg.waitForTimeout(200); await pg.evaluate(() => { document.getElementById('toasts').innerHTML = ''; }); await pg.screenshot({ path: S + name }); };
  const verify = async () => { await pg.click('#genbtn'); await pg.waitForFunction(() => genCtl === null && !ws.pous.some(p => p.st === 'run') && /工作區完成|✘|停止|未通過/.test(document.getElementById('genst').textContent), null, { timeout: 60000 }); };
  const load = async spec => { await pg.evaluate(async s => { await spLoad(s, ''); }, spec); };
  await pg.goto(URL0); await ready(); await pg.evaluate(() => localStorage.clear()); await pg.reload(); await ready();
  await pg.evaluate(() => setSplit(30));

  // ---- 1. 工作區範例 + 急停復歸步驟 ----
  await T('gen'); await pg.evaluate(() => wsMode(true)); await pg.waitForFunction(() => document.querySelectorAll('#wsexsel option').length > 2);
  await pg.selectOption('#wsexsel', 'geothermal'); await pg.click('#wsexbtn'); await pg.waitForFunction(() => ws.pous[0] && ws.pous[0].name === 'FB_Separator' && rk.res && sp.res);
  await verify();
  ok('F2AUI-01 地熱工作區五個 POU 全部通過(含「急停馬上解除」新步驟)', await pg.evaluate(() => ws.pous.length === 5 && ws.pous.every(p => p.st === 'ok')), await txt('#genst'));
  await T('test'); await pg.click('#tab_test button:has-text("執行情境")'); await pg.waitForFunction(() => /PASS|FAIL/.test(document.getElementById('tstout').textContent), null, { timeout: 30000 });
  ok('F2AUI-02 整合情境 67 步通過,含「急停馬上解除,主汽閥還沒關到位 → 泵與風扇不會自己恢復」', (await txt('#tstout')).includes('PASS · 67/67') && (await pg.inputValue('#scn')).includes('急停馬上解除,主汽閥還沒關到位'), await txt('#tstout'));
  await pg.evaluate(() => { const e = [...document.querySelectorAll('#tab_test *')].filter(x => x.offsetParent && !x.children.length && (x.value || x.textContent).includes('急停馬上解除') && x.id !== 'scn').pop(); if (e) e.scrollIntoView({ block: 'center' }); });
  await shot('03_estop_recovery.png');

  // ---- 2. 單元改名 → 對應跟著改,重新驗證仍核對規格 ----
  await T('spec'); await pg.evaluate(() => spOp({ op: 'rename_unit', unit: 'Separator', name: 'SteamSeparator' }));
  await pg.waitForFunction(() => sp.res.units.some(u => u.name === 'SteamSeparator'));
  ok('F2AUI-03 規格單元 Separator 改名 → 工作區 FB_Separator 的規格單元跟著改', await pg.evaluate(() => ws.pous[0].unit === 'SteamSeparator'), await pg.evaluate(() => ws.pous.map(p => p.unit).join(',')));
  await T('gen');
  await pg.evaluate(() => { ws.pous[0].code = ws.pous[0].code.replace('SEP_LEVEL_HIGH_HIGH : REAL := 85.0', 'SEP_LEVEL_HIGH_HIGH : REAL := 95.0'); wsDirty(0); ws.cur = 0; wsRender(); });
  await verify();
  ok('F2AUI-04 改名後設定值寫錯(85 → 95)仍被規格檢查抓到', await pg.evaluate(() => ws.pous[0].st === 'fail' && JSON.stringify(ws.pous[0].res).includes('SEP_LEVEL_HIGH_HIGH')), await txt('#wsres'));

  // ---- 3. 對應到不存在的單元 → 報錯 ----
  await pg.evaluate(() => { ws.pous[0].unit = 'Gone'; wsDirty(0); ws.cur = 0; wsRender(); });
  await verify();
  const r3 = await pg.evaluate(() => JSON.stringify([ws.pous[0].st, ws.pous[0].res]));
  ok('F2AUI-05 規格單元已不存在 → 驗證失敗並指出單元,不會悄悄略過規格檢查', r3.includes('fail') && r3.includes('找不到單元 Gone'), r3);
  await pg.evaluate(() => document.getElementById('wsunitw').scrollIntoView({ block: 'center' })); await shot('02_stale_unit.png');

  // ---- 4. 同名點位位址衝突 ----
  const din = (name, o) => ({ name, type: 'BOOL', direction: 'IN', kind: 'DI', contact: 'NC', active: '正常', fail_state: 'FALSE', safety: 'backup', ...o });
  const dq = (name, address) => ({ name, type: 'BOOL', direction: 'OUT', kind: 'DQ', address });
  await T('spec');
  await load({ spec_version: 1, project: '兩台泵', units: [{ name: 'PumpA', io: [din('estop_ok', { address: '%I0.7' }), dq('pump_a', '%Q0.0')] }, { name: 'PumpB', io: [din('estop_ok', { address: '%I1.0' }), dq('pump_b', '%Q0.1')] }] });
  await pg.waitForFunction(() => sp.res && sp.res.units.length === 2);
  const iss = await txt('#spisslist');
  ok('F2AUI-06 兩個單元的 estop_ok 寫不同位址 → 錯誤,列出兩個位址', iss.includes('PumpA %I0.7') && iss.includes('PumpB %I1.0') && iss.includes('位址不一致'), iss);
  ok('F2AUI-07 有位址衝突時不能建立工作區', await pg.isDisabled('#spwsbtn'));
  await shot('01_address_conflict.png', '#spcheck');

  // ---- 5. 只寫接點型式 → 出題問剩下的欄位 ----
  const q = await pg.evaluate(async () => { const r = await api('/api/spec/refine', { spec: { spec_version: 1, units: [{ name: 'P', io: [{ name: 'estop_ok', type: 'BOOL', direction: 'IN', kind: 'DI', contact: 'NC' }, { name: 'pump', type: 'BOOL', direction: 'OUT', kind: 'DQ' }], setpoints: [{ name: 'LIMIT', value: 'TBD', unit: 'mm', source: 'tbd' }], open_questions: [{ id: 'Q1', question: 'LIMIT 是多少?', target: { kind: 'setpoint', name: 'LIMIT' } }] }] }, answers: { Q1: '300 mm' } }); return r.spec; });
  await load(q); await pg.waitForFunction(() => sp.res.units[0].name === 'P');
  const qt = await txt('#spqcard');
  ok('F2AUI-08 只寫 NC 的急停輸入 → 待確認問題問 TRUE 代表什麼、斷線值、安全等級', qt.includes('estop_ok') && qt.includes('斷線讀到') && qt.includes('安全等級'), qt.slice(0, 200));

  ok('F2AUI-09 沒有 JavaScript 錯誤', errs.length === 0, errs.join('/'));
  await b.close();
  const bad = res.filter(r => !r.pass).length; console.log(`${res.length - bad}/${res.length} passed`); process.exit(bad ? 1 : 0);
})().catch(e => { console.error(e); process.exit(2); });

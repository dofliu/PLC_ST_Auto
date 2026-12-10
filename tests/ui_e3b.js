// E3b UI 測試:功能塊實例陣列匯出(U16)— SCL(PROGRAM → FB + 背景 DB + OB、多重背景陣列、TON → TON_TIME)、
// PLCopen 陣列型別、L5X AOI 標籤陣列與明確拒絕、GX Works3 / Sysmac 明確拒絕、S7-1200 / Rockwell 方言提示。
// 先啟動 `python -m plc_st serve --port 8765`,再執行:NODE_PATH=$(npm root -g) node tests/ui_e3b.js [截圖資料夾]
const { chromium } = require('playwright');
const fs = require('fs');
const path = require('path');
const S = path.resolve(process.argv[2] || 'docs/screenshots/e3b') + '/';
const URL0 = process.env.PLC_URL || 'http://127.0.0.1:8765/';
const ROOT = path.resolve(__dirname, '..');
fs.mkdirSync(S, { recursive: true });

// 匿名示範(自行撰寫):四軸定位 ARRAY[1..4] OF FB_Axis;實機探測 ARRAY[0..3] OF FB_Cnt(L5X 可匯出)
const AXES = fs.readFileSync(path.join(ROOT, 'examples', 'fb_array_axes.st'), 'utf8');
const PROBE = fs.readFileSync(path.join(ROOT, 'examples', 'hw_validation', 'e3b_fb_array0.st'), 'utf8');
const TARR = `PROGRAM Debounce
VAR_INPUT
  di : ARRAY[0..3] OF BOOL;
END_VAR
VAR_OUTPUT
  ok : ARRAY[0..3] OF BOOL;
END_VAR
VAR
  tDeb : ARRAY[0..3] OF TON;
  i : INT;
END_VAR
FOR i := 0 TO 3 DO
  tDeb[i](IN := di[i], PT := T#50ms);
  ok[i] := tDeb[i].Q;
END_FOR;
END_PROGRAM
`;

(async () => {
  const b = await chromium.launch();
  const ctx = await b.newContext({ viewport: { width: 1440, height: 900 }, deviceScaleFactor: 2, acceptDownloads: true });
  const pg = await ctx.newPage();
  const errs = []; pg.on('pageerror', e => errs.push(String(e)));
  const res = []; const ok = (n, c, d = '') => { res.push({ name: n, pass: !!c, detail: d }); console.log((c ? 'PASS ' : 'FAIL ') + n + (d ? '  [' + d + ']' : '')); };
  const shot = async f => { await pg.evaluate(() => { document.getElementById('toasts').innerHTML = ''; }); await pg.waitForTimeout(150); await pg.screenshot({ path: S + f }); };
  const T = async t => { await pg.click(`#nav button[data-t=${t}]`); };
  const ready = () => pg.waitForFunction("document.querySelectorAll('#profile option').length>3");
  await pg.goto(URL0); await ready();
  await pg.evaluate(() => { try { localStorage.clear(); } catch (e) {} });
  await pg.reload(); await ready();
  const check = async (code, profile) => {
    await T('gen'); await pg.fill('#code', code);
    if (profile) await pg.selectOption('#profile', profile);
    await pg.evaluate(() => { document.getElementById('st_chk').textContent = ''; });
    await pg.click('button:has-text("靜態檢查")');
    await pg.waitForFunction("/檢查 \\d+ 錯/.test(document.getElementById('st_chk').textContent)", null, { timeout: 5000 });
    if (await pg.isHidden('#chkout')) await pg.click('#drawer [role=button]');
    return pg.innerText('#chkout');
  };
  const card = f => pg.evaluate(f => { const c = document.querySelector(`#expcards .xcard[data-fmt=${f}]`); return { ok: c.classList.contains('ok'), text: c.innerText }; }, f);
  const openExp = async code => {
    await T('gen'); await pg.fill('#code', code);
    await T('exp');
    await pg.waitForSelector('#expcards .xcard[data-fmt=plcopen]');
    await pg.waitForFunction(() => document.querySelectorAll('#expcards .xcard.ok, #expcards .xcard.bad, #expcards .xcard.no').length >= 6
      || [...document.querySelectorAll('#expcards .xcard')].every(c => !/檢查中/.test(c.innerText)), null, { timeout: 8000 }).catch(() => {});
    await pg.waitForTimeout(1200);
  };
  const preview = async f => {
    await pg.locator(`#expcards .xcard[data-fmt=${f}] button`, { hasText: '預覽' }).first().click();
    await pg.waitForSelector('#exppvbox:not([hidden])');
    await pg.waitForFunction(f => document.querySelector(`#expcards .xcard[data-fmt=${f}]`).classList.contains('sel'), f);
    await pg.waitForTimeout(250); return pg.innerText('#exppv');
  };
  const scrollTo = async needle => pg.evaluate(t => { const p = document.getElementById('exppv'); const i = p.textContent.indexOf(t); const n = p.firstChild; if (i > 0 && n && n.nodeType === 3) { const r = document.createRange(); r.setStart(n, i); r.collapse(true); p.scrollTop += r.getBoundingClientRect().top - p.getBoundingClientRect().top - 20; } }, needle);
  const openDetails = f => pg.evaluate(f => { const d = document.querySelector(`#expcards .xcard[data-fmt=${f}] details`); if (d) d.open = true; }, f);

  // ---- 1. 靜態檢查:IEC 0 錯 0 警告;S7-1200 在實例陣列宣告行提示 SCL 轉換 ----
  await check(AXES, 'iec');
  const st0 = await pg.innerText('#st_chk');
  ok('E3bUI-01 四軸範例(IEC)靜態檢查 0 錯 0 警告', /0 錯.*0 警告/.test(st0), st0);
  const o1 = await check(AXES, 'siemens-s7-1200');
  ok('E3bUI-02 S7-1200 Profile:ax 宣告行一則「多重背景陣列、PROGRAM → FB + instance DB + OB」提示,無 error',
     (o1.match(/function block instance array ax \(ARRAY OF FB_Axis\)/g) || []).length === 1 && /FB \+ instance DB \+ OB/.test(o1) && !/error/.test(o1),
     o1.replace(/\n/g, ' | ').slice(0, 260));
  await shot('01_check_s7_1200_fb_array_hint.png');

  // ---- 2. 匯出頁(四軸範例):PLCopen / SCL / ST 可匯出;L5X 下界 1 → 明確拒絕;GX / Sysmac 自訂 FB → 明確拒絕 ----
  await pg.selectOption('#profile', 'iec');
  await openExp(AXES);
  const fmts = ['plcopen', 'scl', 'l5x', 'gxworks', 'sysmac', 'st'];
  const cs = await Promise.all(fmts.map(card));
  ok('E3bUI-03 匯出卡片:plcopen / scl / st 可匯出,l5x(下界須為 0)/ gxworks / sysmac 明確拒絕',
     cs[0].ok && cs[1].ok && cs[5].ok && !cs[2].ok && /下界為 0/.test(cs[2].text) && !cs[3].ok && !cs[4].ok,
     cs.map((c, i) => fmts[i] + ':' + c.ok).join(' ') + ' | ' + cs[2].text.replace(/\n/g, ' ').slice(0, 120));
  const scl = await preview('scl');
  ok('E3bUI-04 SCL 預覽:FUNCTION_BLOCK "MultiAxis_FB"(多重背景陣列 ax : ARRAY[1..4] OF "FB_Axis")+ DATA_BLOCK "MultiAxis_DB" + OB 只呼叫 "MultiAxis_DB"()',
     scl.includes('FUNCTION_BLOCK "MultiAxis_FB"') && scl.includes('ax : ARRAY[1..4] OF "FB_Axis";') && scl.includes('DATA_BLOCK "MultiAxis_DB"')
     && /ORGANIZATION_BLOCK "MultiAxis"\n[\s\S]*BEGIN\n"MultiAxis_DB"\(\);\nEND_ORGANIZATION_BLOCK/.test(scl), '');
  ok('E3bUI-05 SCL 預覽:FB_Axis 內 TON → TON_TIME,呼叫寫法不變', scl.includes('tMove : TON_TIME;') && scl.includes('tWatch : TON_TIME;')
     && scl.includes('tMove(IN := Enable AND MoveReq AND NOT Fault, PT := MoveTime);') && !/:\s*TON;/.test(scl), '');
  await pg.locator('#exppvbox').scrollIntoViewIfNeeded(); await scrollTo('// PROGRAM MultiAxis');
  await shot('02_export_scl_program_fb_db_ob.png');
  await scrollTo('END_FUNCTION_BLOCK\n\nDATA_BLOCK');
  await shot('03_export_scl_db_ob.png');
  const xml = await preview('plcopen');
  ok('E3bUI-06 PLCopen 預覽:ax 型別 <array><dimension lower="1" upper="4"/><baseType><derived name="FB_Axis"/>',
     xml.includes('<variable name="ax"><type><array><dimension lower="1" upper="4"/><baseType><derived name="FB_Axis"/></baseType></array></type></variable>'), '');
  const [dl] = await Promise.all([pg.waitForEvent('download'), pg.locator('#expcards .xcard[data-fmt=scl] button.xdl').click()]);
  const fn = S + '_download.scl'; await dl.saveAs(fn); const dtext = fs.readFileSync(fn, 'utf8'); fs.unlinkSync(fn);
  ok('E3bUI-07 下載 program.scl:與預覽相同結構(FB + 背景 DB + OB)', dl.suggestedFilename() === 'program.scl'
     && dtext.includes('DATA_BLOCK "MultiAxis_DB"') && dtext.includes('"MultiAxis_DB"();') && dtext.includes('ORGANIZATION_BLOCK "MultiAxis"'), dl.suggestedFilename());

  // ---- 3. 實機探測程式(ARRAY[0..3] OF FB_Cnt):L5X → AOI 標籤陣列 ----
  await openExp(PROBE);
  const c3 = await card('l5x');
  ok('E3bUI-08 探測程式(下界 0):L5X 卡片可匯出', c3.ok, c3.text.replace(/\n/g, ' ').slice(0, 100));
  const l5x = await preview('l5x');
  ok('E3bUI-09 L5X 預覽:ax 標籤 DataType FB_Cnt、Dimensions 4;呼叫改寫為 ax[i].Go := … / FB_Cnt(ax[i]);',
     l5x.includes('<Tag Name="ax" TagType="Base" DataType="FB_Cnt" Dimensions="4"') && l5x.includes('<![CDATA[    ax[i].Go := run AND scans > i;]]>')
     && l5x.includes('<![CDATA[    FB_Cnt(ax[i]);]]>') && !l5x.includes('ax[i](Go'), '');
  await pg.locator('#exppvbox').scrollIntoViewIfNeeded(); await scrollTo('<Tag Name="ax"');
  await shot('04_export_l5x_aoi_array.png');

  // ---- 4. ARRAY OF TON:SCL → TON_TIME 陣列;L5X / GX Works3 / Sysmac 明確拒絕並說明 ----
  await openExp(TARR);
  await Promise.all(['l5x', 'gxworks', 'sysmac'].map(openDetails));
  const [cl, cg, cy, cc] = await Promise.all(['l5x', 'gxworks', 'sysmac', 'scl'].map(card));
  ok('E3bUI-10 ARRAY OF TON:L5X 卡片「不支援」並說明 FBD_TIMER + TONR(tDeb[i]) 改寫', !cl.ok && /TON 實例陣列/.test(cl.text) && /TONR\(tDeb\[i\]\)/.test(cl.text),
     cl.text.replace(/\n/g, ' ').slice(0, 200));
  ok('E3bUI-11 ARRAY OF TON:GX Works3 / Sysmac 卡片「不支援」— 寫法未經實機確認,建議改為獨立實例 tDeb_0…',
     !cg.ok && !cy.ok && /GX Works3 的對應寫法未經實機確認/.test(cg.text) && /Sysmac Studio 的對應寫法未經實機確認/.test(cy.text) && /tDeb_0/.test(cg.text),
     cg.text.replace(/\n/g, ' ').slice(0, 160));
  await pg.locator('#expcards').scrollIntoViewIfNeeded();
  await shot('05_export_ton_array_rejections.png');
  const scl2 = await preview('scl');
  ok('E3bUI-12 ARRAY OF TON:SCL 可匯出,宣告為 ARRAY[0..3] OF TON_TIME(FB "Debounce_FB" 的多重背景陣列)',
     cc.ok && scl2.includes('tDeb : ARRAY[0..3] OF TON_TIME;') && scl2.includes('FUNCTION_BLOCK "Debounce_FB"') && scl2.includes('tDeb[i](IN := di[i], PT := T#50ms);'), '');

  // ---- 5. Rockwell Profile:探測程式提示 AOI 陣列寫法;ARRAY OF TON 提示改寫 ----
  const o5 = await check(PROBE, 'rockwell');
  ok('E3bUI-13 Rockwell Profile:實例陣列宣告行提示「AOI 標籤陣列、FB_Cnt(ax[i])、從 0 起算」',
     /function block instance array ax \(ARRAY OF FB_Cnt\): the L5X export makes it an array of Add-On Instruction tags called as FB_Cnt\(ax\[i\]\)/.test(o5),
     o5.replace(/\n/g, ' | ').slice(0, 260));
  await shot('06_check_rockwell_aoi_array_hint.png');
  await pg.selectOption('#profile', 'iec');

  ok('E3bUI-14 全程無 JS 例外', errs.length === 0, errs.join(' | ').slice(0, 200));
  await b.close();
  const fail = res.filter(r => !r.pass).length;
  console.log(`\n${res.length - fail}/${res.length} PASS`);
  fs.writeFileSync(S + 'results.json', JSON.stringify(res, null, 1));
  process.exit(fail ? 1 : 0);
})().catch(e => { console.error(e); process.exit(1); });
